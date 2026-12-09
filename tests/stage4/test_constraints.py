from datetime import timedelta

import pytest
from conftest import SHAPE
from factories import make_nest, make_slice, make_state

from slicesel import alternatives as A
from slicesel import constraints as C
from slicesel.intent.request import Criterion, IntentRequest
from slicesel.twin import config, reservation

CAP = config.CellConfig().dl_capacity_mbps


def _sized(slice_id, **nest):
    s = make_slice(slice_id, **nest)
    return s.model_copy(update={"sizing": reservation.sizing(s.nest, SHAPE)})


def _embb(cells=(1,), devices=10, dl=10.0, **kw):
    return make_nest(slice_type="eMBB", cells=cells, devices=devices, dl=dl, ul=0, latency=20, **kw)


def _dl_for_rho(rho, cells=1, devices=10):
    """Débito por dispositivo eMBB que ocupa ``rho`` da célula (fator de atividade 0,2)."""
    return rho * CAP * cells / devices / 0.2


def test_overload_eliminates_with_reasons_and_triggers_counterproposal(twin):
    state = make_state([], cells=(1,), background=0.5)
    a = C.assess_new(_embb(dl=_dl_for_rho(0.6)), state, twin)  # ρ = 1,1
    assert a.feasible == () and "A3" in a.eliminated
    assert any("pedido" in r and "ρ DL > ρ_max" in r for r in a.eliminated["A3"])
    assert a.counterproposal and any(line.startswith("A3: inviável") for line in a.explanation())


def test_throughput_counterproposal_is_the_largest_value_that_fits(twin):
    state = make_state([], cells=(1,), background=0.5)
    nest = _embb(dl=_dl_for_rho(0.6))
    a = C.assess_new(nest, state, twin)
    tp = next(r for r in a.counterproposal if r.dimension.startswith("débito"))
    assert tp.proposed is not None and tp.feasible == ("A3",)
    rho_max = reservation.sizing(nest, SHAPE).rho_max[0]  # só tráfego DL
    assert tp.proposed[0] == pytest.approx(_dl_for_rho(rho_max - 0.5), rel=2e-3)
    over = C.assess_new(C._with(nest, dl_throughput_mbps=tp.proposed[0] * 1.01), state, twin, counterproposal=False)
    assert over.feasible == ()


def test_devices_and_latency_counterproposals(twin):
    state = make_state([], cells=(1,), background=0.5)
    nest = _embb(dl=_dl_for_rho(0.6))
    by = {r.dimension: r for r in C.assess_new(nest, state, twin).counterproposal}
    assert by["n.º de dispositivos"].proposed < 10
    assert by["latência ms"].proposed is None  # a latência não resolve falta de capacidade
    impossible = make_nest(slice_type="URLLC", cells=(1,), devices=1, dl=1, ul=1, latency=0.5, isolation="logical")
    lat = {r.dimension: r for r in C.assess_new(impossible, make_state([], cells=(1,)), twin).counterproposal}
    assert lat["latência ms"].proposed is not None and lat["latência ms"].proposed > 0.5


def test_area_counterproposal_drops_the_failing_cells(twin):
    state = make_state([], cells=(1, 2), background=0.0)
    state = state.model_copy(update={"background": {1: 0.95, 2: 0.0}})
    nest = _embb(cells=(1, 2), dl=_dl_for_rho(0.2, cells=2))
    area = next(r for r in C.assess_new(nest, state, twin).counterproposal if r.dimension.startswith("área"))
    assert area.proposed == (2,) and "5 dispositivos" in area.note


def test_single_feasible_alternative_is_chosen_without_mcdm(twin):
    a = C.assess_new(_embb(dl=1.0), make_state([], cells=(1,)), twin)
    assert a.feasible == ("A3",) and a.choice == "A3" and "única" in a.choice_reason


