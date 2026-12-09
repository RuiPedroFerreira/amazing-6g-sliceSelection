import json
from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import stage9_sequence

    return stage9_sequence


def test_frozen_offers_and_decision_metrics(study):
    runs = pd.read_json(study.ROOT / "reports" / "etapa9-sequence.json")
    assert set(runs.seed) == set(study.SEEDS)
    assert runs.groupby(["seed", "step"]).offered.nunique().eq(1).all()
    for _, group in runs.groupby(["seed", "policy", "a3_min"]):
        assert group.step.tolist() == list(range(1, study.STEPS + 1))
    for row in runs.itertuples():
        assert row.accepted == (row.choice in row.feasible)
        assert 0 <= row.violations <= row.services
        assert row.reconfigured <= row.accepted


def test_expert_packet_hides_scores_and_ballot_is_complete(study):
    folder = study.ROOT / "reports" / study.EXPERTS_PACKET
    cases = json.loads((folder / "cases.json").read_text())
    labels = json.loads((folder / "agreement.json").read_text())
    assert len(cases) == len(labels) == len({case["case"] for case in cases}) == 24
    for case, label in zip(cases, labels, strict=True):
        assert "mavt" not in json.dumps(case)
        assert case["case"] == label["case"]
        assert label["choice"] in [o["id"] for o in case["options"]] + ["reject"]


def test_expired_service_releases_its_reservation_at_end(study):
    from slicesel.twin.inventory import ActiveSlice, ReservationSizing, TwinState
    from slicesel.nest.schema import PartialNEST
    from slicesel.nest.templates import complete_nest

    now = study.TEST
    later = now + study.LAG
    nest = complete_nest(
        PartialNEST(
            slice_type="URLLC", area=[1], time_window={"start": now, "end": later}
        )
    )
    host = ActiveSlice(
        slice_id="expired", nest=nest, sizing=ReservationSizing.symmetric(0.8)
    )
    base = TwinState(time=now, slices=(host,), cells=(1,), background={1: 0.0})
    network = object.__new__(study.Network)
    network.background = pd.DataFrame({1: [0.0, 0.0]}, index=[now, later])
    network.profile = lambda typ, area: pd.Series([1.0, 1.0], index=[now, later])
    assert network.snapshot(base, now, now).service_names == {"expired"}
    assert not network.snapshot(base, later, later).slices

    pending = host.model_copy(update={"nest": nest.model_copy(update={
        "time_window": nest.time_window.model_copy(update={"start": later, "end": None})
    })})
    calendar = network.snapshot(base.replacing(pending), now, now)
    assert calendar.service_names == {"expired"} and not calendar.at(now).slices
    assert network.snapshot(calendar, later, later).at(later).service_names == {"expired"}


def test_reviewed_trajectories_keep_valid_durations_and_explicit_rejections(study):
    from datetime import datetime

    rows = json.loads((study.ROOT / "reports" / "etapa9-sequence.json").read_text())
    for row in rows:
        if row["reason"] == "absent target":
            assert row["admission_error"] and not row["feasible"]
        if row["accepted"]:
            time = row["preview"]["camara"]["body"]["serviceTime"]
            assert datetime.fromisoformat(time["startDate"]) >= datetime.fromisoformat(row["time"])
            assert "endDate" not in time or datetime.fromisoformat(time["endDate"]) > datetime.fromisoformat(time["startDate"])
        if row["policy"] == "create":
            assert row["accepted"] == any(a in ("A3", "criar") for a in row["feasible"])


def test_unknown_cell_is_rejected_before_profile_lookup(study):
    from types import SimpleNamespace
    from unittest.mock import Mock
    from slicesel.intent.request import IntentRequest
    from slicesel.nest.schema import PartialNEST
    from slicesel.nest.templates import complete_nest
    from slicesel.twin.inventory import TwinState

    nest = complete_nest(PartialNEST(slice_type="eMBB", area=[2], time_window={"start": study.TEST}))
    state = TwinState(time=study.TEST, slices=(), cells=(1,), background={1: 0.0})
    network = SimpleNamespace(twin=study.AnalyticTwin(Mock(spec=study.TransportShape)))
    assessment = study.assess(network, state, IntentRequest(kind="new", nest=nest), "new", study.SETTINGS)
    assert assessment.alternatives.invalid_request and "fora do inventário" in assessment.alternatives.error


