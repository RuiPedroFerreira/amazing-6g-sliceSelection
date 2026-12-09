import math

import numpy as np
import pandas as pd
import pytest

from slicesel.nest.schema import SliceType
from slicesel.twin import config
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel
from factories import make_slice, make_state


@pytest.fixture
def shape():
    rows = [{"slice_type": "eMBB", "delay_p50_s": d, "delay_p90_s": d * 1.3, "pkts_gen": 1,
             "pkts_drop": 0} for d in (1.0, 2.0, 4.0)]
    return TransportShape.from_flows(pd.DataFrame(rows))


def test_hidden_params_are_drawn_per_cell_and_reproducible():
    a = HiddenParams.draw(cells=range(1, 101), seed=1)
    assert a == HiddenParams.draw(cells=range(1, 101), seed=1)
    factors = np.array(list(a.se_factor.values()))
    assert factors.min() >= 0.8 and factors.max() <= 1.2 and factors.std() > 0.05
    assert a.radio_base_ms != config.RADIO_BASE_MS


def test_hidden_params_do_not_share_the_scenario_random_stream():
    # The inventory generator uses default_rng(seed); the hidden truth must be independent of it.
    cells = range(1, 132)
    for seed in (1, 2, 3):
        drawn = np.array(list(HiddenParams.draw(cells=cells, seed=seed).se_factor.values()))
        scenario_stream = np.random.default_rng(seed).uniform(0.8, 1.2, len(cells))
        assert not np.isclose(drawn[:, None], scenario_stream[None, :], rtol=0, atol=1e-12).any()


def test_hidden_radio_base_is_centred_on_the_predictor():
    from slicesel.twin.truth import BIASED_RADIO_BASE

    bases = np.array([HiddenParams.draw(cells=[1], seed=k).radio_base_ms for k in range(400)])
    assert bases.min() >= 0.8 * config.RADIO_BASE_MS and bases.max() <= 1.2 * config.RADIO_BASE_MS
    assert bases.mean() == pytest.approx(config.RADIO_BASE_MS, abs=0.02)
    biased = HiddenParams.draw(cells=[1], seed=0, radio_base_range=BIASED_RADIO_BASE).radio_base_ms
    assert 1.1 * config.RADIO_BASE_MS <= biased <= 1.5 * config.RADIO_BASE_MS


def test_truth_radio_tail_is_heavier_than_exponential(shape):
    hidden = HiddenParams(se_factor={1: 1.0}, radio_base_ms=config.RADIO_BASE_MS,
                          activity_sigma=0.0)
    state = make_state([make_slice(devices=10, dl=50, ul=0)], background=0.3)
    truth = TruthModel(hidden, shape).observe(state, np.random.default_rng(0))["s01"]
    pred = AnalyticTwin(transport=shape).predict(state)["s01"]
    assert truth.utilization == pytest.approx(pred.utilization)
    assert truth.radio_p99_ms > pred.radio_p99_ms
    assert truth.radio_p90_ms > pred.radio_p90_ms


def test_truth_activity_is_random_but_capped(shape):
    hidden = HiddenParams(se_factor={1: 1.0}, radio_base_ms=1.0, activity_sigma=0.3)
    state = make_state([make_slice(devices=10, dl=10, ul=0)])
    model = TruthModel(hidden, shape)
    utils = {model.observe(state, np.random.default_rng(i))["s01"].utilization for i in range(20)}
    assert len(utils) > 10
    cap = config.CellConfig().dl_capacity_mbps
    assert max(utils) <= 10 * 10 / cap + 1e-12


def test_truth_transport_resamples_real_flows(shape):
    hidden = HiddenParams(se_factor={1: 1.0}, radio_base_ms=1.0, activity_sigma=0.0)
    state = make_state([make_slice(devices=1, dl=1, ul=0)])
    model = TruthModel(hidden, shape)
    p50s = {round(model.observe(state, np.random.default_rng(i))["s01"].transport_p50_ms, 6)
            for i in range(60)}
    m = 2.0  # mediana dos p50
    scale, _ = shape.scale_rule(SliceType.EMBB)  # a mesma escala do preditor (decisão 15)
    assert p50s == {round(scale * d / m, 6) for d in (1.0, 2.0, 4.0)}


def test_truth_transport_is_drawn_per_cell_and_mixed(shape):
    hidden = HiddenParams(se_factor={1: 1.0, 2: 1.0}, radio_base_ms=1.0, activity_sigma=0.0)
    state = make_state([make_slice(devices=2, dl=1, ul=0, cells=(1, 2))], cells=(1, 2))
    model = TruthModel(hidden, shape)
    values = {round(model.observe(state, np.random.default_rng(i))["s01"].transport_p50_ms, 6)
              for i in range(80)}
    scale, _ = shape.scale_rule(SliceType.EMBB)
    single = {round(scale * d / 2.0, 6) for d in (1.0, 2.0, 4.0)}
    assert values - single  # há misturas de duas células diferentes


def test_lost_flow_in_truth_is_a_violation():
    rows = [{"slice_type": "eMBB", "delay_p50_s": math.nan, "delay_p90_s": math.nan,
             "pkts_gen": 1, "pkts_drop": 1},
            {"slice_type": "eMBB", "delay_p50_s": 1.0, "delay_p90_s": 1.0, "pkts_gen": 1, "pkts_drop": 0}]
    lossy = TransportShape.from_flows(pd.DataFrame(rows))
    lossy = lossy.with_p_lost({"eMBB": 1.0})
    hidden = HiddenParams(se_factor={1: 1.0}, radio_base_ms=1.0, activity_sigma=0.0)
    kpi = TruthModel(hidden, lossy).observe(make_state([make_slice(latency=100)]),
                                            np.random.default_rng(0))["s01"]
    assert math.isinf(kpi.latency_p90_ms) and kpi.violation and kpi.lost


def test_hidden_fixed_radio_part_is_per_cell_and_centred():
    a = HiddenParams.draw(cells=range(1, 401), seed=3)
    f = np.array(list(a.fixed_factor.values()))
    assert f.min() >= 0.8 and f.max() <= 1.2 and f.mean() == pytest.approx(1.0, abs=0.03)
    # sorteado depois da eficiência espetral e da base: estes não mudam com a etapa 3.1
    from slicesel.twin.truth import HIDDEN_STREAM
    rng = np.random.default_rng([3, HIDDEN_STREAM])
    assert list(a.se_factor.values()) == pytest.approx(list(rng.uniform(0.8, 1.2, size=400)))


def test_truth_idle_radio_delay_is_the_cell_fixed_part(shape):
    hidden = HiddenParams(se_factor={1: 1.0}, radio_base_ms=1.0, activity_sigma=0.0, fixed_factor={1: 1.2})
    s = make_slice(devices=1, dl=1e-6, ul=0)
    kpi = TruthModel(hidden, shape).observe(make_state([s]), np.random.default_rng(0))["s01"]
    assert kpi.radio_p50_ms == pytest.approx(1.2 * config.RADIO_FIXED_MS[s.nest.slice_type][0], abs=1e-6)


def test_paired_observations_preserve_service_draws_across_inventory_changes(shape):
    model = TruthModel(HiddenParams.draw([1, 2], 14), shape)
    common = make_slice("service", cells=(1,))
    base = make_state([common], cells=(1, 2))
    other = make_slice("unrelated", cells=(2,))
    larger = make_state([other, common], cells=(1, 2))
    first = model.observe(base, np.random.default_rng(42), paired_key=(14, 3))
    second = model.observe(larger, np.random.default_rng(7), paired_key=(14, 3))
    assert first["service"] == second["service"]