def test_criteria_matrix_and_definitions(twin):
    host = _sized("u1", slice_type="URLLC", cells=(1,), devices=10, dl=2, ul=2, latency=10, isolation="logical")
    state = make_state([host], cells=(1,), background=0.2)
    request = _embb(devices=2, dl=1.0)
    a = C.assess_new(request, state, twin)
    m = a.matrix()
    assert list(m.columns) == list(Criterion) and set(m.index) == {"A1:u1", "A2:u1", "A3"}
    after = twin.predict(next(x for x in a.alternatives.alternatives if x.alt_id == "A3").after)["req"]
    assert m.loc["A3", Criterion.QOS_FIT] == pytest.approx((20 - after.latency_p90_ms) / 20)
    assert m.loc["A1:u1", Criterion.RESOURCE_COST] == pytest.approx(0.0)  # cabe na reserva ociosa
    assert m.loc["A2:u1", Criterion.RESOURCE_COST] > 0
    assert m.loc["A3", Criterion.ISOLATION] == 2 + 1  # shared + slice próprio
    assert m.loc["A1:u1", Criterion.ISOLATION] == 4  # logical
    assert list(m[Criterion.DEPLOYMENT_TIME]) == [0, 5, 15]


def test_incremental_power_is_reported_for_each_feasible_alternative(twin):
    state = make_state([_sized("host", isolation="logical")], cells=(1,))
    result = C.assess_new(_embb(devices=2, dl=1), state, twin)
    assert set(result.power_delta_w) == set(result.feasible) == {"A1:host", "A2:host", "A3"}
    for action, watts in result.power_delta_w.items():
        expected = result.criteria[action][Criterion.RESOURCE_COST] * A.SETTINGS.energy_w_per_prb
        if action == "A3":
            expected += A.SETTINGS.slice_instance_w
        assert watts == pytest.approx(expected)


def test_sla_risk_counts_only_slices_sharing_cells(twin):
    near = _sized("e1", cells=(1,), devices=10, dl=_dl_for_rho(0.3), ul=0, latency=20)
    far = _sized("e2", cells=(2,), devices=10, dl=_dl_for_rho(0.3), ul=0, latency=20)
    state = make_state([near, far], cells=(1, 2), background=0.3)
    request = make_nest(slice_type="mMTC", cells=(1,), devices=10, dl=0.5, ul=0.5, latency=120)
    alt = next(x for x in A.for_new_service(request, state, SHAPE).alternatives if x.alt_id == "A3")
    before = twin.predict(state)
    after = twin.predict(alt.after)
    crit = C.criteria(alt, twin, before)
    assert crit[Criterion.SLA_RISK] == pytest.approx(after["e1"].p_violation - before["e1"].p_violation)
    assert after["e2"].p_violation == before["e2"].p_violation


def _modify(**kw):
    base = dict(kind="modify", target_slice_id="e1", metric="dl_throughput_mbps",
                change_type="increase_percent", value=5)
    return IntentRequest(**{**base, **kw})


def _mod_state():
    return make_state([_sized("e1", cells=(1,), devices=10, dl=_dl_for_rho(0.3), ul=0, latency=20)],
                      cells=(1,), background=0.2)


def test_modification_default_deadline_is_assumed(twin):
    a = C.assess_modification(_modify(), _mod_state(), twin)
    assert a.deadline == timedelta(minutes=30)
    assert [x.field for x in a.assumed] == ["deadline"]
    assert set(a.feasible) == {"ajustar:e1"}


def test_deadline_eliminates_slow_alternatives(twin):
    a = C.assess_modification(_modify(deadline=timedelta(minutes=4)), _mod_state(), twin)
    assert not a.feasible
    assert any("prazo" in r for r in a.eliminated["ajustar:e1"])


def test_modification_counterproposal_gives_largest_change_and_minimum_deadline(twin):
    # prazo de 1 min: nada cabe; relaxar só o valor não chega, o prazo mínimo é o de ajustar
    a = C.assess_modification(_modify(deadline=timedelta(minutes=1)), _mod_state(), twin)
    assert a.feasible == ()
    by = {r.dimension.split(" (")[0]: r for r in a.counterproposal}
    assert by["valor da alteração"].proposed is None
    assert by["prazo"].proposed == 5.0 and by["prazo"].feasible == ("ajustar:e1",)
    # +200 % passa ρ_max em todas: o maior valor que cabe fica entre 0 e 200
    b = C.assess_modification(_modify(value=200), _mod_state(), twin)
    v = next(r for r in b.counterproposal if r.dimension.startswith("valor"))
    assert 0 < v.proposed < 200
    ok = C.assess_modification(_modify(value=v.proposed), _mod_state(), twin, counterproposal=False)
    assert ok.feasible


