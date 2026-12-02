from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from slicesel.nest.schema import NEST, IsolationLevel, PartialNEST, SliceType, TimeWindow


def test_valid_nest(nest_fields):
    nest = NEST(**nest_fields)
    assert nest.slice_type is SliceType.URLLC
    assert nest.isolation is IsolationLevel.LOGICAL
    assert nest.area == (4259, 4260)
    assert nest.assumed == ()


def test_json_round_trip(nest_fields):
    nest = NEST(**nest_fields)
    assert NEST.model_validate_json(nest.model_dump_json()) == nest


@pytest.mark.parametrize(
    "field",
    ["slice_type", "dl_throughput_mbps", "latency_ms", "availability_pct", "area", "time_window", "priority"],
)
def test_complete_nest_requires_field(nest_fields, field):
    del nest_fields[field]
    with pytest.raises(ValidationError):
        NEST(**nest_fields)


@pytest.mark.parametrize(
    "field, value",
    [
        ("slice_type", "uRRLC"),
        ("dl_throughput_mbps", -1),
        ("ul_throughput_mbps", float("inf")),
        ("latency_ms", 0),
        ("availability_pct", 0),
        ("availability_pct", 100.001),
        ("max_devices", 0),
        ("max_devices", 1.5),
        ("area", []),
        ("area", [4259, 4259]),
        ("area", [0]),
        ("area", ["Cell_1"]),
        ("isolation", "physical"),
        ("priority", 0),
        ("priority", 6),
    ],
)
def test_rejects_invalid_value(nest_fields, field, value):
    nest_fields[field] = value
    with pytest.raises(ValidationError):
        NEST(**nest_fields)


def test_rejects_unknown_field(nest_fields):
    # "fiabilidade" não é o mesmo que disponibilidade (NG.116 §3.4.1)
    nest_fields["reliability_pct"] = 99.999
    with pytest.raises(ValidationError):
        NEST(**nest_fields)


def test_camara_limits_are_not_inherited(nest_fields):
    nest = NEST(**{**nest_fields, "max_devices": 5000, "dl_throughput_mbps": 20000})
    assert nest.max_devices == 5000
    assert nest.dl_throughput_mbps == 20000


def test_nest_is_immutable(nest_fields):
    nest = NEST(**nest_fields)
    with pytest.raises(ValidationError):
        nest.latency_ms = 1


def test_isolation_is_ordered():
    shared, logical, dedicated = IsolationLevel.SHARED, IsolationLevel.LOGICAL, IsolationLevel.DEDICATED
    assert shared < logical < dedicated
    assert dedicated > logical >= logical > shared
    assert shared <= logical
    assert sorted([dedicated, shared, logical]) == [shared, logical, dedicated]
    assert max(shared, dedicated) is dedicated


def test_isolation_does_not_compare_alphabetically_with_strings():
    with pytest.raises(TypeError):
        IsolationLevel.SHARED < "logical"


def test_time_window_keeps_timezone():
    window = TimeWindow(start="2026-12-01T08:00:00+01:00", end="2026-12-01T10:00:00+01:00")
    assert window.start.utcoffset() == timedelta(hours=1)
    assert window.end - window.start == timedelta(hours=2)


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"start": "2026-12-01T08:00:00"},
        {"start": 1796112000},
        {"start": "1796112000"},
        {"start": datetime(2026, 12, 1, 8)},
        {"start": "2026-12-01T08:00:00+00:00", "end": "2026-12-01T08:00:00+00:00"},
        {"start": "2026-12-01T08:00:00+00:00", "end": "2026-12-01T07:00:00+00:00"},
    ],
)
def test_rejects_invalid_time_window(fields):
    with pytest.raises(ValidationError):
        TimeWindow(**fields)


def test_time_window_accepts_aware_datetime():
    start = datetime(2026, 12, 1, 8, tzinfo=timezone.utc)
    assert TimeWindow(start=start).end is None


def test_partial_nest_only_needs_slice_type():
    partial = PartialNEST(slice_type="eMBB")
    assert partial.latency_ms is None
    assert partial.area is None


def test_partial_nest_validates_given_values():
    with pytest.raises(ValidationError):
        PartialNEST(slice_type="eMBB", latency_ms=-5)
    with pytest.raises(ValidationError):
        PartialNEST(latency_ms=5)
