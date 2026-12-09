import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def ops(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import operations_log

    return operations_log


def events(t0=1000.0):
    sla = lambda p90, v: {"s20": {"p90": p90, "violation": v}, "s01": {"p90": 3.0, "violation": False}}
    return [
        dict(phase="start", recorded_at=t0, policy="mavt"),
        dict(phase="decision", recorded_at=t0 + 1, step=1, time="2013-12-06T00:00:00+01:00",
             target="seq/s20", choice="A3", accepted=True, reason="accepted"),
        dict(phase="telemetry", recorded_at=t0 + 2, step=1, time="2013-12-06T01:00:00+01:00", services=sla(12.0, False)),
        dict(phase="telemetry", recorded_at=t0 + 3, step=1, time="2013-12-06T02:00:00+01:00", services=sla(25.0, True)),
        dict(phase="decision", recorded_at=t0 + 4, step=2, time="2013-12-06T03:00:00+01:00",
             target="seq/s21", choice="A1:s02", accepted=False, reason="infeasible choice"),
        dict(phase="telemetry", recorded_at=t0 + 5, step=2, time="2013-12-06T04:00:00+01:00", services=sla(1.0, False)),
    ]


def test_measurement_waits_for_the_delay_then_shows_value_and_source(ops, tmp_path):
    log = ops.OperationsLog(tmp_path, "r" * 32, ops.SimulatorTelemetry(delay_s=10))
    meta = {"policy": "mavt", "status": "running"}
    rows = log.sync(meta, events(), now=1005.0)
    first = rows[0]
    assert (first["recommendation"], first["recommended_by"]) == ("A3", "MAVT")
    assert (first["action"], first["chosen_by"]) == ("A3", "Política automática (MAVT)")
    assert first["telemetry"] == "a aguardar" and first["sla"] == []
    # Rejected by admission: the action differs from the recommendation and no SLA is expected.
    assert (rows[1]["recommendation"], rows[1]["action"], rows[1]["telemetry"]) == ("A1:s02", "reject", "sem serviço")

    rows = log.sync(meta, events(), now=1012.5)  # only the 1 h measurement has arrived
    assert [s["p90"] for s in rows[0]["sla"]] == [12.0] and rows[0]["telemetry"] == "a aguardar"
    sla = rows[0]["sla"][0]
    assert sla["source"] == "Simulador" and sla["measured_at"] == "2013-12-06T01:00:00+01:00"
    assert sla["received_at"].startswith("1970-01-01T00:16:52")

    meta["status"] = "finish"
    rows = log.sync(meta, events(), now=1100.0)
    assert [s["p90"] for s in rows[0]["sla"]] == [12.0, 25.0] and rows[0]["telemetry"] == "recebida"
    # Reception time is fixed when first received, and nothing is duplicated on later polls.
    assert rows[0]["sla"][0]["received_at"] == sla["received_at"]
    assert sum(r["record"] == "sla" for r in log.records()) == 2
    assert sum(r["record"] == "decision" for r in log.records()) == 2


def test_raw_view_withholds_measurements_in_transit(ops):
    adapter = ops.SimulatorTelemetry(delay_s=10)
    shown = adapter.withhold(events(), now=1012.5)
    assert [e["phase"] for e in shown] == ["start", "decision", "telemetry", "decision"]
    with pytest.raises(ValueError):
        ops.SimulatorTelemetry(-1)


def test_log_is_read_only_and_kept_outside_the_run(ops, tmp_path):
    run = tmp_path / "run.jsonl"
    run.write_text("".join(json.dumps(e) + "\n" for e in events()))
    before = run.read_bytes()
    log = ops.OperationsLog(tmp_path / "operations", "r" * 32, ops.SimulatorTelemetry(0))
    log.sync({"policy": "mavt", "status": "finish"}, events(), now=2000.0)
    assert run.read_bytes() == before and log.path.parent == tmp_path / "operations"


def test_late_poll_keeps_availability_and_shows_the_wait(ops, tmp_path):
    # Measurement recorded at t0+2 with a 20 s delay: available at t0+22. The page was closed,
    # so the monitor only polls 40 s later, at t0+62.
    log = ops.OperationsLog(tmp_path, "r" * 32, ops.SimulatorTelemetry(delay_s=20))
    rows = log.sync({"policy": "mavt", "status": "finish"}, events()[:3], now=1062.0)
    sla = rows[0]["sla"][0]
    assert sla["measured_at"] == "2013-12-06T01:00:00+01:00"  # simulated time
    assert sla["available_at"] == ops.wall(1022.0) and sla["received_at"] == ops.wall(1062.0)
    from datetime import datetime
    wait = datetime.fromisoformat(sla["received_at"]) - datetime.fromisoformat(sla["available_at"])
    assert wait.total_seconds() == 40


def test_old_records_have_unknown_availability(ops, tmp_path):
    log = ops.OperationsLog(tmp_path, "r" * 32, ops.SimulatorTelemetry(delay_s=20))
    old = [dict(record="decision", step=1, request="s20", service="s20", simulated_time=None,
                recommendation="A3", recommended_by="MAVT", action="A3", chosen_by="x",
                reason="accepted", decided_at=None),
           dict(record="sla", step=1, service="s20", measured_at="2013-12-06T01:00:00+01:00",
                received_at=ops.wall(1050.0), p90=12.0, violation=False, source="Simulador")]
    log.path.write_text("".join(json.dumps(r) + "\n" for r in old))
    rows = log.sync({"policy": "mavt", "status": "finish"}, events()[:3], now=1100.0)
    assert rows[0]["sla"][0]["available_at"] is None and len(rows[0]["sla"]) == 1
