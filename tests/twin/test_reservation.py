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


def test_rho_max_puts_fixed_part_queue_and_transport_on_the_latency():
    rho = reservation.rho_max(latency_ms=10.0, transport_p90_ms=0.9, fixed_ms=3.0)
    # F + ln(10) × base × ρ/(1 − ρ) + transporte = latência; o transporte desconta-se uma vez
    assert 3.0 + math.log(10) * config.RADIO_BASE_MS * rho / (1 - rho) + 0.9 == pytest.approx(10.0)
    q = 10.0 - 0.9 - 3.0
    assert rho == pytest.approx(q / (q + math.log(10) * config.RADIO_BASE_MS))


def test_reference_values_of_stage_3_1():
    # CLAUDE.md, etapa 3.1 ponto 3, com o transporte de 9 células (1 / 5 / 20 ms)
    cases = {"URLLC": (10, 1.0, (0.723, 0.685)), "eMBB": (20, 5.0, (0.796, 0.685)), "mMTC": (120, 20.0, (0.975, 0.972))}
    for t, (lat, t90, expected) in cases.items():
        fixed = config.RADIO_FIXED_MS[t]
        got = tuple(reservation.rho_max(lat, t90, f) for f in fixed)
        assert got == pytest.approx(expected, abs=1e-3), t


def test_sizing_is_per_slice_and_per_direction(shape):
    loose = reservation.sizing(make_nest("URLLC", latency=10.0, isolation="logical"), shape)
    tight = reservation.sizing(make_nest("URLLC", latency=8.0, isolation="logical"), shape)
    assert all(t < l for t, l in zip(tight.rho_max, loose.rho_max))
    assert loose.rho_max[1] < loose.rho_max[0]  # o UL tem a parte fixa maior
    assert loose.factor == pytest.approx(tuple(1 / r for r in loose.rho_max))


def test_minimum_factor(shape):
    relaxed = reservation.sizing(make_nest("mMTC", latency=120.0), shape)
    assert min(relaxed.rho_max) > 1 / 1.1
    assert relaxed.factor == pytest.approx((config.MIN_RESERVATION_FACTOR,) * 2)


def test_budget_too_small_is_an_error():
    with pytest.raises(ValueError, match="parte fixa"):
        reservation.rho_max(latency_ms=3.0, transport_p90_ms=0.9, fixed_ms=3.0)


def test_dedicated_slice_at_nominal_use_meets_exactly_its_latency(shape):
    nest = dict(slice_type="URLLC", devices=10, dl=2, ul=2, latency=10.0, isolation="dedicated")
    sizing = reservation.sizing(make_nest(**nest), shape)
    kpi = AnalyticTwin(transport=shape).predict(make_state([make_slice(sizing=sizing, **nest)]))["s01"]
    assert kpi.per_cell_rho[1] == pytest.approx(sizing.rho_max)
    assert kpi.latency_p90_ms == pytest.approx(10.0)  # os dois sentidos chegam à latência
    assert not kpi.violation
