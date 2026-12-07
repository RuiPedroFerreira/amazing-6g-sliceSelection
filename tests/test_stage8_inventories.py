from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import roc_auc_score


@pytest.fixture
def inventories(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import stage8_inventories
    return stage8_inventories


def test_paired_bootstrap_matches_expanded_hours_with_ties(inventories):
    rows = pd.DataFrame(dict(time=[0, 0, 1, 2, 2], true_violation=[True, False, False, True, True],
                             analytic_risk=[.2, .2, .4, .9, .8], learned_risk=[.1, .2, .1, .7, .7]))
    weights = np.array([[1, 1, 1], [2, 1, 0], [0, 1, 2], [0, 0, 3]])
    actual = inventories.bootstrap_differences(rows, pd.Index(range(3)), weights)
    for (brier, auc), counts in zip(actual, weights, strict=True):
        sample = rows.loc[rows.index.repeat(counts[rows.time])]
        y = sample.true_violation
        error_delta = (sample.learned_risk - y) ** 2 - (sample.analytic_risk - y) ** 2
        assert brier == pytest.approx(error_delta.mean())
        if y.nunique() == 2:
            assert auc == pytest.approx(roc_auc_score(y, sample.learned_risk) - roc_auc_score(y, sample.analytic_risk))
        else:
            assert np.isnan(auc)


def test_extension_weights_inventories_equally(inventories):
    def make(seed, size):
        positive = np.arange(size) % 2 == 0
        return pd.DataFrame(dict(seed=seed, time=0, true_violation=positive, learned_risk=seed / 10,
                                 analytic_risk=.5, learned_violation=False, analytic_violation=False,
                                 true_p90=12., learned_p90=12. + seed, analytic_p90=12., outcome="finite"),
                            index=range(size))
    original = pd.concat([make(1, 2), make(4, 2)])
    extra = pd.concat([make(seed, seed * 2) for seed in inventories.ADDITIONAL])
    risk, delay = inventories.summarize(original, extra, .1)
    all_events = risk[risk.population == "all"].set_index("cohort")
    members = all_events.loc[["5", "6", "7", "8"]]
    mean = all_events.loc["mean_5_8"]
    assert mean.learned_brier == pytest.approx(members.learned_brier.mean())
    assert mean.brier_lo == pytest.approx(mean.learned_brier - mean.analytic_brier)
    assert mean.n == members.n.sum()
    learned = delay[(delay.cohort == "mean_5_8") & (delay.engine == "learned")].iloc[0]
    assert learned.mae_ms == pytest.approx(6.5)
