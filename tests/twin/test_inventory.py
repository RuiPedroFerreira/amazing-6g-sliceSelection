import pytest

from slicesel.twin import config
from slicesel.twin.inventory import TwinState, cell_usage, demand_per_cell, nominal_per_cell
from factories import URLLC_FACTOR, make_slice, make_state

CAP_DL = config.CellConfig().dl_capacity_mbps


def test_nominal_demand_is_devices_rate_activity_split_over_cells():
    s = make_slice(slice_type="eMBB", devices=100, dl=100, ul=50, cells=(1, 2, 3, 4))
    dl, ul = nominal_per_cell(s.nest)
    assert (dl, ul) == pytest.approx((100 * 100 * 0.2 / 4, 100 * 50 * (0.4 / 9) / 4))
    assert ul == pytest.approx(dl / 9)  # eMBB com o NEST de referência: 90:10


def test_profile_modulates_demand_but_never_above_nest_maximum():
    s = make_slice(slice_type="eMBB", devices=10, dl=10, ul=10, profile=1.5)
    assert demand_per_cell(s)[0] == pytest.approx(10 * 10 * 0.2 * 1.5)
    s = make_slice(slice_type="eMBB", devices=10, dl=10, ul=10, profile=9.0)
    assert demand_per_cell(s)[0] == pytest.approx(100)  # máximo = 10 × 10
    assert demand_per_cell(s)[1] == pytest.approx(10 * 10 * 0.4 / 9 * 9.0)


def test_urllc_reservation_is_nominal_whatever_the_profile():
    low = make_slice(slice_type="URLLC", devices=10, dl=2, ul=2, profile=0.3, isolation="logical")
    usage = cell_usage(make_state([low]), 1)
    assert usage.reserved_dl == pytest.approx(10 * 2 * URLLC_FACTOR)
    assert usage.demand_dl["s01"] == pytest.approx(10 * 2 * 0.3)


def test_shared_slice_reserves_nothing():
    usage = cell_usage(make_state([make_slice(devices=10)]), 1)
    assert usage.reserved_dl == 0


def test_free_capacity_discounts_background_and_max_of_reservation_and_demand():
    shared = make_slice("a", devices=10, dl=10)  # 20 Mbps
    logical = make_slice("b", slice_type="URLLC", devices=5, dl=2, ul=2, isolation="logical")
    usage = cell_usage(make_state([shared, logical], background=0.5), 1)
    expected = CAP_DL * 0.5 - 20 - 10 * URLLC_FACTOR
    assert usage.free_dl == pytest.approx(expected)


def test_mmtc_devices_per_cell_counted():
    s = make_slice(slice_type="mMTC", devices=2000, dl=0.5, ul=0.5, cells=(1, 2), latency=120)
    state = make_state([s], cells=(1, 2))
    assert cell_usage(state, 1).mmtc_devices == 1000
    assert cell_usage(state, 1).free_mmtc_devices == config.MMTC_DEVICES_PER_CELL - 1000


def test_state_rejects_slice_outside_cells_and_duplicate_ids():
    with pytest.raises(ValueError, match="fora"):
        make_state([make_slice(cells=(7,))])
    with pytest.raises(ValueError, match="repetido"):
        make_state([make_slice("a"), make_slice("a")])


def test_state_round_trips_through_json():
    state = make_state([make_slice(profile=1.2)], background=0.3)
    assert TwinState.model_validate_json(state.model_dump_json()) == state


def test_with_slice_and_without_slice_return_new_states():
    state = make_state([make_slice("a")])
    bigger = state.with_slice(make_slice("b"))
    assert [s.slice_id for s in bigger.slices] == ["a", "b"]
    assert [s.slice_id for s in state.slices] == ["a"]
    assert [s.slice_id for s in bigger.without_slice("a").slices] == ["b"]


def test_ul_background_is_one_ninth_of_dl_in_mbps_not_the_same_fraction():
    usage = cell_usage(make_state(background=0.6), 1)
    assert usage.background_dl == pytest.approx(0.6 * CAP_DL)
    assert usage.background_ul == pytest.approx(usage.background_dl * 10 / 90)
    ul_fraction = usage.background_ul / usage.capacity_ul
    assert 0.25 < ul_fraction < 0.6 * 0.6  # ≈ metade da fração DL


def test_ul_utilization_of_shared_slice_uses_ul_background():
    from slicesel.twin.inventory import utilizations

    cap_ul = config.CellConfig().ul_capacity_mbps
    s = make_slice(devices=10, dl=0, ul=cap_ul * 0.1 / 10 / (0.4 / 9))  # 10 % do UL
    rho = utilizations(make_state([s], background=0.6), 1)["s01"]
    assert rho[0] == 0.0  # sem tráfego DL
    assert rho[1] == pytest.approx((0.6 * CAP_DL / 9 + 0.1 * cap_ul) / cap_ul)


def test_reservation_uses_the_factor_of_the_slice():
    from slicesel.twin.inventory import ReservationSizing

    sizing = ReservationSizing.symmetric(0.8, 1.25)
    embb = make_slice("a", devices=10, dl=10, ul=0, isolation="dedicated", sizing=sizing)  # nominal 20
    usage = cell_usage(make_state([embb]), 1)
    assert usage.reserved_dl == pytest.approx(20 * 1.25)
