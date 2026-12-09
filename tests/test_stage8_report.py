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
    for boundary, before, after in ((report.VALID, "train", "validation"), (report.TEST, "validation", "test"),
                                    (report.END, "test", "stress")):
        assert report.split_at(boundary.tz_convert("UTC")) == after
        assert report.split_at(boundary - pd.Timedelta(seconds=1)) == before
    assert report.split_at(report.TRAIN) == "train"
    for outside in (report.TRAIN - pd.Timedelta(seconds=1), report.STRESS_END):
        with pytest.raises(ValueError):
            report.split_at(outside)


def test_periods_are_the_month_split(report):
    assert report.TRAIN == pd.Timestamp("2013-11-04", tz="Europe/Rome")
    assert (report.VALID, report.TEST, report.END, report.STRESS_END) == tuple(
        pd.Timestamp(d, tz="Europe/Rome") for d in ("2013-11-25", "2013-12-02", "2013-12-16", "2014-01-02"))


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


def test_unseen_network_cannot_enter_training(report, tmp_path):
    t = report.TRAIN
    rows = pd.DataFrame([dict(time=t.isoformat(), feature_time=(t-report.LAG).isoformat(),
                              split="train", service="s1", seed=seed, analytic_risk=.1)
                         for seed in (*report.SEEDS, report.NEW_SEED)])
    with pytest.raises(ValueError, match="only appear at test or stress"):
        report.compare(rows, tmp_path)


def test_risk_scores_cover_finite_violations_and_single_class_subgroups(report):
    rows = pd.DataFrame(dict(outcome=["finite", "finite", "saturation"],
                             true_violation=[True, False, True],
                             analytic_risk=[.2, .8, 1.], learned_risk=[.9, .1, 1.]))
    results, curves = report.risk_results(rows, "known")
    finite = [r for r in results if r["population"] == "finite"]
    assert [r["roc_auc"] for r in finite] == [0., 1.]
    assert [r["brier"] for r in finite] == pytest.approx([.64, .01])
    assert {pt["population"] for pt in curves} == {"all", "finite"}
    results, curves = report.risk_results(rows.iloc[[2]], "new")
    assert not curves
    assert all(np.isnan(r["roc_auc"]) for r in results)


def test_bootstrap_pools_unequal_hours_in_pairs(report):
    rows = pd.DataFrame(dict(time=[1, 1, 1, 2], outcome="finite", true_p90=10.,
                             analytic_p90=10., learned_p90=[11., 11., 11., 13.]))
    assert report.mae_difference(rows) == pytest.approx((1.5, 1., 3.))
