import math

import pandas as pd
import pytest

from slicesel.twin import config, reservation
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.transport import TransportShape
from factories import make_nest, make_slice, make_state


@pytest.fixture
def shape():
    rows = [{"slice_type": t, "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}
            for t in ("eMBB", "URLLC", "mMTC")]
    return TransportShape.from_flows(pd.DataFrame(rows))


def test_rho_max_puts_radio_plus_transport_p90_on_the_latency():
    rho = reservation.rho_max(latency_ms=10.0, transport_p90_ms=0.9)
    # o transporte desconta-se uma só vez: 10 − 0,9 = 9,1 ms para o p90 rádio
    assert math.log(10) * config.RADIO_BASE_MS / (1 - rho) == pytest.approx(9.1)


def test_sizing_is_per_slice_with_its_own_latency(shape):
    loose = reservation.sizing(make_nest("URLLC", latency=10.0, isolation="logical"), shape)
    tight = reservation.sizing(make_nest("URLLC", latency=6.0, isolation="logical"), shape)
    assert tight.rho_max < loose.rho_max and tight.factor > loose.factor
    assert loose.factor == pytest.approx(1 / loose.rho_max)


def test_minimum_factor(shape):
    relaxed = reservation.sizing(make_nest("mMTC", latency=120.0), shape)
    assert relaxed.rho_max > 1 / 1.1 and relaxed.factor == pytest.approx(config.MIN_RESERVATION_FACTOR)


def test_budget_too_small_is_an_error():
    with pytest.raises(ValueError, match="orçamento"):
        reservation.rho_max(latency_ms=3.0, transport_p90_ms=0.9)


def test_dedicated_slice_at_nominal_use_meets_exactly_its_latency(shape):
    nest = dict(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10.0, isolation="dedicated")
    sizing = reservation.sizing(make_nest(**nest), shape)
    kpi = AnalyticTwin(transport=shape).predict(make_state([make_slice(sizing=sizing, **nest)]))["s01"]
    assert kpi.utilization == pytest.approx(sizing.rho_max)
    assert kpi.latency_p90_ms == pytest.approx(10.0)
    assert not kpi.violation
