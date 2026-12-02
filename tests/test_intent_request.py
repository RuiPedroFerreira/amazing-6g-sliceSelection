from datetime import timedelta

import pytest
from pydantic import ValidationError

from slicesel.intent.request import (
    ChangeType,
    Criterion,
    IntentKind,
    IntentRequest,
    Metric,
    PriorityLabel,
    Priorities,
)
from slicesel.nest.schema import NEST


@pytest.fixture
def modify_fields():
    # CAIF: "increase DL throughput by 5% on slice 1 of cell 1 in 30 minutes"
    return {
        "kind": "modify",
        "target_slice_id": "Cell_1_Slice_1",
        "metric": "dl_throughput_mbps",
        "change_type": "increase_percent",
        "value": 5,
        "deadline": "PT30M",
    }


def test_new_service_request(nest_fields):
    request = IntentRequest(kind="new", nest=NEST(**nest_fields))
    assert request.kind is IntentKind.NEW
    assert request.nest.latency_ms == 10


def test_modify_request(modify_fields):
    request = IntentRequest(**modify_fields)
    assert request.kind is IntentKind.MODIFY
    assert request.metric is Metric.DL_THROUGHPUT_MBPS
    assert request.change_type is ChangeType.INCREASE_PERCENT
    assert request.value == 5
    assert request.deadline == timedelta(minutes=30)
    assert request.nest is None


@pytest.mark.parametrize("kind", ["new", "modify"])
def test_json_round_trip(kind, nest_fields, modify_fields):
    fields = {"kind": "new", "nest": nest_fields} if kind == "new" else modify_fields
    request = IntentRequest(**fields, priorities={"isolation": "critical"})
    assert IntentRequest.model_validate_json(request.model_dump_json()) == request


def test_new_requires_nest():
    with pytest.raises(ValidationError, match="nest"):
        IntentRequest(kind="new")


@pytest.mark.parametrize(
    "field, value",
    [
        ("target_slice_id", "s1"),
        ("metric", "latency_ms"),
        ("change_type", "set_absolute"),
        ("value", 1),
        ("deadline", "PT1M"),
    ],
)
def test_new_rejects_modification_fields(nest_fields, field, value):
    with pytest.raises(ValidationError, match=field):
        IntentRequest(kind="new", nest=nest_fields, **{field: value})


@pytest.mark.parametrize("field", ["target_slice_id", "metric", "change_type", "value", "deadline"])
def test_modify_requires_field(modify_fields, field):
    del modify_fields[field]
    with pytest.raises(ValidationError, match=field):
        IntentRequest(**modify_fields)


def test_modify_rejects_nest(modify_fields, nest_fields):
    with pytest.raises(ValidationError, match="nest"):
        IntentRequest(**modify_fields, nest=nest_fields)


@pytest.mark.parametrize(
    "changes",
    [
        {"target_slice_id": ""},
        {"metric": "reliability_pct"},
        {"change_type": "double"},
        {"value": 0},
        {"value": -5},
        {"value": float("nan")},
        {"deadline": "PT0S"},
        {"deadline": "-PT5M"},
        {"change_type": "decrease_percent", "value": 100},
        {"change_type": "set_absolute", "metric": "availability_pct", "value": 101},
        {"change_type": "set_absolute", "metric": "max_devices", "value": 10.5},
    ],
)
def test_modify_rejects_invalid_values(modify_fields, changes):
    with pytest.raises(ValidationError):
        IntentRequest(**{**modify_fields, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"value": 250},
        {"change_type": "decrease_percent", "value": 99.5},
        {"change_type": "set_absolute", "metric": "latency_ms", "value": 2.5},
        {"change_type": "set_absolute", "metric": "max_devices", "value": 5000},
    ],
)
def test_modify_accepts_valid_values(modify_fields, changes):
    assert IntentRequest(**{**modify_fields, **changes}).value == changes["value"]


def test_priorities_default_to_normal(modify_fields):
    priorities = IntentRequest(**modify_fields).priorities
    assert [getattr(priorities, c.value) for c in Criterion] == [PriorityLabel.NORMAL] * 6


def test_priorities_cover_exactly_the_six_criteria():
    assert [c.value for c in Criterion] == list(Priorities.model_fields)
    assert len(Criterion) == 6


def test_priority_labels(modify_fields):
    request = IntentRequest(**modify_fields, priorities={"isolation": "critical", "sla_risk": "high"})
    assert request.priorities.isolation is PriorityLabel.CRITICAL
    assert request.priorities.sla_risk is PriorityLabel.HIGH
    assert request.priorities.energy is PriorityLabel.NORMAL


@pytest.mark.parametrize(
    "priorities",
    [{"isolation": 1.5}, {"isolation": 2}, {"isolation": "1.25"}, {"isolation": "low"}, {"cost": "high"}],
)
def test_priorities_reject_numbers_and_unknown_names(priorities):
    # o LLM só devolve rótulos, nunca números
    with pytest.raises(ValidationError):
        Priorities(**priorities)
