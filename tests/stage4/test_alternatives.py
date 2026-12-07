from datetime import timedelta

import pytest
from conftest import SHAPE
from factories import make_nest, make_slice, make_state

from slicesel import alternatives as A
from slicesel.intent.request import IntentRequest
from slicesel.twin import config, reservation
from slicesel.twin.inventory import reservation_per_cell

CELLS = (1, 2, 3)


def _sized(slice_id, **nest):
    s = make_slice(slice_id, **nest)
    return s.model_copy(update={"sizing": reservation.sizing(s.nest, SHAPE)})


def _state():
    return make_state([
        _sized("u1", slice_type="URLLC", cells=(1, 2), devices=10, dl=2, ul=2, latency=10, isolation="logical"),
        _sized("e1", slice_type="eMBB", cells=(1,), devices=5, dl=10, ul=5, latency=20, isolation="shared"),
        _sized("m1", slice_type="mMTC", cells=(3,), devices=100, dl=0.5, ul=0.5, latency=120, isolation="shared"),
    ], cells=CELLS, background=0.2)


def _ids(alts):
    return [a.alt_id for a in alts.alternatives]


def test_new_service_gets_a1_a2_per_compatible_slice_and_a3():
    request = make_nest(slice_type="eMBB", cells=(1,), devices=2, dl=10, ul=5, latency=20)
    alts = A.for_new_service(request, _state(), SHAPE)
    # u1 e e1 compatíveis; m1 não (latência 120 > 20); e1 é shared e cobre a área: sem A2
    assert alts.k == 2
    assert _ids(alts) == ["A1:u1", "A2:u1", "A1:e1", "A3"]
    skipped = {n.alt_id: n.reason for n in alts.not_generated}
    assert "equivalente a A1:e1" in skipped["A2:e1"] and "latência" in skipped["A1:m1"]


def test_a1_keeps_the_host_reservation_and_a2_resizes_it():
    state = _state()
    request = make_nest(slice_type="eMBB", cells=(1,), devices=2, dl=10, ul=5, latency=20)
    alts = {a.alt_id: a for a in A.for_new_service(request, state, SHAPE).alternatives}
    host = state.slice("u1")
    a1, a2 = alts["A1:u1"].host, alts["A2:u1"].host
    assert a1.sizing == host.sizing and reservation_per_cell(a1, 1) == reservation_per_cell(host, 1)
    assert not a1.tenants[0].reserved and a2.tenants[0].reserved
    assert a2.sizing == host.sizing
    assert reservation_per_cell(a2, 1)[0] > reservation_per_cell(host, 1)[0]
    assert alts["A1:u1"].service_id == "u1/req"


def test_a2_can_extend_the_area_and_a1_cannot():
    request = make_nest(slice_type="eMBB", cells=(2, 3), devices=2, dl=10, ul=5, latency=20)
    alts = A.for_new_service(request, _state(), SHAPE)
    assert "A2:u1" in _ids(alts) and "A1:u1" not in _ids(alts)
    a2 = next(a for a in alts.alternatives if a.alt_id == "A2:u1")
    assert a2.host.footprint == (1, 2, 3) and a2.host.nest.area == (1, 2)
    assert set(a2.changed_cells) == {1, 2, 3}


def test_a3_uses_reservation_sizing_and_deployment_times():
    request = make_nest(slice_type="URLLC", cells=(2, 3), devices=2, dl=2, ul=2, latency=10, isolation="logical")
    alts = {a.alt_id: a for a in A.for_new_service(request, _state(), SHAPE).alternatives}
    a3 = alts["A3"]
    assert a3.host.sizing == reservation.sizing(request, SHAPE) and a3.own_slice
    assert [alts[k].deployment_min for k in ("A2:u1", "A3")] == [5.0, 15.0]


def test_impossible_latency_is_an_error_not_an_exception():
    request = make_nest(slice_type="URLLC", cells=(1,), latency=0.5, isolation="logical")
    alts = A.for_new_service(request, _state(), SHAPE)
    assert alts.alternatives == () and "dimensionar" in alts.error


def _modify(**kw):
    base = dict(kind="modify", target_slice_id="u1", metric="dl_throughput_mbps",
                change_type="increase_percent", value=5)
    return IntentRequest(**{**base, **kw})


@pytest.mark.parametrize("change,value,expected", [
    ("increase_percent", 5, 2.1), ("decrease_percent", 50, 1.0), ("set_absolute", 3, 3.0),
])
def test_modified_nest(change, value, expected):
    nest = make_nest(dl=2.0)
    assert A.modified_nest(nest, _modify().metric, change, value).dl_throughput_mbps == pytest.approx(expected)


def test_modified_devices_are_rounded():
    nest = make_nest(devices=10)
    assert A.modified_nest(nest, "max_devices", "increase_percent", 4).max_devices == 10
    assert A.modified_nest(nest, "max_devices", "increase_percent", 6).max_devices == 11


