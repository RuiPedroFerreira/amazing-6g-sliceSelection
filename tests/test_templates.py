import re

import pytest

from slicesel.nest.schema import IsolationLevel, PartialNEST, SliceType, TimeWindow
from slicesel.nest.templates import DeviceDensity, complete_nest, load_template

WINDOW = TimeWindow(start="2026-12-01T08:00:00+00:00")
TEMPLATE_FIELDS = (
    "dl_throughput_mbps",
    "ul_throughput_mbps",
    "latency_ms",
    "availability_pct",
    "max_devices",
    "isolation",
    "priority",
)


def complete(slice_type, area=(4259,), **fields):
    partial = PartialNEST(slice_type=slice_type, **fields)
    return complete_nest(partial, default_area=area, default_time_window=WINDOW)


# Valores da tabela "Valores de referência" do CLAUDE.md
@pytest.mark.parametrize(
    "slice_type, availability, latency, dl, ul, devices, isolation",
    [
        ("eMBB", 99.999, 20, 100, 50, 100, "shared"),
        ("URLLC", 99.999, 10, 2, 2, 100, "logical"),
        ("mMTC", 99.9, 120, 0.5, 0.5, 5500, "shared"),
    ],
)
def test_reference_values(slice_type, availability, latency, dl, ul, devices, isolation):
    nest = complete(slice_type)
    assert nest.availability_pct == availability
    assert nest.latency_ms == latency
    assert (nest.dl_throughput_mbps, nest.ul_throughput_mbps) == (dl, ul)
    assert nest.max_devices == devices
    assert nest.isolation is IsolationLevel(isolation)
    assert nest.priority == 3


@pytest.mark.parametrize("slice_type", list(SliceType))
def test_every_template_value_has_a_known_source(slice_type):
    template = load_template(slice_type)
    assert template.slice_type is slice_type
    for field in TEMPLATE_FIELDS:
        source = getattr(template, field).source
        assert re.match(r"(NG\.116 §\d|TS 23\.501 5QI|ITU-R M\.2410|PoC assumption)", source), (field, source)


@pytest.mark.parametrize(
    "slice_type, field, prefix",
    [
        ("eMBB", "availability_pct", "NG.116 §4.1"),
        ("URLLC", "availability_pct", "NG.116 §4.2"),
        ("URLLC", "latency_ms", "TS 23.501 5QI 82"),
        ("URLLC", "dl_throughput_mbps", "PoC assumption"),
        ("mMTC", "availability_pct", "NG.116 §4.3"),
        ("mMTC", "max_devices", "NG.116 §4.3"),
        ("eMBB", "latency_ms", "PoC assumption"),
        ("eMBB", "dl_throughput_mbps", "ITU-R M.2410"),
        ("eMBB", "ul_throughput_mbps", "ITU-R M.2410"),
    ],
)
def test_template_sources(slice_type, field, prefix):
    assert getattr(load_template(SliceType(slice_type)), field).source.startswith(prefix)


def test_mmtc_devices_scale_with_area():
    assert complete("mMTC", area=(1, 2, 3)).max_devices == 16500


def test_devices_are_rounded_per_cell_before_multiplying():
    # 100 000/km² × 0.055225 km² = 5522.5 → 5523 por célula
    density = DeviceDensity(per_km2=100000, cell_area_km2=0.055225, source="teste")
    assert density.devices(1) == 5523
    assert density.devices(4) == 4 * 5523


def test_mmtc_devices_use_area_given_by_the_intent():
    partial = PartialNEST(slice_type="mMTC", area=(7, 8))
    nest = complete_nest(partial, default_area=(1,), default_time_window=WINDOW)
    assert nest.max_devices == 11000


def test_given_values_are_kept_and_not_marked_as_assumed():
    partial = PartialNEST(slice_type="URLLC", latency_ms=3, isolation="dedicated", area=(1,))
    nest = complete_nest(partial, default_time_window=WINDOW)
    assert nest.latency_ms == 3
    assert nest.isolation is IsolationLevel.DEDICATED
    assert [a.field for a in nest.assumed] == [
        "dl_throughput_mbps",
        "ul_throughput_mbps",
        "availability_pct",
        "max_devices",
        "time_window",
        "priority",
    ]


def test_assumed_records_exactly_the_missing_fields_with_sources():
    partial = PartialNEST(slice_type="URLLC", latency_ms=3, area=(1,), time_window=WINDOW)
    nest = complete_nest(partial)
    assumed = {a.field: a.source for a in nest.assumed}
    assert set(assumed) == set(TEMPLATE_FIELDS) - {"latency_ms"}
    assert assumed["availability_pct"] == load_template(SliceType.URLLC).availability_pct.source


def test_context_defaults_are_recorded_as_assumed():
    assumed = {a.field: a.source for a in complete("eMBB", area=(9,)).assumed}
    assert assumed["area"].startswith("PoC assumption")
    assert assumed["time_window"].startswith("PoC assumption")


def test_zero_throughput_given_by_intent_is_not_overwritten():
    assert complete("mMTC", dl_throughput_mbps=0).dl_throughput_mbps == 0


@pytest.mark.parametrize(
    "defaults, missing",
    [({"default_time_window": WINDOW}, "area"), ({"default_area": (1,)}, "time_window")],
)
def test_fails_without_area_or_time_window(defaults, missing):
    with pytest.raises(ValueError, match=missing):
        complete_nest(PartialNEST(slice_type="eMBB"), **defaults)


def test_default_area_is_validated():
    with pytest.raises(ValueError):
        complete_nest(PartialNEST(slice_type="eMBB"), default_area=(), default_time_window=WINDOW)
