from pathlib import Path

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def report(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import stage8_report
    return stage8_report


def test_all_replicas_follow_local_midnight_boundaries(report):
    for boundary, before, after in ((report.VALID, "train", "validation"), (report.TEST, "validation", "test")):
        assert report.split_at(boundary.tz_convert("UTC")) == after
        assert report.split_at(boundary - pd.Timedelta(seconds=1)) == before
    for outside in (report.START, report.END):
        with pytest.raises(ValueError):
            report.split_at(outside)


def test_same_instant_demand_cannot_enter_evaluation(report, tmp_path):
    t = report.TEST.isoformat()
    rows = pd.DataFrame([dict(time=t, feature_time=t, split="test", service="s1", seed=1)])
    with pytest.raises(ValueError, match="preceding"):
        report.compare(rows, tmp_path)
    rows["feature_time"] = (report.TEST - report.LAG).isoformat()
    rows["split"] = "train"
    with pytest.raises(ValueError, match="block"):
        report.compare(rows, tmp_path)


def test_paired_delay_errors_and_all_sla_outcomes(report):
    rows = pd.DataFrame(dict(outcome=["finite", "loss", "saturation", "finite"],
                             true_p90=[11., 9., np.inf, 9.], true_violation=[True, True, True, False],
                             analytic_p90=[8., 9., np.inf, np.inf], analytic_violation=[False, False, True, True],
                             learned_p90=[13., 8., 9., 8.], learned_violation=[True, False, False, False]))
    analytic, learned = report.metrics(rows)
    assert analytic["n"] == learned["n"] == 4
    assert analytic["finite_pairs"] == learned["finite_pairs"] == 1
    assert (analytic["mae_ms"], analytic["median_signed_ms"]) == (3., -3.)
    assert (learned["mae_ms"], learned["median_signed_ms"]) == (2., 2.)
    assert analytic["missed"] == learned["missed"] == 2
    assert analytic["false_alarms"] == 1 and learned["false_alarms"] == 0
    assert analytic["saturation"] == analytic["losses"] == 1
