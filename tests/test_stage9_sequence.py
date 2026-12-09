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
    folder = study.ROOT / "reports" / "etapa9-experts"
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
