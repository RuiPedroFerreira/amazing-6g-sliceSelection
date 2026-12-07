import math

import pandas as pd
import pytest

from slicesel.twin import config
from slicesel.twin.analytic import AnalyticTwin, mm1_percentile
from slicesel.twin.transport import TransportShape
from factories import URLLC_FACTOR, make_slice, make_state

CAP_DL = config.CellConfig().dl_capacity_mbps


@pytest.fixture
def twin():
    rows = [{"slice_type": t, "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}
            for t in ("eMBB", "URLLC", "mMTC")]
    return AnalyticTwin(transport=TransportShape.from_flows(pd.DataFrame(rows)))


def test_mm1_percentiles():
    assert mm1_percentile(1.0, 0.5) == pytest.approx(math.log(2))
    assert mm1_percentile(1.0, 0.90) == pytest.approx(2.302585, rel=1e-5)
    assert mm1_percentile(1.0, 0.99) == pytest.approx(4.605170, rel=1e-5)


def test_shared_slice_sees_whole_common_load(twin):
    # 0,5 de fundo + 0,25 do slice → ρ = 0,75
    s = make_slice(devices=10, dl=CAP_DL / 2 / 10 / 0.2 * 0.5, ul=0)
    kpi = twin.predict(make_state([s], background=0.5))["s01"]
    assert kpi.utilization == pytest.approx(0.75)
    # só DL: parte fixa do eMBB em DL + fila de média base × ρ/(1 − ρ)
    fixed = config.RADIO_FIXED_MS[s.nest.slice_type][0]
    queue = config.RADIO_BASE_MS * 0.75 / (1 - 0.75)
    assert kpi.radio_p90_ms == pytest.approx(fixed + queue * math.log(10))
    assert kpi.radio_p99_ms == pytest.approx(fixed + queue * math.log(100))
    assert kpi.transport_p90_ms == pytest.approx(0.5 * 5.0 * 1.5)
    from scipy import integrate
    from slicesel.twin.delay import lognormal_from_percentiles

    transport = lognormal_from_percentiles(kpi.transport_p50_ms, kpi.transport_p90_ms)
    end = kpi.latency_p90_ms - fixed
    cdf, _ = integrate.quad(lambda t: -math.expm1(-(end - t) / queue) * transport.pdf(t), 0.0, end)
    assert cdf == pytest.approx(0.9, abs=1e-7)


def test_dedicated_slice_is_isolated_from_background(twin):
    s = make_slice(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10, isolation="dedicated")
    quiet = twin.predict(make_state([s], background=0.0))["s01"]
    busy = twin.predict(make_state([s], background=0.95))["s01"]
    assert quiet.utilization == busy.utilization == pytest.approx(1 / URLLC_FACTOR)


def test_logical_slice_uses_leftover_but_keeps_its_guarantee(twin):
    s = make_slice(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10, isolation="logical")
    quiet = twin.predict(make_state([s], background=0.0))["s01"]
    busy = twin.predict(make_state([s], background=1.0))["s01"]
    assert quiet.utilization < busy.utilization == pytest.approx(1 / URLLC_FACTOR)


def test_logical_guarantee_is_taken_from_shared_slices(twin):
    shared = make_slice("a", devices=10, dl=CAP_DL * 0.5 / 10 / 0.2, ul=0)
    alone = twin.predict(make_state([shared], background=0.0))["a"].utilization
    guarded = make_slice("b", slice_type="URLLC", devices=1, dl=CAP_DL * 0.2, ul=0,
                         latency=10, isolation="logical")
    together = twin.predict(make_state([shared, guarded], background=0.0))["a"].utilization
    assert together > alone


def test_overload_is_a_violation_with_infinite_delay(twin):
    s = make_slice(devices=10, dl=CAP_DL, ul=0)
    kpi = twin.predict(make_state([s], background=0.9))["s01"]
    assert math.isinf(kpi.latency_p90_ms) and kpi.violation


def test_violation_when_p90_exceeds_nest_latency(twin):
    ok = twin.predict(make_state([make_slice(latency=50)]))["s01"]
    tight = twin.predict(make_state([make_slice(latency=3)]))["s01"]
    assert not ok.violation and tight.violation


def test_slice_kpi_is_the_traffic_weighted_mixture_of_its_cells(twin):
    from scipy import stats

    s = make_slice(devices=10, dl=1, ul=0, cells=(1, 2))
    state = make_state([s], cells=(1, 2)).model_copy(update={"background": {1: 0.1, 2: 0.6}})
    kpi = twin.predict(state)["s01"]
    rho = kpi.per_cell_utilization
    assert rho[2] > 0.6 > rho[1] and kpi.utilization == rho[2]
    fixed = config.RADIO_FIXED_MS[s.nest.slice_type][0]
    means = [config.RADIO_BASE_MS * rho[c] / (1 - rho[c]) for c in (1, 2)]
    # o tráfego divide-se por igual: pesos 1/2
    mix = sum(0.5 * stats.expon(loc=fixed, scale=m).cdf(kpi.radio_p90_ms) for m in means)
    assert mix == pytest.approx(0.9)
    assert fixed + means[0] * math.log(10) < kpi.radio_p90_ms < fixed + means[1] * math.log(10)


def test_one_overloaded_cell_out_of_many_does_not_make_p90_infinite(twin):
    cells = tuple(range(1, 21))
    s = make_slice(devices=20, dl=1, ul=0, cells=cells, latency=50)
    background = {c: 0.1 for c in cells} | {20: 1.0}  # 1 célula em 20 (5 %) saturada
    kpi = twin.predict(make_state([s], cells=cells).model_copy(update={"background": background}))["s01"]
    assert math.isfinite(kpi.radio_p90_ms) and math.isinf(kpi.radio_p99_ms)


def test_p_violation_uses_latency_minus_predicted_radio_p90():
    rows = [{"slice_type": "eMBB", "delay_p50_s": 1.0, "delay_p90_s": r, "pkts_gen": 1, "pkts_drop": 0}
            for r in (1.2, 1.3, 1.5, 4.0, 9.0)]
    shape = TransportShape.from_flows(pd.DataFrame(rows))
    twin = AnalyticTwin(transport=shape)
    s = make_slice(devices=9, dl=1, ul=0, cells=tuple(range(1, 10)), latency=12.0)
    kpi = twin.predict(make_state([s], cells=range(1, 10), background=0.3))["s01"]
    expected = shape.p_exceed(s.nest.slice_type, 9, 12.0 - kpi.radio_p90_ms)
    assert kpi.p_violation == pytest.approx(expected) and 0 < kpi.p_violation < 1
    assert not kpi.violation  # o p90 (mediana) cabe, mas há risco
    loose = twin.predict(make_state([make_slice(latency=200)]))["s01"]
    assert loose.p_violation == 0.0
    saturated = twin.predict(make_state([make_slice(devices=10, dl=CAP_DL, ul=0)], background=0.9))["s01"]
    assert saturated.p_violation == 1.0


def test_truth_does_not_report_p_violation():
    import numpy as np

    from slicesel.twin.truth import HiddenParams, TruthModel

    rows = [{"slice_type": "eMBB", "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}]
    truth = TruthModel(HiddenParams(se_factor={1: 1.0}, radio_base_ms=1.0), TransportShape.from_flows(pd.DataFrame(rows)))
    assert truth.observe(make_state([make_slice()]), np.random.default_rng(0))["s01"].p_violation is None


def test_radio_p90_is_the_worst_direction_with_its_own_fixed_part(twin):
    # URLLC simétrico com pouca carga: o UL (F = 4 ms) passa o DL (F = 3 ms)
    s = make_slice(slice_type="URLLC", devices=1, dl=0.1, ul=0.1, latency=10, isolation="logical")
    kpi = twin.predict(make_state([s], background=0.0))["s01"]
    f_dl, f_ul = config.RADIO_FIXED_MS[s.nest.slice_type]
    assert f_ul < kpi.radio_p90_ms < f_ul + 0.1
    assert set(kpi.per_cell_rho[1]) and kpi.per_cell_rho[1][0] > 0 and kpi.per_cell_rho[1][1] > 0


def test_idle_radio_delay_is_only_the_fixed_part(twin):
    s = make_slice(devices=1, dl=1e-6, ul=0)
    kpi = twin.predict(make_state([s], background=0.0))["s01"]
    assert kpi.radio_p50_ms == pytest.approx(config.RADIO_FIXED_MS[s.nest.slice_type][0], abs=1e-6)