def test_operator_reservation_exercise(study, monkeypatch):
    from stage9_reservations import exercise
    from slicesel.twin.transport import TransportShape

    flows = pd.DataFrame([(t, 1., 1.5) for t in ("URLLC", "eMBB", "mMTC")],
                         columns=["slice_type", "p50n", "p90n"])
    shape = TransportShape(flows, {t: 0. for t in flows.slice_type}, {t: 1. for t in flows.slice_type}).with_mixture()
    monkeypatch.setattr(study, "cell_polygons", lambda: {5060: ((0,0), (0,1), (1,1), (1,0), (0,0))})
    log = list(exercise(study.AnalyticTwin(shape), study.TEST))
    decisions = [e for phase, e in log if phase == "decision"]
    assert [d["accepted"] for d in decisions] == [True, False, True]
    assert decisions[0]["preview"]["camara"]["status"] == "representable"
    assert any("00:30" in why for why in decisions[1]["eliminated"]["A3"])
    assert [(e["target"], e["reservation_status"]) for p, e in log if p == "reservation"] == [
        ("reserva-1", "active"), ("reserva-1", "expired"), ("seguinte", "active"), ("seguinte", "expired")]


def test_tradeoff_cases_are_blind_and_all_feasible_branches_are_measured(study):
    from stage9_tradeoffs import conflict

    folder = study.ROOT / "reports" / study.TRADEOFFS_PACKET
    cases = json.loads((folder / "cases.json").read_text())
    results = json.loads((folder / "outcomes.json").read_text())
    assert cases and len(cases) == len(results)
    for case, result in zip(cases, results, strict=True):
        assert case["case"] == result["case"] and "mavt" not in json.dumps(case)
        assert conflict(case["options"])
        assert set(result["paired"]) == {a["id"] for a in case["options"]} | {"reject"}
        assert len({o["other_services"] for o in result["paired"].values()}) == 1


def test_hourly_samples_are_paired_and_reproduce_the_reference_measurement(study):
    rows = json.loads((study.ROOT / "reports" / "etapa9-sequence.json").read_text())
    for row in rows:
        timestamps = [pd.Timestamp(point["time"]) for point in row["telemetry"]]
        assert timestamps == [pd.Timestamp(row["time"]) + pd.Timedelta(hours=i)
                              for i in range(1, len(timestamps) + 1)]
        # The next arrival owns its own instant: samples stay before it.
        assert len(timestamps) < study.ARRIVAL_HOURS
        reference = row["telemetry"][1]["services"]
        assert len(reference) == row["services"]
        assert sum(obs["violation"] for obs in reference.values()) == row["violations"]
        if row["accepted"]:
            target = reference[row["target"]]
            assert target["p90"] == row["observed_p90"]
            assert target["violation"] == row["target_violation"]
            if row["kind"] == "new":
                assert target["without_action"] is None
        else:
            assert all(obs["p90"] == obs["without_action"] for obs in reference.values())


def test_network_starts_from_the_calibration_weeks(study):
    import numpy as np
    from slicesel.datasets import data_dir

    if not (data_dir() / "processed/udg_transport.csv.gz").exists():
        pytest.skip("Processed data are not available")
    network = study.Network(1)
    assert network.base.slices
    assert np.isfinite(network.base.calibration.scale) and network.base.calibration.scale > 0
    first = network.base.slices[0]
    profile = network.profile(first.nest.slice_type, first.nest.area)
    assert np.isfinite(profile).all() and profile.max() > 0


def test_arrivals_fall_friday_to_sunday_in_the_stage8_test(study):
    from slicesel.twin import periods

    times = [study.ARRIVALS_START + pd.Timedelta(hours=study.ARRIVAL_HOURS * step)
             for step in range(study.STEPS)]
    assert all(periods.TEST.mask(pd.DatetimeIndex(times)))
    assert {t.day_name() for t in times} == {"Friday", "Saturday", "Sunday"}
    assert times[0].hour == 0 and times[-1] == pd.Timestamp("2013-12-08 18:00", tz="Europe/Rome")
