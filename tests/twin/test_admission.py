"""Regra de admissão partilhada (twin/admission.py)."""

from factories import SIZING, make_nest, make_slice, make_state

from slicesel.twin import admission, config, scenarios
from slicesel.twin.inventory import ReservationSizing, Tenant

CAP = config.CellConfig().dl_capacity_mbps


def test_generator_uses_the_shared_rule():
    assert scenarios.admissible is admission.admissible


def test_failures_name_the_rule_the_cell_and_the_slice():
    heavy = make_slice(devices=10, dl=0.9 * CAP / 10 / 0.2, ul=0)  # ρ ≈ 0,9 > 0,7
    failures = admission.admission_failures(make_state([heavy]), (1,))
    assert [(f.cell, f.rule, f.slice_id) for f in failures] == [(1, "ρ DL > ρ_max", "s01")]
    assert failures[0].limit == SIZING.rho_max[0] and "s01" in str(failures[0])
    assert not admission.admissible(make_state([heavy]), (1,))


def test_reservation_and_mmtc_devices_are_checked():
    big = make_slice(devices=10, dl=CAP, ul=0, isolation="dedicated")  # reserva 0,2 × CAP × 10/0,7 > CAP
    assert [f.rule for f in admission.admission_failures(make_state([big]), (1,))][0] == "reserva DL"
    mmtc = make_slice(slice_type="mMTC", devices=config.MMTC_DEVICES_PER_CELL + 1, dl=0.5, ul=0.5)
    rules = [f.rule for f in admission.admission_failures(make_state([mmtc]), (1,))]
    assert "dispositivos mMTC" in rules


def test_a_tenant_with_a_tighter_rho_max_tightens_its_cells():
    host = make_slice(devices=10, dl=2 * 0.6 * CAP / 10 / 0.2, ul=0, cells=(1, 2))  # ρ ≈ 0,6 ≤ 0,7
    assert admission.admissible(make_state([host], cells=(1, 2)), (1, 2))
    tight = Tenant(tenant_id="t1", nest=make_nest(cells=(2,), devices=1, dl=0.01, ul=0),
                   sizing=ReservationSizing.symmetric(0.5, 2.0))
    state = make_state([host.model_copy(update={"tenants": (tight,)})], cells=(1, 2))
    failures = admission.admission_failures(state, (1, 2))
    assert [(f.cell, f.limit) for f in failures] == [(2, 0.5)]


def test_first_only_stops_at_the_first_failure():
    heavy = make_slice(devices=10, dl=2 * 0.9 * CAP / 10 / 0.2, ul=0, cells=(1, 2))
    state = make_state([heavy], cells=(1, 2))
    assert len(admission.admission_failures(state, (1, 2))) == 2
    assert len(admission.admission_failures(state, (1, 2), first_only=True)) == 1


def test_admission_and_violation_share_the_numeric_tolerance():
    from slicesel.twin.inventory import NUMERIC_TOL, SliceKPI, exceeds

    assert not exceeds(10.000000000000002, 10.0) and exceeds(10.0 + 1e-6, 10.0)
    kpi = SliceKPI("s", 0.5, 1, 9.000000000000002, 1, 1, 0.5, 1.0, 10.000000000000002, 10.0)
    assert not kpi.violation
    assert SliceKPI("s", 0.5, 1, 9, 1, 1, 0.5, 1.0, 10.0 * (1 + 10 * NUMERIC_TOL), 10.0).violation


def test_background_is_not_evicted_by_reservations():
    from slicesel.twin import config as cfg
    from slicesel.twin.admission import admission_failures
    from slicesel.twin.inventory import cell_usage

    cap = cfg.CellConfig().dl_capacity_mbps
    # dedicated de 300 Mbps DL de reserva com 80 % de fundo: antes passava com free_dl < 0
    big = make_slice("d1", slice_type="URLLC", devices=1, dl=300 / 1.25, ul=0.1, latency=10.0,
                     isolation="dedicated", sizing=ReservationSizing.symmetric(0.8))
    state = make_state([big], background=0.8)
    assert cell_usage(state, 1).free_dl < 0
    rules = {f.rule for f in admission_failures(state, (1,))}
    assert "ocupação DL (fundo + slices)" in rules and "reserva DL" not in rules
    small = make_slice("d1", slice_type="URLLC", devices=1, dl=0.1 * cap / 1.25, ul=0.1, latency=10.0,
                       isolation="dedicated", sizing=ReservationSizing.symmetric(0.8))
    assert not admission_failures(make_state([small], background=0.8), (1,))
