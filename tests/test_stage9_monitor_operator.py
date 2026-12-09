import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def base(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import stage9_monitor
    from operator_session import Packet, Sessions

    server = ThreadingHTTPServer(("127.0.0.1", 0), stage9_monitor.Monitor)
    server.output = tmp_path
    server.sessions = Sessions(Packet(stage9_monitor.REPORTS / stage9_monitor.TRADEOFFS_PACKET), tmp_path / "operator")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def call(url, body=None, origin=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET")
    if body is not None:
        request.add_header("Content-Type", "application/json")
    if origin:
        request.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def test_operator_flow_over_http(base):
    status, body = call(base + "/api/operator/start", {"alias": "teste"})
    assert status == 201
    sid = json.loads(body)["id"]
    answer = {"case": "T21-8", "choice": "A3", "decisive_constraint": "isolamento", "tradeoff": "PRB"}
    assert call(f"{base}/api/operator/{sid}/answer", answer)[0] == 409
    status, body = call(f"{base}/api/operator/{sid}/next")
    shown = json.loads(body)["shown"]
    assert status == 200 and shown["case"]["case"] == "T21-8" and "mavt" not in body.decode().lower()
    status, body = call(f"{base}/api/operator/{sid}/answer", answer)
    assert status == 200 and json.loads(body)["reveal"]["mavt_firsts"] == ["A1:s02"]
    status, body = call(f"{base}/api/operator/{sid}.csv")
    assert status == 200 and body.decode().splitlines()[1].startswith("T21-8,A3,")


def test_operator_routes_reject_foreign_origin_and_unknown_session(base):
    assert call(base + "/api/operator/start", {"alias": "x"}, origin="http://evil.example")[0] == 403
    assert call(base + "/api/operator/" + "0" * 32)[0] == 404
    assert call(base + "/api/operator/start", [1, 2])[0] == 400
