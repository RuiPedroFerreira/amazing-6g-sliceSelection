import pandas as pd
import pytest

from slicesel.nest.schema import SliceType
from slicesel.twin import scenarios, zones
from slicesel.twin.inventory import TwinState
from slicesel.twin.transport import TransportShape

SHAPE = TransportShape.from_flows(pd.DataFrame(
    [{"slice_type": t, "delay_p50_s": d, "delay_p90_s": 1.5 * d, "pkts_gen": 1, "pkts_drop": 0}
     for t in ("eMBB", "URLLC", "mMTC") for d in (1.0, 1.2)]
))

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
    cal = scenarios.calibration(_milan())
    assert cal.cell == 2 and cal.scale == pytest.approx(0.8 / 8)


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
    a = scenarios.generate_scenario(area_milan, "medium", seed=7, instant=T0, transport=SHAPE)
    b = scenarios.generate_scenario(area_milan, "medium", seed=7, instant=T0, transport=SHAPE)
    assert a.model_dump_json() == b.model_dump_json()
    assert TwinState.model_validate_json(a.model_dump_json()) == a
    assert 6 <= len(a.slices) <= 12
    assert a.cells == zones.scenario_area()
    assert a.load_level == "medium" and a.seed == 7
    assert all(min(s.sizing.rho_max) > 0 for s in a.slices)
    assert a.calibration is not None and a.calibration.cell in a.cells
    other = scenarios.generate_scenario(area_milan, "medium", seed=8, instant=T0, transport=SHAPE)
    assert other.model_dump_json() != a.model_dump_json()


def test_generated_slices_live_in_named_zones_and_fit_reservations(area_milan):
    from slicesel.twin.inventory import cell_usage

    state = scenarios.generate_scenario(area_milan, "high", seed=3, instant=T0, transport=SHAPE)
    zone_cells = {z.name: z.cells for z in zones.load_zones()}
    for s in state.slices:
        assert s.nest.area == zone_cells[s.zone]
    for c in state.cells:
        usage = cell_usage(state, c)
        assert usage.reserved_dl <= usage.capacity_dl and usage.reserved_ul <= usage.capacity_ul
        assert usage.free_mmtc_devices >= 0


def test_every_generated_slice_is_admissible_at_nominal_use(area_milan):
    from slicesel.twin.inventory import slice_nominal, utilizations

    state = scenarios.generate_scenario(area_milan, "high", seed=3, instant=T0, transport=SHAPE)
    nominal = {s.slice_id: slice_nominal(s) for s in state.slices}
    rho_max = {s.slice_id: s.sizing.rho_max for s in state.slices}
    for c in state.cells:
        for k, r in utilizations(state, c, demands=nominal).items():
            assert all(r[i] <= rho_max[k][i] + 1e-9 for i in (0, 1))


def test_admission_rejects_shared_slice_that_overloads_at_nominal_use():
    from factories import make_slice, make_state

    cap = 0.9 * 496 / 10 / 0.2  # 10 dispositivos que, com o fundo, passam ρ_max = 0,7
    state = make_state([make_slice(devices=10, dl=cap, ul=0)], background=0.0)
    assert not scenarios.admissible(state, state.cells)
    light = make_state([make_slice(devices=10, dl=cap / 3, ul=0)], background=0.0)
    assert scenarios.admissible(light, light.cells)


def test_target_reached_on_the_last_attempt_is_returned(area_milan, monkeypatch):
    import numpy as np
    target = int(np.random.default_rng(7).integers(scenarios.N_SLICES[0], scenarios.N_SLICES[1] + 1))
    monkeypatch.setattr(scenarios, "admissible", lambda state, cells: True)
    state = scenarios.generate_scenario(area_milan, "medium", seed=7, instant=T0, transport=SHAPE,
                                        max_attempts=target)
    assert len(state.slices) == target


LATER = pd.Timestamp("2013-12-03T12:00:00Z")  # semana de teste


def test_calibration_and_profile_mean_ignore_rows_outside_the_calibration_weeks():
    later = pd.DataFrame([{"cell_id": c, "time": LATER, "internet": 1000.0, "calls": 100.0, "sms": 2.0}
                          for c in (1, 2)])
    milan = pd.concat([_milan(), later], ignore_index=True)
    cal = scenarios.calibration(milan)
    assert cal.cell == 2 and cal.scale == pytest.approx(0.8 / 8)
    # a média vem das 4 linhas de calibração (soma 5 em cada); o instante de teste lê-se na mesma escala
    assert scenarios.profile(milan, SliceType.URLLC, (1, 2), LATER) == pytest.approx(200 / 5)
    assert scenarios.background(milan, LATER)[2] == pytest.approx(100.0)


def test_level_instants_come_only_from_the_calibration_weeks():
    city = pd.Series([1.0, 2.0, 3.0, 100.0],
                     index=[T0 + pd.Timedelta(minutes=10 * k) for k in range(3)] + [LATER])
    assert LATER not in scenarios.level_instants(city).values()
    with pytest.raises(ValueError, match="calibração"):
        scenarios.level_instants(city[[LATER]])
    with pytest.raises(ValueError, match="calibração"):
        scenarios.calibration(_milan().assign(time=LATER))


def test_missing_cell_instants_become_zero_activity():
    milan = _milan().drop(index=[3])  # célula 2 sem registo no 2.º instante
    times = pd.Index(sorted(_milan().time.unique()))
    full = scenarios.complete_grid(milan, times)
    assert len(full) == 8 and list(full.columns) == list(milan.columns)
    gap = full[(full.cell_id == 2) & (full.time == times[1])].iloc[0]
    assert (gap.internet, gap.calls, gap.sms) == (0.0, 0.0, 0.0)
    pd.testing.assert_frame_equal(scenarios.complete_grid(_milan(), times), _milan().sort_values(["cell_id", "time"]).reset_index(drop=True))
