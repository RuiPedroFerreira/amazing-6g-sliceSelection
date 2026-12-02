import pytest

from slicesel.twin import zones


def test_block_cells_follow_grid_numbering():
    # id - 1 = linha × 100 + coluna; a linha 0 é a mais a sul
    assert zones.block(5060, 3) == (
        4959, 4960, 4961, 5059, 5060, 5061, 5159, 5160, 5161,
    )
    assert len(zones.block(5060, 5)) == 25


def test_block_rejects_edges_and_even_sizes():
    with pytest.raises(ValueError):
        zones.block(1, 3)
    with pytest.raises(ValueError):
        zones.block(5060, 4)


def test_zones_from_briefing():
    by_name = {z.name: z for z in zones.load_zones()}
    assert set(by_name) == {
        "downtown", "business_district", "university_campus", "train_station", "stadium",
        "convention_center", "shopping_mall", "airport", "hospital", "city_park", "industrial_zone",
    }
    assert (by_name["downtown"].center_cell, by_name["downtown"].size) == (5060, 5)
    assert (by_name["industrial_zone"].center_cell, by_name["industrial_zone"].size) == (4378, 5)
    assert by_name["city_park"].center_cell == 5455
    assert by_name["stadium"].size == 3
    assert all(z.source.startswith("pressuposto PoC") for z in by_name.values())


def test_scenario_area_is_union_of_zones():
    area = zones.scenario_area()
    assert area == tuple(sorted(set().union(*(z.cells for z in zones.load_zones()))))
    # as zonas não se sobrepõem: 2 blocos 5×5 + 9 blocos 3×3
    assert len(area) == 2 * 25 + 9 * 9 == 131


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("Create a slice to support video journalists in a downtown area", "downtown"),
        ("a university campus event", "university_campus"),
        ("Set up a slice for a shopping mall", "shopping_mall"),
        ("commuters in a busy train station", "train_station"),
        ("a sports arena during live matches", "stadium"),
        ("robots in an Industrial Zone", "industrial_zone"),
        ("a historical district tour", "downtown"),
    ],
)
def test_resolve_area_maps_text_to_zone(text, zone):
    resolved = zones.resolve_area(text)
    assert resolved.zone == zone
    assert resolved.cells == next(z.cells for z in zones.load_zones() if z.name == zone)
    assert not resolved.assumed


@pytest.mark.parametrize("text", ["sensors in the harbor area", "a smart city", "rural areas", "x"])
def test_unmatched_text_falls_back_to_scenario_area_as_assumed(text):
    resolved = zones.resolve_area(text)
    assert (resolved.zone, resolved.cells, resolved.assumed) == (None, zones.scenario_area(), True)


def test_city_wide_is_the_scenario_area_and_not_assumed():
    resolved = zones.resolve_area("city-wide WiMAX replacement broadband")
    assert (resolved.cells, resolved.assumed) == (zones.scenario_area(), False)
