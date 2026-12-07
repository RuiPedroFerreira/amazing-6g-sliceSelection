"""Escalas de valor: sinais, pontos de mudança e âncoras do pedido."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "twin"))  # factories

from slicesel.intent.request import Criterion  # noqa: E402
from slicesel.twin.transport import TransportShape  # noqa: E402
from slicesel.mcdm import scales  # noqa: E402
from slicesel.mcdm.scales import Anchors  # noqa: E402

SHAPE = TransportShape.from_flows(pd.DataFrame(
    [{"slice_type": t, "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}
     for t in ("eMBB", "URLLC", "mMTC")]
))

A = Anchors(qos_headroom=0.4, resource_prb=200.0)


def test_qos_breakpoints():
    assert scales.qos_value(-1.0, A) == (0.0, False)
    assert scales.qos_value(0.0, A) == (0.5, False)  # cumprir exatamente o SLA
    assert scales.qos_value(-0.5, A)[0] == pytest.approx(0.25)
    assert scales.qos_value(0.2, A)[0] == pytest.approx(0.75)
    assert scales.qos_value(0.4, A) == (1.0, False)  # folga sem fila
    assert scales.qos_value(0.5, A) == (1.0, True)  # acima da âncora: saturação registada


def test_qos_positive_without_headroom_is_a_model_inconsistency():
    with pytest.raises(ValueError, match="folga"):
        scales.qos_value(0.1, Anchors(qos_headroom=-0.1, resource_prb=1.0))
    assert scales.qos_value(-0.2, Anchors(qos_headroom=-0.1, resource_prb=1.0))[0] == pytest.approx(0.4)


def test_resources_distinguish_freeing_from_consuming():
    assert scales.resource_value(-200, A) == (1.0, False)
    assert scales.resource_value(0, A) == (0.5, False)
    assert scales.resource_value(200, A) == (0.0, False)
    assert scales.resource_value(300, A) == (0.0, True)


def test_risk_is_piecewise_linear_and_steep_near_zero():
    for delta, value in scales.RISK_POINTS:
        assert scales.risk_value(delta, A)[0] == pytest.approx(value)
    assert scales.risk_value(0.025, A)[0] == pytest.approx(0.3)
    assert scales.risk_value(0.5, A)[0] < scales.risk_value(0.05, A)[0]  # um aumento grande continua pior


def test_time_and_isolation():
    assert scales.time_value(0, A) == (1.0, False) and scales.time_value(15, A)[0] == pytest.approx(5 / 6)
    assert scales.time_value(120, A) == (0.0, True)
    assert [scales.isolation_value(k, A)[0] for k in range(2, 8)] == [0, 0.10, 0.45, 0.55, 0.90, 1.0]
    with pytest.raises(ValueError):
        scales.isolation_value(1, A)


def test_wide_anchors():
    w = scales.wide_anchors(131)
    assert w.resource_prb == 131 * 2 * 273
    assert scales.qos_value(0.3, w)[0] == pytest.approx(0.65)
    assert scales.risk_value(0.1, w)[0] == pytest.approx(0.45)


def test_request_anchors_use_the_predictor_parameters():
    from factories import make_nest

    from slicesel.twin import reservation
    from slicesel.twin.analytic import AnalyticTwin
    from slicesel.twin.inventory import nominal_per_cell

    twin = AnalyticTwin(transport=SHAPE)
    shared = make_nest("eMBB", cells=(1, 2), devices=10, dl=10, ul=5, latency=20)
    a = scales.request_anchors(shared, twin)
    t90 = SHAPE.predict("eMBB", 2)[1]
    assert a.qos_headroom == pytest.approx((20 - 10 - t90) / 20)  # pior sentido ativo: F UL = 10 ms
    assert a.resource_prb == pytest.approx(scales.prb_equivalents(*nominal_per_cell(shared)) * 2)
    dl_only = make_nest("eMBB", cells=(1, 2), devices=10, dl=10, ul=0, latency=20)
    assert scales.request_anchors(dl_only, twin).qos_headroom == pytest.approx((20 - 6 - t90) / 20)
    logical = make_nest("URLLC", cells=(1,), devices=10, dl=2, ul=2, latency=10, isolation="logical")
    f = reservation.sizing(logical, SHAPE).factor
    dl, ul = nominal_per_cell(logical)
    assert scales.request_anchors(logical, twin).resource_prb == pytest.approx(
        max(1.0, scales.prb_equivalents(dl * f[0], ul * f[1])))


def test_values_report_outside_anchors():
    raw = {Criterion.QOS_FIT: 0.1, Criterion.RESOURCE_COST: 500.0, Criterion.ISOLATION: 4.0,
           Criterion.SLA_RISK: 0.0, Criterion.DEPLOYMENT_TIME: 5.0}
    v, outside = scales.values(raw, A)
    assert outside == (Criterion.RESOURCE_COST,) and v[Criterion.ISOLATION] == 0.45
