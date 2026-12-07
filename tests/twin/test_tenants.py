"""Inquilinos (decisão 1 da etapa 4)."""

import json

import numpy as np
import pandas as pd
import pytest
from factories import SIZING, make_nest, make_slice, make_state
from golden_etapa3 import GOLDEN, build

from slicesel.twin import config
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.inventory import (
    ActiveSlice,
    ReservationSizing,
    Tenant,
    TwinState,
    cell_usage,
    reservation_per_cell,
    rho_limit,
    slice_demand,
    slice_nominal,
)
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel


def _without_tenants_key(state: dict) -> dict:
    return {**state, "slices": [{k: v for k, v in s.items() if k != "tenants"} for s in state["slices"]]}


def test_stage3_snapshots_are_unchanged_with_no_tenants():
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    current = build()
    assert current.keys() == expected.keys()
    for case, now in current.items():
        assert all(s["tenants"] == [] for s in now["state"]["slices"])
        assert _without_tenants_key(now["state"]) == _without_tenants_key(expected[case]["state"]), case
        assert now["predicted"] == expected[case]["predicted"], case  # igualdade exata
        assert now["observed"] == expected[case]["observed"], case


def test_stage3_snapshot_json_without_tenants_still_loads():
    state = json.loads(GOLDEN.read_text(encoding="utf-8"))["low-1"]["state"]
    loaded = TwinState.model_validate(state)
    assert all(s.tenants == () for s in loaded.slices)


def _tenant(tid="t1", reserved=False, sizing=SIZING, **nest):
    return Tenant(tenant_id=tid, nest=make_nest(**nest), sizing=sizing, reserved=reserved)


def test_tenant_demand_is_spread_over_its_own_cells_with_its_type_activity():
    host = make_slice(devices=10, dl=10, ul=0, cells=(1, 2), latency=20)
    guest = _tenant(slice_type="URLLC", devices=3, dl=2, ul=2, cells=(2, 3), latency=10)
    s = host.model_copy(update={"tenants": (guest,)})
    d = slice_demand(s)
    own = 10 * 10 * 0.2 / 2
    urllc = 3 * 2 * config.ACTIVITY_FACTOR[guest.nest.slice_type][0] / 2
    assert d[1][0] == pytest.approx(own)
    assert d[2][0] == pytest.approx(own + urllc)
    assert d[3][0] == pytest.approx(urllc)
    assert s.footprint == (1, 2, 3)
    assert slice_nominal(s)[3][1] == pytest.approx(urllc)  # URLLC é simétrico


def test_only_reserved_tenants_enter_the_reservation():
    host = make_slice(devices=10, dl=10, ul=0, cells=(1,), isolation="logical")
    a1 = host.model_copy(update={"tenants": (_tenant(devices=5, dl=10, ul=0),)})
    a2 = host.model_copy(update={"tenants": (_tenant(devices=5, dl=10, ul=0, reserved=True),)})
    own = reservation_per_cell(host, 1)[0]
    assert reservation_per_cell(a1, 1)[0] == own
    assert reservation_per_cell(a2, 1)[0] == pytest.approx(own * 1.5)


def test_rho_limit_is_the_tightest_service_in_the_cell():
    tight = ReservationSizing.symmetric(0.5, 2.0)
    s = make_slice(cells=(1, 2)).model_copy(update={"tenants": (_tenant(cells=(2,), sizing=tight),)})
    assert rho_limit(s, 1) == SIZING.rho_max
    assert rho_limit(s, 2) == (0.5, 0.5)


def test_mmtc_tenant_devices_count_in_the_cell():
    host = make_slice(cells=(1,))
    s = host.model_copy(update={"tenants": (_tenant(slice_type="mMTC", devices=4000, dl=0.5, ul=0.5),)})
    assert cell_usage(make_state([s]), 1).mmtc_devices == 4000


def test_tenant_cells_must_be_in_the_state():
    s = make_slice(cells=(1,)).model_copy(update={"tenants": (_tenant(cells=(9,)),)})
    with pytest.raises(ValueError, match="fora do estado"):
        make_state([s], cells=(1,))


def test_tenant_ids_are_unique_and_without_slash():
    with pytest.raises(ValueError, match="repetido"):
        ActiveSlice.model_validate({**dict(make_slice()), "tenants": (_tenant(), _tenant())})
    with pytest.raises(ValueError):
        _tenant(tid="a/b")


def _shape():
    rows = [{"slice_type": t, "delay_p50_s": 1.0, "delay_p90_s": 1.5, "pkts_gen": 1, "pkts_drop": 0}
            for t in ("eMBB", "URLLC")]
    return TransportShape.from_flows(pd.DataFrame(rows))


def test_predictor_and_truth_report_each_tenant_as_a_service():
    host = make_slice(devices=10, dl=10, ul=0, cells=(1, 2), latency=20)
    guest = _tenant(slice_type="URLLC", devices=3, dl=2, ul=2, cells=(2,), latency=10)
    state = make_state([host.model_copy(update={"tenants": (guest,)})], cells=(1, 2), background=0.3)
    shape = _shape()
    pred = AnalyticTwin(transport=shape).predict(state)
    assert set(pred) == {"s01", "s01/t1"}
    kpi = pred["s01/t1"]
    assert kpi.target_latency_ms == 10 and set(kpi.per_cell_utilization) == {2}
    assert kpi.per_cell_utilization[2] == pred["s01"].per_cell_utilization[2]  # o ρ é o do slice
    assert kpi.transport_p90_ms == pytest.approx(shape.predict(guest.nest.slice_type, 1)[1])
    truth = TruthModel(HiddenParams(se_factor={1: 1.0, 2: 1.0}, radio_base_ms=1.0), shape)
    assert set(truth.observe(state, np.random.default_rng(0))) == {"s01", "s01/t1"}


def test_tenant_load_raises_the_host_utilization():
    host = make_slice(devices=10, dl=10, ul=0, cells=(1,))
    alone = AnalyticTwin(transport=_shape()).predict(make_state([host], background=0.3))["s01"]
    shared = host.model_copy(update={"tenants": (_tenant(devices=10, dl=10, ul=0),)})
    both = AnalyticTwin(transport=_shape()).predict(make_state([shared], background=0.3))["s01"]
    assert both.utilization > alone.utilization


def test_local_resizing_only_covers_reserved_services_present_in_each_direction():
    host = make_slice(cells=(1, 2), isolation="logical", dl=2, ul=1)
    guest = _tenant(cells=(2,), dl=1, ul=0, sizing=ReservationSizing.symmetric(.25), reserved=True)
    adjusted = host.model_copy(update={"tenants": (guest,)})
    assert reservation_per_cell(adjusted, 1) == reservation_per_cell(host, 1)
    assert reservation_per_cell(adjusted, 2)[1] == reservation_per_cell(host, 2)[1]
    assert reservation_per_cell(adjusted, 2)[0] == pytest.approx(slice_nominal(adjusted)[2][0] * 4)