def test_request_ids_are_unique_across_slices_and_tenants(twin):
    state = make_state([], cells=(1,))
    first = C.assess_new(_embb(), state, twin)
    after = next(a for a in first.alternatives.alternatives if a.alt_id == "A3").after
    second = C.assess_new(_embb(), after, twin)  # antes: ValidationError "slice_id repetido"
    assert second.alternatives.alternatives[-1].service_id == "req-2"
    reuse = next(a for a in second.alternatives.alternatives if a.alt_id == "A1:req").after
    assert reuse.service_names == {"req", "req-2"} and reuse.fresh_id() == "req-3"
    with pytest.raises(ValueError, match="já em uso"):
        A.for_new_service(_embb(), reuse, SHAPE, request_id="req-2")


def test_tenant_id_cannot_repeat_a_slice_id():
    from pydantic import ValidationError
    from slicesel.twin.inventory import Tenant

    host = make_slice("s01", cells=(1,))
    other = make_slice("s02", cells=(1,))
    guest = Tenant(tenant_id="s02", nest=make_nest(), sizing=host.sizing)
    with pytest.raises(ValidationError, match="repetido"):
        make_state([host.model_copy(update={"tenants": (guest,)}), other])


def test_area_counterproposal_is_searched_per_alternative(monkeypatch):
    from types import SimpleNamespace as NS

    fails = {"X": {1}, "Y": {2}}  # cada alternativa falha numa célula diferente

    def failing(a, cell_config=None):
        return fails[a.alt_id] & set(a.area)

    monkeypatch.setattr(C, "failing_cells", failing)
    monkeypatch.setattr(C, "_feasible_ids", lambda alts, dl, cell_config: tuple(a.alt_id for a in alts.alternatives if not failing(a)))

    def build(n):
        return NS(alternatives=tuple(NS(alt_id=i, area=n.area) for i in ("X", "Y")))

    nest = _embb(cells=(1, 2, 3), devices=9)
    r = C._relax_area(nest, build, build(nest))
    # juntar as células que falham em alguma alternativa retirava 1 e 2; basta retirar a 1 (X)
    assert r.proposed == (2, 3) and r.feasible == ("X",) and "6 dispositivos" in r.note


def test_absolute_device_counterproposal_is_an_integer(twin):
    state = make_state([_sized("m1", slice_type="mMTC", cells=(1,), devices=100, dl=0.5, ul=0.5, latency=120)],
                       cells=(1,))
    request = IntentRequest(kind="modify", target_slice_id="m1", metric="max_devices",
                            change_type="set_absolute", value=10_000, deadline=timedelta(minutes=30))
    a = C.assess(request, state, twin)
    assert a.feasible == ()
    value = next(r for r in a.counterproposal if r.dimension.startswith("valor")).proposed
    assert isinstance(value, int) and value <= config.MMTC_DEVICES_PER_CELL


def test_saturated_in_the_instant_stays_feasible_with_the_qos_floor(twin):
    # shared com perfil 4: viável com procura nominal, saturado com a carga do instante
    state = make_state([], cells=(1,), background=0.3)
    nest = _embb(dl=_dl_for_rho(0.3))
    a = C.assess_new(nest, state, twin, profile=4.0)
    assert a.feasible == ("A3",) and a.saturated == ("A3",)
    assert a.criteria["A3"][Criterion.QOS_FIT] == C.QOS_FIT_FLOOR
    assert any("saturada no instante" in line for line in a.explanation())


