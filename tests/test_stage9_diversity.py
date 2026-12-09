from pathlib import Path

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import stage9_diversity
    return stage9_diversity


def test_matched_histories_preserve_hour_and_type_without_using_labels(study):
    fit = pd.DataFrame([dict(seed=s, time=t, slice_type=k, service=f"{k}{i}", true_violation=i % 2 == 0)
                        for s in range(1, 9) for t in (1, 2) for k in ("A", "B") for i in range(s + 1)])
    arms = dict(study.training_sets(fit))
    flipped = dict(study.training_sets(fit.assign(true_violation=~fit.true_violation)))
    base_counts = arms["full_3"].groupby(["time", "slice_type"]).size()
    for name, rows in arms.items():
        assert rows.index.equals(flipped[name].index)
        if name.startswith("matched"):
            assert rows.seed.max() <= int(name.split("_")[1])
            assert rows.index.is_unique
            pd.testing.assert_series_equal(rows.groupby(["time", "slice_type"]).size(), base_counts)
    assert not arms["matched_8_19"].index.equals(arms["matched_8_29"].index)


def test_held_out_seed_cannot_enter_fit_even_at_a_training_hour(study):
    rows = pd.DataFrame([dict(seed=s, service="x", time=study.TRAIN.isoformat(),
                              feature_time=(study.TRAIN - study.LAG).isoformat(), split="train")
                         for s in range(1, 10)])
    with pytest.raises(ValueError, match="Only inventories"):
        study.split_history(rows)


def test_scores_pair_models_and_weight_test_networks_equally(study, monkeypatch):
    monkeypatch.setattr(study, "TEST_SEEDS", (9, 10))
    rows = []
    for seed, n in [(9, 2), (10, 4)]:
        for i in range(n):
            pos = bool(i % 2)
            rows.append(dict(seed=seed, time=i % 2, true_violation=pos, true_p90=12., outcome="finite",
                             analytic_risk=float(pos), full_3_risk=.5, other_risk=float(not pos),
                             analytic_p90=12., full_3_p90=13., other_p90=seed + 4.))
    rows = pd.DataFrame(rows)
    rows.loc[0, "other_p90"] = np.inf
    scores = study.score(rows, ["full_3", "other"])
    means = scores[(scores.seed == "mean") & (scores.model == "other")]
    auc = means[(means.population == "all") & (means.metric == "auc")].iloc[0]
    assert auc.delta_analytic == -1 and auc.delta_full_3 == -.5
    assert (auc.lo_full_3, auc.hi_full_3) == (-.5, -.5)
    delay = means[means.metric == "mae_ms"].iloc[0]
    assert delay.n == 5 and delay.value == 1.5
    assert scores[(scores.seed == "mean") & (scores.metric == "mae_ms")].n.eq(5).all()


def test_three_inventory_reference_reproduces_the_stage8_model(study):
    from slicesel.datasets import data_dir
    from slicesel.twin.learned import LearnedTwin

    folder = data_dir() / "processed/stage8-revised"
    if not (folder / "telemetry.csv.gz").exists() or not (folder / "test-pairs.csv.gz").exists():
        pytest.skip("Stage 8 results are not in data/processed")
    history = pd.read_csv(folder / "telemetry.csv.gz")
    fit = pd.concat([history[history.split == s] for s in ("train", "validation")])
    assert set(fit.seed) == {1, 2, 3}
    model = LearnedTwin.fit(fit, depth=study.DELAY_DEPTH, risk_depth=study.RISK_DEPTH)
    pairs = pd.read_csv(folder / "test-pairs.csv.gz")
    pairs = pairs[pairs.split == "test"]
    pred = model.predict_rows(pairs, pairs.target_ms)
    np.testing.assert_allclose(pred.learned_risk, pairs.learned_risk, rtol=1e-9, atol=1e-12)
    np.testing.assert_allclose(pred.learned_p90, pairs.learned_p90, rtol=1e-9, atol=1e-12)
