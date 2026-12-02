import pandas as pd
import pytest

from slicesel.nest.schema import SliceType
from slicesel.twin import scenarios, zones
from slicesel.twin.inventory import TwinState

T0 = pd.Timestamp("2013-11-04T00:00:00Z")


def _milan(cells=(1, 2), steps=4):
    rows = []
    for k in range(steps):
        for c in cells:
            rows.append({"cell_id": c, "time": T0 + pd.Timedelta(minutes=10 * k),
                         "internet": float((k + 1) * c), "calls": float(k + 1), "sms": 2.0})
    return pd.DataFrame(rows)


def test_level_instants_are_city_total_percentiles():
    city = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0],
                     index=[T0 + pd.Timedelta(minutes=10 * k) for k in range(11)])
    assert scenarios.level_instants(city) == {
        "low": T0 + pd.Timedelta(minutes=10),
        "medium": T0 + pd.Timedelta(minutes=50),
        "high": T0 + pd.Timedelta(minutes=90),
    }


def test_background_peaks_at_80_percent_in_the_busiest_cell():
    bg = scenarios.background(_milan(), T0 + pd.Timedelta(minutes=30))
    assert bg == {1: pytest.approx(0.4), 2: pytest.approx(0.8)}


def test_profile_is_over_the_whole_area_and_has_weekly_mean_one():
    milan = _milan()
    times = sorted(milan.time.unique())
    values = [scenarios.profile(milan, SliceType.EMBB, (1, 2), t) for t in times]
    assert sum(values) / len(values) == pytest.approx(1.0)
    assert values == pytest.approx([0.4, 0.8, 1.2, 1.6])
    assert scenarios.profile(milan, SliceType.MMTC, (1, 2), times[0]) == pytest.approx(1.0)
    assert scenarios.profile(milan, SliceType.URLLC, (1,), times[3]) == pytest.approx(1.6)


@pytest.fixture
def area_milan():
    return _milan(cells=zones.scenario_area(), steps=6)


def test_generated_scenario_is_reproducible_and_valid(area_milan):
    a = scenarios.generate_scenario(area_milan, "medium", seed=7, instant=T0)
    b = scenarios.generate_scenario(area_milan, "medium", seed=7, instant=T0)
    assert a.model_dump_json() == b.model_dump_json()
    assert TwinState.model_validate_json(a.model_dump_json()) == a
    assert 6 <= len(a.slices) <= 12
    assert a.cells == zones.scenario_area()
    assert a.load_level == "medium" and a.seed == 7
    other = scenarios.generate_scenario(area_milan, "medium", seed=8, instant=T0)
    assert other.model_dump_json() != a.model_dump_json()


def test_generated_slices_live_in_named_zones_and_fit_reservations(area_milan):
    from slicesel.twin.inventory import cell_usage

    state = scenarios.generate_scenario(area_milan, "high", seed=3, instant=T0)
    zone_cells = {z.name: z.cells for z in zones.load_zones()}
    for s in state.slices:
        assert s.nest.area == zone_cells[s.zone]
    for c in state.cells:
        usage = cell_usage(state, c)
        assert usage.reserved_dl <= usage.capacity_dl and usage.reserved_ul <= usage.capacity_ul
        assert usage.free_mmtc_devices >= 0