@pytest.mark.parametrize("direction,limit", [("dl", CAP), ("ul", config.CellConfig().ul_capacity_mbps)])
def test_impossible_peak_for_one_device_is_rejected_and_renegotiated(twin, direction, limit):
    cells = tuple(range(1, 10))
    rates = {"dl": 0.0, "ul": 0.0, direction: 4 * limit}
    request = make_nest(cells=cells, devices=1, **rates)
    a = C.assess_new(request, make_state([], cells=cells), twin)
    assert not a.feasible and any("por dispositivo" in r for r in a.eliminated["A3"])
    tp = next(r for r in a.counterproposal if r.dimension.startswith("débito"))
    assert tp.feasible and max(tp.proposed) == pytest.approx(limit)


@pytest.mark.parametrize("dl,ul,expected", [
    (800, 50, (CAP, 50)), (40, 200, (40, config.CellConfig().ul_capacity_mbps)),
    (800, 200, (CAP, config.CellConfig().ul_capacity_mbps)),
])
def test_counterproposal_caps_only_the_blocking_peaks(twin, dl, ul, expected):
    cells = tuple(range(1, 10))
    request = make_nest(cells=cells, devices=1, dl=dl, ul=ul)
    state = make_state([], cells=cells)
    a = C.assess_new(request, state, twin)
    proposal = next(r for r in a.counterproposal if r.dimension.startswith("débito"))
    assert proposal.proposed == pytest.approx(expected)
    revised = C._with(request, dl_throughput_mbps=proposal.proposed[0], ul_throughput_mbps=proposal.proposed[1])
    assert C.assess_new(revised, state, twin, counterproposal=False).feasible == proposal.feasible == ("A3",)


@pytest.mark.parametrize("dl,ul,blocking", [(60, 2, "dl"), (2, 60, "ul"), (60, 60, "both")])
def test_counterproposal_uses_admission_below_peak_caps(twin, dl, ul, blocking):
    request = make_nest(slice_type="URLLC", cells=(1,), devices=12, dl=dl, ul=ul, latency=20)
    state = make_state([], cells=(1,))
    a = C.assess_new(request, state, twin)
    proposal = next(r for r in a.counterproposal if r.dimension.startswith("débito"))
    new_dl, new_ul = proposal.proposed
    assert (new_dl == dl) == (blocking == "ul")
    assert (new_ul == ul) == (blocking == "dl")
    assert 0 < new_dl <= dl and 0 < new_ul <= ul
    revised = C._with(request, dl_throughput_mbps=new_dl, ul_throughput_mbps=new_ul)
    assert C.assess_new(revised, state, twin, counterproposal=False).feasible == proposal.feasible == ("A3",)
    if blocking == "both":
        # Each direction is at its own admission boundary, within the bisection tolerance.
        for change in ({"dl_throughput_mbps": new_dl + 0.1}, {"ul_throughput_mbps": new_ul + 0.1}):
            assert not C.assess_new(C._with(revised, **change), state, twin, counterproposal=False).feasible


def test_risk_on_tenant_adjustment_includes_host_and_siblings_and_excludes_target(twin):
    from dataclasses import replace
    from unittest.mock import Mock

    state = _mod_state()
    for name in ("guest", "sibling"):
        reuse = next(a for a in A.for_new_service(_embb(devices=1, dl=1), state, SHAPE, request_id=name).alternatives
                     if a.alt_id == "A1:e1")
        state = reuse.after
    adjustment = A.for_modification(_modify(target_slice_id="guest"), state, SHAPE).alternatives[0]
    before = {k: replace(v, p_violation=0.0) for k, v in twin.predict(state).items()}
    after = twin.predict(adjustment.after)
    for host_risk, sibling_risk in ((.3, .1), (.1, .3)):
        risks = {"e1": host_risk, "e1/guest": .9, "e1/sibling": sibling_risk}
        prediction = {k: replace(v, p_violation=risks[k]) for k, v in after.items()}
        score = C.criteria(adjustment, Mock(cell=twin.cell, predict=lambda _: prediction), before)
        assert score[Criterion.SLA_RISK] == pytest.approx(.3)


