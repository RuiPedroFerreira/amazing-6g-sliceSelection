"""Local monitor for the running slice-selection simulator and archived results."""

import argparse
import json
import os
import re
import threading
import time
from functools import lru_cache
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4
from urllib.parse import urlsplit

from operations_log import OperationsLog, SimulatorTelemetry
from operator_session import Packet, Sessions
from stage9_sequence import EXPERTS_PACKET, OUT, POLICIES, ROOT, SEEDS, TRADEOFFS_PACKET, run

ASSETS = Path(__file__).parent / "monitor"
REPORTS = ROOT / "reports"
launch_lock = threading.Lock()


def read_run(path):
    events = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.endswith("\n"):
                break
            events.append(json.loads(line))
    if not events:
        return None
    status = events[-1]["phase"]
    if status not in ("finish", "error"):
        try:
            os.kill(events[0]["pid"], 0)
            status = "running"
        except ProcessLookupError:
            status = "interrupted"
    return dict(id=path.stem, status=status, meta=events[0], events=events[1:])


@lru_cache(maxsize=512)
def finished_summary(path, size, updated):
    # Only terminal statuses are cacheable across requests.
    data = read_run(path)
    if data and data["status"] in ("finish", "error"):
        return {k: data[k] for k in ("id", "status", "meta")}
    return None


def summary(path):
    stat = path.stat()
    done = finished_summary(path, stat.st_size, stat.st_mtime_ns)
    if done:
        return done
    data = read_run(path)
    return {k: data[k] for k in ("id", "status", "meta")} if data else None


