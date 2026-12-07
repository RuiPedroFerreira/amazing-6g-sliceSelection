import numpy as np
import pandas as pd
import pytest

from factories import SIZING, make_nest, make_slice, make_state
from slicesel.twin.inventory import Tenant
from slicesel.twin.learned import FEATURES, LearnedTwin, features


def test_directional_features_include_the_worst_cell_and_tenant_footprint():
    tenant = Tenant(tenant_id="t", nest=make_nest(cells=(2,), dl=0, ul=4), sizing=SIZING)
    host = make_slice(cells=(1, 2)).model_copy(update={"tenants": (tenant,)})
    state = make_state([host], cells=(1, 2)).model_copy(update={"background": {1: 0.1, 2: 0.7}})
    x = features(state)
    assert list(x.columns) == list(FEATURES)
    assert list(x.index) == ["s01", "s01/t"]
    assert x.loc["s01", "prb_mean_dl"] < x.loc["s01", "prb_max_dl"]
    assert x.loc["s01", "rho_mean_dl"] < x.loc["s01", "rho_max_dl"]
    assert x.loc["s01/t", "prb_max_dl"] == x.loc["s01", "prb_max_dl"]
    assert x.loc["s01/t", "demand_mbps_per_cell_dl"] == 0
    assert x.loc["s01/t", "demand_mbps_per_cell_ul"] > 0


def test_learned_fit_excludes_loss_even_if_p90_is_finite_and_predicts_three_classes():
    x = pd.concat([features(make_state([make_slice()]))] * 90, ignore_index=True)
    x["profile_dummy"] = np.inf  # Unrecognised columns, including labels, never enter X.
    x["prb_mean_dl"] = np.repeat([10, 100, 300], 30)
    x["outcome"] = np.repeat(["finite", "loss", "saturation"], 30)
    x["true_p90"] = np.repeat([8., 333., np.inf], 30)
    x["target_ms"] = 20.
    x["true_violation"] = x.outcome.ne("finite")
    model = LearnedTwin.fit(x, 2)
    assert np.allclose(model.delay.predict(x.loc[:, FEATURES]), 8)
    pred = model.predict_rows(x, np.full(len(x), 20))
    assert list(pred.learned_outcome) == list(x.outcome)
    assert list(pred.learned_risk > .5) == list(x.true_violation)
    assert list(pred.learned_violation) == list(x.outcome.ne("finite"))
    assert np.isinf(pred.learned_p90[x.outcome.eq("saturation")]).all()
    assert pred.learned_p90[x.outcome.eq("loss")].isna().all()


def test_single_class_history_and_normal_prediction_entry_point():
    state = make_state([make_slice()])
    history = features(state).assign(outcome="finite", true_p90=12., target_ms=20., true_violation=False)
    model = LearnedTwin.fit(history, 1)
    assert model.predict(state).loc["s01", "learned_p90"] == 12.
    assert model.predict(state).loc["s01", "learned_risk"] == 0.
    assert model.predict(make_state()).empty
    with pytest.raises(ValueError, match="finite"):
        LearnedTwin.fit(history.assign(outcome="loss"), 1)


def test_risk_learns_finite_exceedances_and_uses_the_requested_target():
    x = pd.concat([features(make_state([make_slice()]))] * 100, ignore_index=True)
    x["outcome"] = "finite"
    x["true_p90"] = np.tile([8., 8., 8., 12., 12.], 20)
    x["target_ms"] = np.repeat([10., 20.], 50)
    x["true_violation"] = x.true_p90 > x.target_ms
    model = LearnedTwin.fit(x, 1)
    rows = x.iloc[:2]
    predictions = model.predict_rows(rows, [10., 20.])
    assert not predictions.learned_violation.any()
    assert predictions.learned_risk.iloc[0] == pytest.approx(.4, abs=.01)
    assert predictions.learned_risk.iloc[1] < .01