def test_modification_with_extreme_per_device_rate_returns_an_admissible_rate(twin):
    cells = tuple(range(1, 10))
    state = make_state([_sized("e1", cells=cells, devices=1, dl=1, ul=0)], cells=cells)
    request = _modify(change_type="set_absolute", value=1e7)
    a = C.assess(request, state, twin)
    proposal = next(r for r in a.counterproposal if r.dimension.startswith("valor"))
    assert not a.feasible and proposal.proposed == pytest.approx(CAP)
    assert C.assess(_modify(change_type="set_absolute", value=proposal.proposed), state, twin).feasible


def test_host_modification_preserves_tenant_contracts(twin):
    state = make_state([_sized("e1")])
    a = C.assess_new(_embb(devices=1), state, twin, request_id="guest")
    state = next(alt.after for alt in a.alternatives.alternatives if alt.alt_id == "A1:e1")
    for metric, value in (("availability_pct", 90), ("latency_ms", 40)):
        result = C.assess_modification(_modify(metric=metric, value=value, change_type="set_absolute"), state, twin)
        assert not result.feasible
        assert any("inquilino guest" in reason for reason in result.eliminated["ajustar:e1"])
    guest = C.assess_modification(_modify(target_slice_id="e1/guest"), state, twin)
    assert "ajustar:guest" in guest.feasible


def test_peak_tracks_the_dedicated_partition_and_the_predictors_cell(twin):
    from dataclasses import replace
    from slicesel.twin.inventory import reservation_per_cell

    state = make_state([_sized("e1", devices=1, dl=20, ul=0, isolation="dedicated")])
    nest = _embb(devices=1, dl=100, isolation="dedicated")
    a = C.assess_new(nest, state, twin)
    assert "A1:e1" in a.eliminated and set(a.feasible) == {"A2:e1", "A3"}
    for alt in a.alternatives.alternatives:
        if alt.alt_id in a.feasible:
            assert reservation_per_cell(alt.host, 1)[0] >= 100
    small = replace(twin, cell=config.CellConfig(bandwidth_mhz=10, prb=24))
    a = C.assess_new(nest, make_state(), small)
    assert not a.feasible
    proposal = a.counterproposal[0]
    assert proposal.proposed[0] == pytest.approx(small.cell.dl_capacity_mbps)
    admitted = C.assess_new(C._with(nest, dl_throughput_mbps=proposal.proposed[0]), make_state(), small)
    assert admitted.feasible == proposal.feasible


def test_remaining_window_in_migration_and_preview(twin):
    from slicesel.actuation.preview import camara_booking

    original = _sized("e1")
    now = original.nest.time_window.start + timedelta(days=2)
    end = now + timedelta(hours=4)
    window = original.nest.time_window.model_copy(update={"end": end})
    original = original.model_copy(update={"nest": C._with(original.nest, time_window=window)})
    newer = _sized("s2")
    newer = newer.model_copy(update={"nest": C._with(newer.nest, time_window=window.model_copy(update={"start": now}))})
    state = make_state([original, newer]).model_copy(update={"time": now})
    result = C.assess_modification(_modify(), state, twin)
    assert "migrar-A1:s2" in result.feasible
    for alt in result.alternatives.alternatives:
        assert alt.service_nest.time_window.start == now and alt.service_nest.time_window.end == end
        assert camara_booking(alt.service_nest, {})["body"]["serviceTime"] == {
            "startDate": now.isoformat(), "endDate": end.isoformat(),
        }
    adjust = next(a for a in result.alternatives.alternatives if a.action == "ajustar")
    assert adjust.host.nest.time_window == window


def test_invalid_scope_expiry_and_deployment_at_end(twin):
    state = make_state()
    expired = _embb().time_window.model_copy(update={"start": state.time - timedelta(hours=1), "end": state.time})
    for a in (C.assess_new(C._with(_embb(), time_window=expired), state, twin),
              C.assess_new(_embb(cells=(2,)), state, twin),
              C.assess_modification(_modify(), state, twin)):
        assert a.alternatives.invalid_request and a.alternatives.error
        assert not a.feasible and not a.counterproposal
    short = expired.model_copy(update={"end": state.time + timedelta(minutes=15)})
    result = C.assess_new(C._with(_embb(), time_window=short), state, twin, counterproposal=False)
    assert not result.feasible and "janela" in result.eliminated["A3"][0]


