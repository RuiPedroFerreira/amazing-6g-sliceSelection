"""Verificações sobre os dados reais; saltadas se não tiverem sido descarregados."""

from collections import Counter
from datetime import datetime, timedelta, timezone
import re

import pandas as pd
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


@_needs("caif", "*.json")
def test_compact_caif_scopes_survive_rules_and_model_grounding():
    from slicesel.intent.rules_parser import translate
    from slicesel.intent.translation import Modify, finish

    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    records = [row for row in caif.load_caif().itertuples()
               if re.search(r"\bcell-?1\b", " ".join(row.conversation), re.I)]
    assert len(records) == 10
    for row in records:
        expected = dict(target_slice_id=row.target_slice_id, target_cell_id=row.target_cell_id, metric=row.metric,
                        change_type=row.change_type, value=row.value)
        draft = Modify(kind="modify", deadline="PT30M", **expected)
        for request in translate(row.conversation, now=now), finish(draft, "\n".join(row.conversation), now):
            assert all(getattr(request, k) == v for k, v in expected.items()), row.uid
            assert request.deadline == row.deadline, row.uid


@_needs("milan", "milano-grid.geojson")
def test_grid_real():
    df = milan.load_grid()
    assert list(df.cell_id) == list(range(1, 10_001))


@_needs("milan", "sms-call-internet-mi-*.txt")
def test_milan_real_one_cell_covers_all_62_days():
    df = milan.load_milan(cells=[5060], workers=8)
    assert len(df) == 62 * 24 * 6 and not df.duplicated(["cell_id", "time"]).any()
    assert df.time.min() == pd.Timestamp("2013-10-31T23:00:00Z")  # 1 nov, 00h00 em Milão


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


def _processed_ready():
    from slicesel.datasets import data_dir

    d = data_dir() / "processed"
    return all((d / f).exists() for f in ("milan_area.csv.gz", "city_internet.csv", "udg_transport.csv.gz"))


@pytest.mark.skipif(not _processed_ready(), reason="sem data/processed (scripts/build_processed.py)")
def test_downtown_urllc_medium_seed2_has_only_a3():
    """Aceitação do ponto 8: os A2 a zonas disjuntas e as cópias do A3 desaparecem."""
    from slicesel import constraints
    from slicesel.datasets import data_dir
    from slicesel.nest.schema import PartialNEST, SliceType
    from slicesel.nest.templates import complete_nest
    from slicesel.twin import scenarios, zones
    from slicesel.twin.analytic import AnalyticTwin
    from slicesel.twin.transport import TransportShape

    area, city = scenarios.load_processed()
    instant = scenarios.level_instants(city)["medium"]
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    state = scenarios.generate_scenario(area, "medium", seed=2, instant=instant, transport=shape)
    zone = next(z for z in zones.load_zones() if z.name == "downtown")
    nest = complete_nest(PartialNEST(slice_type=SliceType.URLLC, area=zone.cells,
                                     time_window={"start": instant.to_pydatetime()}))
    a = constraints.assess_new(nest, state, AnalyticTwin(transport=shape),
                               profile=scenarios.profile(area, SliceType.URLLC, zone.cells, instant))
    assert a.feasible == ("A3",)


@pytest.mark.skipif(not _processed_ready(), reason="sem data/processed (scripts/build_processed.py)")
def test_downtown_embb_medium_seed1_a1_is_first_in_every_method():
    """Etapa 5: A1:s04 domina A2:s04 e A3; todos os métodos o põem em primeiro."""
    from slicesel import constraints
    from slicesel.datasets import data_dir
    from slicesel.mcdm.rank import METHODS, rank
    from slicesel.nest.schema import PartialNEST, SliceType
    from slicesel.nest.templates import complete_nest
    from slicesel.twin import scenarios, zones
    from slicesel.twin.analytic import AnalyticTwin
    from slicesel.twin.transport import TransportShape

    area, city = scenarios.load_processed()
    instant = scenarios.level_instants(city)["medium"]
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    twin = AnalyticTwin(transport=shape)
    state = scenarios.generate_scenario(area, "medium", seed=1, instant=instant, transport=shape)
    zone = next(z for z in zones.load_zones() if z.name == "downtown")
    nest = complete_nest(PartialNEST(slice_type=SliceType.EMBB, area=zone.cells, time_window={"start": instant}))
    a = constraints.assess_new(nest, state, twin, profile=scenarios.profile(area, SliceType.EMBB, zone.cells, instant))
    r = rank(a, twin)
    assert r.nondominated == ("A1:s04",)
    for m in METHODS:
        assert "A1:s04" in r.reference[m].firsts
    assert r.reference["vikor"].scores[r.ids.index("A1:s04")] == r.reference["vikor"].scores.min()
    assert "A1:s04" in r.reference["vikor"].compromise