class Monitor(BaseHTTPRequestHandler):
    def send(self, code, body, mime="application/json; charset=utf-8"):
        payload = (
            body
            if isinstance(body, bytes)
            else json.dumps(body, ensure_ascii=False).encode()
        )
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/", "/app.js", "/style.css"):
            name, mime = {
                "/": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
            }[path]
            self.send(200, (ASSETS / name).read_bytes(), mime + "; charset=utf-8")
        elif path == "/api/runs":
            directory = self.server.output / "runs"
            runs = [r for f in directory.glob("*.jsonl") if (r := summary(f))]
            self.send(
                200,
                [
                    {k: r[k] for k in ("id", "status", "meta")}
                    for r in sorted(
                        runs, key=lambda x: x["meta"]["recorded_at"], reverse=True
                    )
                ],
            )
        elif match := re.fullmatch(r"/api/runs/([a-f0-9]{32})(/operations)?", path):
            run_id, operations = match.groups()
            file = self.server.output / "runs" / (run_id + ".jsonl")
            data = read_run(file) if file.is_file() else None
            if data is None:
                return self.send(404, {"error": "Execução desconhecida"})
            now = time.time()
            telemetry = self.server.telemetry
            if operations:
                log = OperationsLog(self.server.output / "operations", run_id, telemetry)
                rows = log.sync(dict(data["meta"], status=data["status"]), data["events"], now)
                return self.send(200, dict(source=telemetry.source, delay_s=telemetry.delay_s, rows=rows))
            # Measurements still in transit stay hidden in the raw view as well.
            self.send(200, dict(data, events=telemetry.withhold(data["events"], now)))
        elif path == "/api/history":
            self.send(200, (REPORTS / "etapa9-sequence.json").read_bytes())
        elif path in ("/review/cases.json", "/review/blank.csv"):
            name = path.split("/")[-1]
            mime = "text/csv" if name.endswith(".csv") else "application/json"
            self.send(200, (REPORTS / TRADEOFFS_PACKET / name).read_bytes(), mime + "; charset=utf-8")
        elif path == "/api/experts":
            self.send(200, (REPORTS / EXPERTS_PACKET / "agreement.json").read_bytes())
        elif match := re.fullmatch(r"/api/operator/([a-f0-9]{32})(/next|\.csv)?", path):
            sid, suffix = match.groups()
            try:
                sessions = self.server.sessions
                if suffix == "/next":
                    self.send(200, {"shown": sessions.show(sid)})
                elif suffix == ".csv":
                    self.send(200, sessions.ballot_csv(sid).encode(), "text/csv; charset=utf-8")
                else:
                    self.send(200, sessions.state(sid))
            except KeyError:
                self.send(404, {"error": "Sessão desconhecida"})
            except ValueError as error:
                self.send(409, {"error": str(error)})
        else:
            self.send(404, {"error": "Recurso desconhecido"})

    def local_origin(self):
        host = self.headers.get("Host", "")
        return host in (
            f"localhost:{self.server.server_port}",
            f"127.0.0.1:{self.server.server_port}",
        ) and self.headers.get("Origin") in (None, "http://" + host)

    def read_json(self, limit):
        size = int(self.headers["Content-Length"])
        if not 0 < size <= limit or self.headers.get_content_type() != "application/json":
            raise ValueError()
        return json.loads(self.rfile.read(size))

    def operator_post(self, path):
        sessions = self.server.sessions
        try:
            params = self.read_json(16384)
            if not isinstance(params, dict):
                raise TypeError()
        except (ValueError, KeyError, TypeError):
            return self.send(400, {"error": "Pedido inválido"})
        if path == "/api/operator/start":
            return self.send(HTTPStatus.CREATED, {"id": sessions.start(params.get("alias", ""))})
        sid = path.split("/")[3]
        try:
            fields = {k: params.get(k, "") for k in ("decisive_constraint", "tradeoff", "missing_info")}
            self.send(200, sessions.answer(sid, params.get("case"), params.get("choice"), **fields))
        except KeyError:
            self.send(404, {"error": "Sessão desconhecida"})
        except ValueError as error:
            self.send(409, {"error": str(error)})

    def do_POST(self):
        path = urlsplit(self.path).path
        operator = path == "/api/operator/start" or re.fullmatch(r"/api/operator/[a-f0-9]{32}/answer", path)
        if path != "/api/start" and not operator:
            return self.send(404, {"error": "Recurso desconhecido"})
        if not self.local_origin():
            return self.send(403, {"error": "Origem desconhecida"})
        if operator:
            return self.operator_post(path)
        try:
            size = int(self.headers["Content-Length"])
            if (
                not 0 < size <= 1024
                or self.headers.get_content_type() != "application/json"
            ):
                raise ValueError()
            params = json.loads(self.rfile.read(size))
            policy, seed = params["policy"], int(params["seed"])
            mode = params.get("sonnet_mode", "recorded")
            scenario = params.get("scenario", "sequence")
            if (
                scenario not in ("sequence", "reservations")
                or (scenario == "reservations" and policy != "mavt")
                or policy not in POLICIES
                or seed not in SEEDS
                or mode not in ("api", "recorded")
            ):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            return self.send(400, {"error": "Política ou inventário inválido"})
        if not launch_lock.acquire(blocking=False):
            return self.send(
                409, {"error": "Já existe uma simulação iniciada no monitor"}
            )
        run_id = uuid4().hex

        def simulate():
            try:
                run(
                    (
                        seed,
                        policy,
                        15,
                        self.server.output,
                        policy == "sonnet" and mode == "api",
                    ),
                    run_id, scenario,
                )
            finally:
                launch_lock.release()

        threading.Thread(target=simulate, daemon=True).start()
        self.send(HTTPStatus.ACCEPTED, {"started": True, "id": run_id})

    def log_message(self, fmt, *args):
        if len(args) >= 2 and str(args[1]) not in ("200", "202"):
            super().log_message(fmt, *args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--telemetry-delay", type=float, default=20.0,
                        help="Segundos entre a gravação de uma medição do simulador e a sua entrega")
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Monitor)
    server.output = args.output
    server.telemetry = SimulatorTelemetry(args.telemetry_delay)
    server.sessions = Sessions(Packet(REPORTS / TRADEOFFS_PACKET), args.output / "operator")
    print(f"Monitor disponível em http://127.0.0.1:{server.server_port}", flush=True)
    server.serve_forever()