def test_distinct_actions_keep_their_own_deadlines(twin):
    from dataclasses import replace

    settings = replace(A.SETTINGS, merge_equivalent=False)
    state = _mod_state()
    for minutes in (10, 16):
        a = C.assess_modification(_modify(deadline=timedelta(minutes=minutes)), state, twin, settings)
        assert "ajustar:e1" in a.feasible and ("criar" in a.feasible) == (minutes == 16)


def test_future_booking_survives_and_conflicts_only_in_its_window(twin):
    from slicesel.twin.inventory import cell_usage

    base = make_state()
    now = base.time
    start, end = now + timedelta(hours=1), now + timedelta(hours=2)
    request = _embb(devices=1, dl=300, isolation="dedicated")

    def book(state, first, last, name):
        nest = C._with(request, time_window={"start": first, "end": last})
        return C.assess_new(nest, state, twin, request_id=name, counterproposal=False)

    future = book(base, start, end, "booked").alternatives.alternatives[0].after
    ledger = future.at(now + timedelta(minutes=10), keep_scheduled=True)
    assert "booked" in ledger.service_names and twin.predict(ledger) == {}
    assert cell_usage(ledger, 1).reserved_dl == 0
    assert cell_usage(ledger.at(start), 1).reserved_dl == 300
    assert book(ledger, ledger.time, start, "early").feasible == ("A3",)
    conflict = book(ledger, ledger.time, end, "overlap")
    assert not conflict.feasible and any(start.isoformat() in m for m in conflict.eliminated["A3"])
    assert book(ledger, end, end + timedelta(hours=1), "late").feasible == ("A3",)
    assert not ledger.at(end, keep_scheduled=True).slices


def test_future_tenant_activates_without_losing_its_booking(twin):
    base = make_state([_sized("host")])
    start = base.time + timedelta(hours=1)
    end = start + timedelta(hours=1)
    request = C._with(_embb(devices=1, dl=1), time_window={"start": start, "end": end})
    a = C.assess_new(request, base, twin, request_id="guest", counterproposal=False)
    reuse = next(alt for alt in a.alternatives.alternatives if alt.alt_id == "A1:host")
    ledger = reuse.after.at(base.time, keep_scheduled=True)
    assert set(twin.predict(ledger)) == {"host"}
    assert set(twin.predict(ledger.at(start))) == {"host", "host/guest"}
    assert ledger.at(end, keep_scheduled=True).service_names == {"host"}


def test_admission_checks_only_local_changes_and_increments(twin):
    host = make_slice("e1", cells=(1, 2), ul=0)
    state = make_state([host], cells=(1, 2)).model_copy(update={"background": {1: 0.1, 2: 0.99}})
    result = C.assess_new(_embb(devices=1, dl=1), state, twin, counterproposal=False)
    reuse = next(a for a in result.alternatives.alternatives if a.alt_id == "A1:e1")
    assert reuse.changed_cells == (1,) and reuse.alt_id in result.feasible
    worse = C.assess_new(_embb(cells=(2,), devices=1, dl=1), state, twin, counterproposal=False)
    assert "A1:e1" in worse.eliminated
    reduced = C.assess_modification(_modify(change_type="decrease_percent", value=10), state, twin)
    assert "ajustar:e1" not in reduced.feasible
    assert any("mitigação parcial" in reason for reason in reduced.eliminated["ajustar:e1"])


@pytest.mark.parametrize("lead,strict,accepted", [(-5, False, True), (-5, True, False), (0, True, False),
                                                  (14, True, False), (15, True, True), (30, True, True)])
