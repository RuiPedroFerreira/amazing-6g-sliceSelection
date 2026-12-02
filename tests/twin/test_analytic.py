import math

import pandas as pd
import pytest

from slicesel.twin import config
from slicesel.twin.analytic import AnalyticTwin, mm1_percentile
from slicesel.twin.transport import TransportShape
from factories import make_slice, make_state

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
    mean = config.RADIO_BASE_MS / (1 - 0.75)
    assert kpi.radio_p90_ms == pytest.approx(mean * math.log(10))
    assert kpi.radio_p99_ms == pytest.approx(mean * math.log(100))
    assert kpi.transport_p90_ms == pytest.approx(0.5 * 5.0 * 1.5)
    assert kpi.latency_p90_ms == pytest.approx(kpi.radio_p90_ms + kpi.transport_p90_ms)


def test_dedicated_slice_is_isolated_from_background(twin):
    s = make_slice(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10, isolation="dedicated")
    quiet = twin.predict(make_state([s], background=0.0))["s01"]
    busy = twin.predict(make_state([s], background=0.95))["s01"]
    assert quiet.utilization == busy.utilization == pytest.approx(1 / config.RESERVATION_HEADROOM)


def test_logical_slice_uses_leftover_but_keeps_its_guarantee(twin):
    s = make_slice(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10, isolation="logical")
    quiet = twin.predict(make_state([s], background=0.0))["s01"]
    busy = twin.predict(make_state([s], background=1.0))["s01"]
    assert quiet.utilization < busy.utilization == pytest.approx(1 / config.RESERVATION_HEADROOM)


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
    means = [config.RADIO_BASE_MS / (1 - rho[c]) for c in (1, 2)]
    # o tráfego divide-se por igual: pesos 1/2
    mix = sum(0.5 * stats.expon(scale=m).cdf(kpi.radio_p90_ms) for m in means)
    assert mix == pytest.approx(0.9)
    assert means[0] * math.log(10) < kpi.radio_p90_ms < means[1] * math.log(10)


def test_one_overloaded_cell_out_of_many_does_not_make_p90_infinite(twin):
    cells = tuple(range(1, 21))
    s = make_slice(devices=20, dl=1, ul=0, cells=cells, latency=50)
    background = {c: 0.1 for c in cells} | {20: 1.0}  # 1 célula em 20 (5 %) saturada
    kpi = twin.predict(make_state([s], cells=cells).model_copy(update={"background": background}))["s01"]
    assert math.isfinite(kpi.radio_p90_ms) and math.isinf(kpi.radio_p99_ms)
