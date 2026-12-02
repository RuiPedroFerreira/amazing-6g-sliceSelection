"""scripts/download_data.sh, contra um servidor HTTP local."""

import csv
import hashlib
import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "download_data.sh"
CONTENT = b"conteudo\n"
SHA = hashlib.sha256(CONTENT).hexdigest()


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/f.txt", "/signed"):
            self._send(200, CONTENT)
        else:
            self._send(404, b"nao ha")

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.posts.append((self.path, json.loads(body)))
        url = f"http://127.0.0.1:{self.server.server_port}/signed"
        self._send(200, json.dumps({"status": "OK", "data": {"signedUrl": url}}).encode())

    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.posts = []
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    yield httpd
    httpd.shutdown()


@pytest.fixture
def run(tmp_path):
    data = tmp_path / "data"
    sources = tmp_path / "sources.csv"

    def _run(rows, *args, **env):
        sources.write_text("dataset,file,source,url,license\n" + "".join(r + "\n" for r in rows))
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("DATAVERSE_", "SLICESEL_"))}
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            env={**clean, "SLICESEL_DATA_DIR": str(data), "SLICESEL_SOURCES": str(sources), **env},
            capture_output=True,
            text=True,
        )

    _run.data = data
    return _run


def _manifest(data):
    with open(data / "MANIFEST.csv", newline="") as f:
        return list(csv.DictReader(f))


def _write_manifest(data, sha):
    data.mkdir(parents=True, exist_ok=True)
    (data / "MANIFEST.csv").write_text(
        f"file,source,url,date,sha256,license\r\nraw/a/f.txt,s,u,2026-01-01,{sha},MIT\r\n"
    )


def test_downloads_and_records_in_manifest(run, server):
    result = run([f"a,raw/a/f.txt,src,{server.url}/f.txt,MIT"])
    assert result.returncode == 0, result.stderr
    assert (run.data / "raw/a/f.txt").read_bytes() == CONTENT
    (row,) = _manifest(run.data)
    assert (row["file"], row["sha256"], row["license"]) == ("raw/a/f.txt", SHA, "MIT")


def test_existing_file_is_only_verified(run):
    _write_manifest(run.data, SHA)
    (run.data / "raw/a").mkdir(parents=True)
    (run.data / "raw/a/f.txt").write_bytes(CONTENT)
    # URL inacessível: prova que não há download
    result = run(["a,raw/a/f.txt,s,http://127.0.0.1:1/f.txt,MIT"])
    assert result.returncode == 0, result.stderr
    assert "OK" in result.stdout


def test_checksum_mismatch_fails_and_keeps_the_file(run):
    _write_manifest(run.data, SHA)
    (run.data / "raw/a").mkdir(parents=True)
    (run.data / "raw/a/f.txt").write_bytes(b"outra coisa")
    result = run(["a,raw/a/f.txt,s,u,MIT"])
    assert result.returncode != 0
    assert "SHA-256" in result.stderr
    assert (run.data / "raw/a/f.txt").read_bytes() == b"outra coisa"


def test_download_that_does_not_match_manifest_is_discarded(run, server):
    _write_manifest(run.data, "0" * 64)
    result = run([f"a,raw/a/f.txt,s,{server.url}/f.txt,MIT"])
    assert result.returncode != 0
    assert list((run.data / "raw/a").iterdir()) == []


def test_http_error_leaves_nothing(run, server):
    result = run([f"a,raw/a/f.txt,s,{server.url}/missing,MIT"])
    assert result.returncode != 0
    assert list((run.data / "raw/a").iterdir()) == []


def test_manual_mode_never_downloads(run, server):
    result = run([f"a,raw/a/f.txt,s,{server.url}/f.txt,MIT"], "--manual")
    assert result.returncode != 0
    assert "raw/a/f.txt" in result.stderr
    assert not (run.data / "raw/a/f.txt").exists()


def test_file_unknown_to_manifest_needs_register(run):
    (run.data / "raw/a").mkdir(parents=True)
    (run.data / "raw/a/f.txt").write_bytes(CONTENT)
    rows = ["a,raw/a/f.txt,s,u,MIT"]
    assert run(rows, "--manual").returncode != 0
    result = run(rows, "--manual", "--register")
    assert result.returncode == 0, result.stderr
    assert _manifest(run.data)[0]["sha256"] == SHA


def test_dataset_argument_filters(run, server):
    rows = [f"a,raw/a/f.txt,s,{server.url}/f.txt,MIT", "b,raw/b/g.txt,s,http://127.0.0.1:1/g,MIT"]
    result = run(rows, "a")
    assert result.returncode == 0, result.stderr
    assert not (run.data / "raw/b/g.txt").exists()


def test_unknown_dataset_fails(run):
    assert run(["a,raw/a/f.txt,s,u,MIT"], "zzz").returncode != 0


def test_dataverse_without_email_asks_for_manual_download(run, server):
    result = run([f"m,raw/m/f.txt,s,dataverse:{server.url}/api/access/datafile/1,ODbL"])
    assert result.returncode != 0
    assert "DATAVERSE_EMAIL" in result.stderr
    assert server.posts == []


def test_dataverse_with_email_posts_guestbook_then_uses_signed_url(run, server):
    result = run(
        [f"m,raw/m/f.txt,s,dataverse:{server.url}/api/access/datafile/1,ODbL"],
        DATAVERSE_EMAIL='x"y@example.org',
    )
    assert result.returncode == 0, result.stderr
    ((path, body),) = server.posts
    assert path == "/api/access/datafile/1?signed=true"
    assert body == {"guestbookResponse": {"email": 'x"y@example.org'}}
    assert (run.data / "raw/m/f.txt").read_bytes() == CONTENT
    # o email não fica no manifesto nem no output
    assert "example.org" not in (run.data / "MANIFEST.csv").read_text() + result.stdout + result.stderr