def test_requested_and_predicted_activation(twin, lead, strict, accepted):
    from slicesel.actuation.preview import mock_actuation

    state = make_state()
    start = state.time + timedelta(minutes=lead)
    end = state.time + timedelta(hours=2)
    request = C._with(_embb(), time_window={"start": start, "end": end, "start_required": strict})
    result = C.assess_new(request, state, twin, counterproposal=False)
    assert bool(result.feasible) == accepted
    if strict and lead < 0:
        assert result.alternatives.invalid_request and "início obrigatório expirado" in result.alternatives.error
        return
    alt, = result.alternatives.alternatives
    if not accepted:
        assert "início obrigatório" in result.eliminated["A3"][0]
    expected = max(start, state.time + timedelta(minutes=15)).isoformat()
    preview = mock_actuation(alt, None)
    assert preview["activation"] == {"requested": start.isoformat(), "expected": expected, "confirmed": None}
    assert preview["camara"]["body"]["serviceTime"] == {"startDate": expected, "endDate": end.isoformat()}


def test_mandatory_immediate_start_allows_reuse_and_ongoing_modifications(twin):
    state = make_state([_sized("e1")])
    request = C._with(_embb(devices=1, dl=1), time_window={"start": state.time, "start_required": True})
    result = C.assess_new(request, state, twin, counterproposal=False)
    assert result.feasible == ("A1:e1",)
    host = _sized("e1")
    original = state.time - timedelta(hours=3)
    host = host.model_copy(update={"nest": C._with(host.nest, time_window={"start": original, "start_required": True})})
    result = C.assess_modification(_modify(), state.replacing(host), twin)
    assert "ajustar:e1" in result.feasible
    alt = next(a for a in result.alternatives.alternatives if a.alt_id == "ajustar:e1")
    assert alt.requested_start == original and alt.expected_start == state.time + timedelta(minutes=5)


@pytest.mark.parametrize("lead", [-5, 0, 5])
def test_required_start_counteroffer_is_readmitted_without_changing_end(twin, lead):
    state = make_state()
    end = state.time + timedelta(hours=1)
    nest = C._with(_embb(), time_window={"start": state.time + timedelta(minutes=lead), "end": end,
                                         "start_required": True})
    result = C.assess_new(nest, state, twin)
    assert not result.feasible and result.alternatives.invalid_request == (lead < 0)
    proposal, = (r for r in result.counterproposal if r.dimension == "início obrigatório")
    assert proposal.proposed == state.time + timedelta(minutes=15) and proposal.feasible == ("A3",)
    accepted = C.assess_new(C._with(nest, time_window=nest.time_window.model_copy(update={"start": proposal.proposed})),
                            state, twin)
    assert accepted.feasible == proposal.feasible
    assert accepted.alternatives.request_nest.time_window.end == end
    assert not state.slices


def test_start_counteroffer_waits_for_capacity_and_observes_contract_end(twin):
    state = make_state()
    release = state.time + timedelta(minutes=33)
    host = _sized("busy", isolation="dedicated", dl=300, devices=1, ul=0, latency=40)
    window = {"start": state.time, "end": release}
    host = host.model_copy(update={"nest": C._with(host.nest, time_window=window)})
    state = state.with_slice(host)
    for end, expected in ((release, None), (release + timedelta(minutes=5), release)):
        req = C._with(_embb(isolation="dedicated", dl=300, devices=1),
                      time_window={"start": state.time + timedelta(minutes=1), "end": end, "start_required": True})
        result = C.assess_new(req, state, twin)
        proposal, = (r for r in result.counterproposal if r.dimension == "início obrigatório")
        assert proposal.proposed == expected
        assert proposal.feasible == (("A3",) if expected else ())


def test_reducing_load_is_admissible_when_it_restores_the_requested_limit(twin):
    host = _sized("e1", cells=(1,), ul=0)
    state = make_state([host], background=host.sizing.rho_max[0] - 0.02)
    assert any("ρ DL" in f.rule for f in C.admission_failures(state, state.cells))
    result = C.assess_modification(_modify(change_type="decrease_percent", value=90), state, twin)
    assert "ajustar:e1" in result.feasible