def test_modification_deduplicates_recreation_of_the_same_slice():
    alts = A.for_modification(_modify(), _state(), SHAPE)
    ids = _ids(alts)
    assert ids[0] == "ajustar:u1" and "criar" not in ids
    assert all(i.startswith("migrar-") for i in ids[1:-1])
    by = {a.alt_id: a for a in alts.alternatives}
    assert by["ajustar:u1"].service_nest.dl_throughput_mbps == pytest.approx(2.1)
    assert by["ajustar:u1"].replaced == ("u1",)
    assert any(n.alt_id == "criar" and "ajustar:u1" in n.reason for n in alts.not_generated)
    assert "u1" not in [c.slice_id for c in alts.candidates]  # o alvo não é destino


def test_target_with_tenants_is_only_adjusted():
    state = _state()
    guest = A.Tenant(tenant_id="g", nest=make_nest(cells=(1,)), sizing=state.slice("u1").sizing)
    state = state.replacing(state.slice("u1").model_copy(update={"tenants": (guest,)}))
    alts = A.for_modification(_modify(), state, SHAPE)
    assert _ids(alts) == ["ajustar:u1"]
    assert {n.alt_id for n in alts.not_generated} >= {"migrar", "criar"}


def test_default_settings_match_the_decisions():
    s = A.SETTINGS
    assert s.deployment_min == {A.Kind.REUSE: 0, A.Kind.ADJUST: 5, A.Kind.CREATE: 15}
    assert s.migration_extra_min == 1 and s.default_deadline == timedelta(minutes=30)
    assert config.MIN_RESERVATION_FACTOR == 1.1


def test_tenant_can_be_adjusted_migrated_and_created_by_stable_id():
    state = _state()
    request = make_nest(slice_type="eMBB", cells=(1,), devices=2, dl=4, ul=0, latency=20)
    old = next(a for a in A.for_new_service(request, state, SHAPE, request_id="guest").alternatives
               if a.alt_id == "A1:u1").after
    result = A.for_modification(_modify(target_slice_id="guest", target_cell_id=1), old, SHAPE)
    assert {a.action for a in result.alternatives} == {"ajustar", "migrar", "criar"}
    for a in result.alternatives:
        assert a.after.service_names == old.service_names
        assert a.after.locate_service("guest") == a.after.locate_service(a.service_id)
        expected = a.service_nest if a.action == "criar" else old.slice(a.host_id).nest
        assert a.host.nest == expected
        assert a.replaced == ("u1/guest",)
        assert a.service_nest.dl_throughput_mbps == pytest.approx(4.2)
    assert A.for_modification(_modify(target_slice_id="guest", target_cell_id=3), old, SHAPE).error


def test_a2_is_not_generated_for_a_disjoint_area():
    # u1 cobre 1–2; um pedido só na célula 3 não toca a cobertura: alargar u1 seria criar (A3)
    request = make_nest(slice_type="URLLC", cells=(3,), devices=2, dl=2, ul=2, latency=10, isolation="logical")
    alts = A.for_new_service(request, _state(), SHAPE)
    assert "A2:u1" not in _ids(alts) and "A3" in _ids(alts)
    assert "disjunta" in {n.alt_id: n.reason for n in alts.not_generated}["A2:u1"]
    # a cobertura conta com os inquilinos: um inquilino de u1 na célula 3 torna-a sobreposta
    state = _state()
    guest = A.Tenant(tenant_id="g", nest=make_nest(slice_type="URLLC", cells=(3,), devices=1, dl=1, ul=1,
                                                   latency=10, isolation="logical"),
                     sizing=state.slice("u1").sizing)
    state = state.replacing(A._slice_with(state.slice("u1"), tenants=(guest,)))
    assert "A2:u1" in _ids(A.for_new_service(request, state, SHAPE))


def test_physical_signature_keeps_distinct_clients_and_ignores_slice_ids():
    state = _state()
    nest = make_nest(slice_type="URLLC", cells=(3,), devices=2, dl=2, ul=2, latency=10, isolation="logical")
    sizing = reservation.sizing(nest, SHAPE)
    a = state.with_slice(A.ActiveSlice(slice_id="x", nest=nest, sizing=sizing))
    b = state.with_slice(A.ActiveSlice(slice_id="y", nest=nest, sizing=sizing))
    assert A.physical_signature(a) != A.physical_signature(b)  # NESTs iguais, clientes diferentes
    # o mesmo serviço "x" como slice próprio ou como inquilino reservado de um logical h sem tráfego
    # na célula 3: mesmas reservas, isolamento e agrupamento por célula → mesmo estado
    h_nest = make_nest(slice_type="URLLC", cells=(2,), devices=2, dl=2, ul=2, latency=10, isolation="logical")
    h = A.ActiveSlice(slice_id="h", nest=h_nest, sizing=reservation.sizing(h_nest, SHAPE))
    own = state.with_slice(h).with_slice(A.ActiveSlice(slice_id="x", nest=nest, sizing=sizing))
    hosted = state.with_slice(A._slice_with(h, tenants=(A.Tenant(tenant_id="x", nest=nest, sizing=sizing,
                                                                 reserved=True),)))
    assert A.physical_signature(own) == A.physical_signature(hosted)
