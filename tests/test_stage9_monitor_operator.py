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
    from operations_log import SimulatorTelemetry
    from operator_session import Packet, Sessions

    server = ThreadingHTTPServer(("127.0.0.1", 0), stage9_monitor.Monitor)
    server.output = tmp_path
    server.telemetry = SimulatorTelemetry(0)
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


def test_operator_flow_over_http_reveals_only_after_the_fifth_answer(base):
    status, body = call(base + "/api/operator/start", {"alias": "teste"})
    assert status == 201
    sid = json.loads(body)["id"]
    first = {"case": "T21-8", "choice": "A3", "decisive_constraint": "isolamento", "tradeoff": "PRB"}
    assert call(f"{base}/api/operator/{sid}/answer", first)[0] == 409
    cases = []
    for position in range(1, 6):
        status, body = call(f"{base}/api/operator/{sid}/next")
        shown = json.loads(body)["shown"]
        assert status == 200 and "mavt" not in body.decode().lower()
        case = shown["case"]["case"]
        cases.append(case)
        choice = "A3" if case == "T21-8" else shown["case"]["options"][0]["id"]
        status, body = call(f"{base}/api/operator/{sid}/answer",
                            {"case": case, "choice": choice, "decisive_constraint": "x", "tradeoff": "y"})
        state = json.loads(body)
        assert status == 200 and state["answered"] == position
        status, resumed = call(f"{base}/api/operator/{sid}")
        if position < 5:
            for text in (body.decode().lower(), resumed.decode().lower()):
                assert not any(w in text for w in ("mavt", "opus", "paired", "results"))
    assert cases == ["T21-8", "T22-4", "T20-11", "T21-7", "T22-7"]
    final = json.loads(resumed)
    assert final["next"] is None and len(final["results"]) == 5
    assert final["results"][0]["reveal"]["mavt_firsts"] == ["A1:s02"]
    status, body = call(f"{base}/api/operator/{sid}.csv")
    assert status == 200 and len(body.decode().splitlines()) == 6


def test_operator_routes_reject_foreign_origin_and_unknown_session(base):
    assert call(base + "/api/operator/start", {"alias": "x"}, origin="http://evil.example")[0] == 403
    assert call(base + "/api/operator/" + "0" * 32)[0] == 404
    assert call(base + "/api/operator/start", [1, 2])[0] == 400


def test_operations_route_reads_a_run(base, tmp_path):
    run_id = "a" * 32
    (tmp_path / "runs").mkdir()
    (tmp_path / "runs" / f"{run_id}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in [
        dict(phase="start", recorded_at=1.0, seed=1, policy="mavt", a3_min=15, scenario="sequence", steps=36, pid=0),
        dict(phase="decision", recorded_at=2.0, step=1, time="2013-12-06T00:00:00+01:00",
             target="seq/s20", choice="A3", accepted=True, reason="accepted"),
        dict(phase="telemetry", recorded_at=3.0, step=1, time="2013-12-06T01:00:00+01:00",
             services={"s20": {"p90": 12.0, "violation": False}}),
    ]))
    status, body = call(f"{base}/api/runs/{run_id}/operations")
    data = json.loads(body)
    assert status == 200 and data["source"] == "Simulador"
    row = data["rows"][0]
    assert (row["recommendation"], row["action"], row["sla"][0]["p90"]) == ("A3", "A3", 12.0)
