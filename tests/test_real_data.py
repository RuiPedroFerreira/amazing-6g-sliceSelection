"""Verificações sobre os dados reais; saltadas se não tiverem sido descarregados."""

from collections import Counter
from datetime import timedelta

import pytest

from slicesel.datasets import caif, milan, milan_post, orion, raw_dir, udg


def _needs(name, pattern):
    return pytest.mark.skipif(
        not any(raw_dir(name).glob(pattern)), reason=f"sem data/raw/{name} (download_data.sh)"
    )


@_needs("orion", "*.csv")
def test_orion_real():
    df = orion.load_orion()
    assert Counter(df.slice_type) == {"eMBB": 34, "URLLC": 33, "mMTC": 33}


@_needs("caif", "*.json")
def test_caif_real_has_only_two_expected_intents():
    df = caif.load_caif()
    assert len(df) == 500 and df.uid.is_unique
    assert Counter(df.deadline) == {timedelta(minutes=30): 400, timedelta(minutes=10): 100}
    assert set(zip(df.target_cell_id, df.target_slice_id, df.value)) == {(1, "1", 5.0)}


@_needs("milan", "milano-grid.geojson")
def test_grid_real():
    df = milan.load_grid()
    assert list(df.cell_id) == list(range(1, 10_001))


@_needs("milan", "sms-call-internet-mi-*.txt")
def test_milan_real_one_cell_has_a_full_week():
    df = milan.load_milan(cells=[5060])
    assert len(df) == 7 * 24 * 6 and not df.duplicated(["cell_id", "time"]).any()


@_needs("udg", "*.zip")
def test_udg_real_first_samples():
    samples = list(udg.iter_udg_samples(limit=3))
    assert len(samples) == 3
    for sample in samples:
        assert set(sample.flows.slice_type) <= {"eMBB", "URLLC", "mMTC"}
        assert (sample.flows.delay_avg_s > 0).all()


@_needs("milan_post", "*.csv")
def test_milan_post_real():
    assert len(milan_post.load_milan_post()) == 116_257


@pytest.mark.skipif(
    not (raw_dir("..").resolve() / "processed" / "milan_area.csv.gz").exists(),
    reason="sem data/processed (scripts/build_processed.py)",
)
def test_real_scenarios_are_reproducible_for_each_level():
    from slicesel.datasets import data_dir
    from slicesel.twin import scenarios
    from slicesel.twin.transport import TransportShape

    area, city = scenarios.load_processed()
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    instants = scenarios.level_instants(city)
    assert len(set(instants.values())) == 3
    for level, instant in instants.items():
        a = scenarios.generate_scenario(area, level, seed=1, instant=instant, transport=shape)
        b = scenarios.generate_scenario(area, level, seed=1, instant=instant, transport=shape)
        assert a.model_dump_json() == b.model_dump_json()
        assert max(a.background.values()) <= 0.8
        assert a.calibration.cell in a.cells
