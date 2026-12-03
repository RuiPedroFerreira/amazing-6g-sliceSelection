import pytest

from slicesel.nest.schema import SliceType
from slicesel.twin import config


def test_cell_capacity_matches_briefing():
    cell = config.CellConfig()
    assert cell.prb == 273
    assert cell.dl_capacity_mbps == pytest.approx(100 * 7.8 * 0.74 * 0.86)  # ≈ 496
    assert cell.ul_capacity_mbps == pytest.approx(100 * 5.4 * 0.23 * 0.86)  # ≈ 107
    assert cell.dl_mbps_per_prb == pytest.approx(cell.dl_capacity_mbps / 273)


def test_spectral_efficiency_scales_capacity():
    assert config.CellConfig(se_factor=0.8).dl_capacity_mbps == pytest.approx(
        0.8 * config.CellConfig().dl_capacity_mbps
    )


def test_activity_factors():
    assert config.ACTIVITY_FACTOR == {
        SliceType.EMBB: (0.2, pytest.approx(0.044, abs=5e-4)),
        SliceType.URLLC: (1.0, 1.0),
        SliceType.MMTC: (0.001, 0.001),
    }


def test_transport_budget_and_radio_remainder():
    assert {t: b.value for t, b in config.TRANSPORT_BUDGET_MS.items()} == {
        SliceType.URLLC: 1.0, SliceType.EMBB: 5.0, SliceType.MMTC: 20.0,
    }
    assert "NOTE 4" in config.TRANSPORT_BUDGET_MS[SliceType.URLLC].source
    assert "NOTE 13" in config.TRANSPORT_BUDGET_MS[SliceType.MMTC].source
    assert config.radio_budget_ms(SliceType.URLLC, 10.0) == 9.0


def test_mmtc_connected_devices_per_cell():
    assert config.MMTC_DEVICES_PER_CELL == 5500
