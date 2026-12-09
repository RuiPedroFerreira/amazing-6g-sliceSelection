from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from urllib.error import URLError

import pytest

from slicesel.intent import ollama_translator, rules_parser
from slicesel.intent.translation import DRAFT, finish
from slicesel.twin.zones import resolve_area, scenario_area

NOW = datetime(2013, 12, 4, tzinfo=timezone.utc)


def rules(*turns):
    return rules_parser.translate(turns, now=NOW)


def test_english_user_example_preserves_target_direction_deadline():
    r = rules("Increase DL throughput by 5% on slice 1 in cell 1 within 10 minutes.")
    assert (r.kind, r.target_slice_id, r.target_cell_id) == ("modify", "1", 1)
    assert (r.metric, r.change_type, r.value) == ("dl_throughput_mbps", "increase_percent", 5)
    assert r.deadline == timedelta(minutes=10) and not r.assumed


def test_multiturn_preserves_case_and_tenant_key():
    r = rules("Slice ID Host/Sv-09.", "That slice is in cell ID 42.",
              "Reduce the uplink throughput by 7%.")
    assert (r.target_slice_id, r.target_cell_id, r.metric, r.value) == ("Host/Sv-09", 42, "ul_throughput_mbps", 7)
    assert r.change_type == "decrease_percent" and r.deadline is None
    assert r.with_default_deadline(timedelta(minutes=30)).assumed[0].field == "deadline"


@pytest.mark.parametrize("draft_target", ["1", "one", "slice one"])
def test_spoken_slice_and_cell_survive_model_grounding(draft_target):
    turns = ("Scope: slice one.", "Location: cell one.", "Improve downlink capacity.",
             "Target increase is five percent.", "Time limit: 30 minutes.")
    draft = dict(kind="modify", target_slice_id=draft_target, metric="dl_throughput_mbps",
                 change_type="increase_percent", value=5, deadline="PT30M")

    def chat(text, instructions, schema, endpoint, timeout):
        return json.dumps({"kind": "modify"} if schema.get("title") == "Route" else draft)

    request = ollama_translator.translate(turns, now=NOW, chat=chat)
    assert (request.target_slice_id, request.target_cell_id) == ("1", 1)
    assert request == rules(*turns)


@pytest.mark.parametrize("scope,expected", [
    ("slice ninety-nine in cell forty two", ("99", 42)),
    ("slice one in cell one, again slice 1 in cell 1", ("1", 1)),
    ("slice One/Sv-09 in cell 4", ("One/Sv-09", 4)),
    ("slice Host/service_one", ("Host/service_one", None)),
    ("slice 007", ("007", None)),
])
def test_normalisation_is_confined_to_spoken_identifiers(scope, expected):
    request = rules(f"Raise downlink on {scope} by five percent.")
    assert (request.target_slice_id, request.target_cell_id) == expected


@pytest.mark.parametrize("scope", ["slice one and slice 2", "slice two hundred"])
def test_spoken_target_is_never_partially_applied(scope):
    with pytest.raises(ValueError):
        rules(f"Raise downlink on {scope} by five percent.")


@pytest.mark.parametrize("text,metric,value", [
    ("Set uplink on slice ABC to 0.02 Gbps.", "ul_throughput_mbps", 20),
    ("Increase availability to 99.95% on slice 1.", "availability_pct", 99.95),
    ("Set device count on slice ABC to 30.", "max_devices", 30),
])
def test_absolute_quantity(text, metric, value):
    r = rules(text)
    assert (r.metric, r.change_type, r.value) == (metric, "set_absolute", value)


@pytest.mark.parametrize("text", [
    "Increase the downlink throughput by 5 Mbps on slice 1.",
    "Increase throughput by 5% on slice A.",
    "Reduce latency by 100% on slice A.",
    "Increase uplink on slice A and slice B by 5%.",
    "Set up an eMBB service from 2030-01-02T03:04:00.",
    "",
])
def test_unrepresentable_requests(text):
    with pytest.raises(ValueError):
        rules(text)


def test_service_fields_grounded_context_and_provenance():
    r = rules("Create eMBB downtown: 1 Gbps downstream and 20 Mbps uplink, 15 devices, "
              "8 ms latency, 99.8% availability, logical isolation. Isolation is high.")
    n = r.nest
    assert (n.dl_throughput_mbps, n.ul_throughput_mbps, n.latency_ms) == (1000, 20, 8)
    assert (n.availability_pct, n.max_devices, n.isolation) == (99.8, 15, "logical")
    assert n.area == resolve_area("downtown").cells
    assert n.time_window.start == NOW and r.priorities.isolation == "high"
    assert {a.field for a in n.assumed} == {"priority", "time_window"}


def test_extraction_context_distinguishes_decision_and_service_priorities():
    turns = "We need logical isolation. Isolation is critical. Deployment time is high priority."
    context = ollama_translator.retrieved_context(turns)
    assert '"isolation": "critical"' in context and '"deployment_time": "high"' in context
    numeric_priority = ollama_translator.retrieved_context("Use logical isolation with service priority 4.")
    assert "Decision preferences" not in numeric_priority


def test_per_device_rates_in_both_word_orders():
    r = rules("Create URLLC, downlink rate of 4 Mbps and upstream throughput of 3 Mbps.")
    assert (r.nest.dl_throughput_mbps, r.nest.ul_throughput_mbps) == (4, 3)


def test_default_area_vs_explicit_window():
    r = rules("mMTC service from 2026-01-02T10:00:00Z to 2026-01-02T12:00:00Z")
    assert r.nest.area == scenario_area()
    assert r.nest.time_window.end - r.nest.time_window.start == timedelta(hours=2)
    assumed = {a.field for a in r.nest.assumed}
    assert "area" in assumed and "time_window" not in assumed


def test_model_response_is_validated_and_defaults_are_shared(monkeypatch):
    draft = {"kind": "new", "nest": {"slice_type": "mMTC"}}

    def post(request, timeout):
        data = json.loads(request.data)
        assert data["options"]["temperature"] == 0 and data["model"] == "qwen2.5:14b"
        assert data["messages"][1]["content"] == "Need mMTC at the stadium"
        if data["format"].get("title") == "Route":
            return BytesIO(json.dumps({"message": {"content": '{"kind":"new"}'}}).encode())
        assert "stadium" in data["messages"][0]["content"]
        return BytesIO(json.dumps({"message": {"content": json.dumps(draft)}}).encode())

    monkeypatch.setattr(ollama_translator, "urlopen", post)
    r = ollama_translator.translate("Need mMTC at the stadium", now=NOW)
    assert r == rules("Need mMTC at the stadium")
    draft["alternative"] = "A3"
    with pytest.raises(ValueError):
        ollama_translator.translate("Need mMTC at the stadium", now=NOW)


def test_fallback_identifies_engine(monkeypatch):
    def offline(*args, **kwargs):
        raise URLError("unavailable")

    monkeypatch.setattr(ollama_translator, "urlopen", offline)
    r, engine = ollama_translator.translate_with_fallback("Create eMBB downtown", now=NOW)
    assert engine == "rules" and r.nest.slice_type == "eMBB"


def test_invalid_change_cannot_enter_decision():
    draft = DRAFT.validate_python(dict(kind="modify", target_slice_id="A", metric="max_devices",
                                       change_type="set_absolute", value=2.3))
    with pytest.raises(ValueError):
        finish(draft, "Slice A", NOW)


def test_adjectival_deadline_and_percentage_in_words():
    r = rules("Raise downlink on slice 1 by five percent in a ten-minute window")
    assert r.value == 5 and r.deadline == timedelta(minutes=10)


def test_model_cannot_reinterpret_relative_mbps_as_an_absolute_rate():
    draft = DRAFT.validate_python(dict(kind="modify", target_slice_id="1", metric="dl_throughput_mbps",
                                       change_type="set_absolute", value=5))
    with pytest.raises(ValueError, match="percentage"):
        finish(draft, "Increase DL by 5 Mbps on slice 1", NOW)


def test_absolute_change_uses_destination():
    r = rules("Raise UL from 10 Mbps to 20 Mbps on slice A.")
    assert r.change_type == "set_absolute" and r.value == 20


def test_literal_scope_overrides_model_display_name_and_missing_cell():
    draft = DRAFT.validate_python(dict(kind="modify", target_slice_id="slice HOST/Sv-13",
                                       metric="latency_ms", change_type="set_absolute", value=15))
    request = finish(draft, "Slice ID HOST/Sv-13 in cell 36. Set latency to 15 ms.", NOW)
    assert (request.target_slice_id, request.target_cell_id) == ("HOST/Sv-13", 36)


def test_model_cannot_invent_area_in_an_unrecognised_location():
    draft = DRAFT.validate_python({"kind": "new", "nest": {"slice_type": "eMBB", "area": [1]}})
    request = finish(draft, "Provide eMBB in an unspecified neighbourhood.", NOW)
    assert request.nest.area == scenario_area()
    assert "area" in {item.field for item in request.nest.assumed}
    assert finish(draft, "Provide eMBB in cells 2 and 4.", NOW).nest.area == (2, 4)


def test_command_outputs_english_provenance(capsys, monkeypatch):
    from io import StringIO
    from slicesel.intent.__main__ import main

    monkeypatch.setattr("sys.argv", ["slicesel.intent", "--engine", "rules", "--at", "2030-01-02T10:00:00Z"])
    monkeypatch.setattr("sys.stdin", StringIO("Provide URLLC in cell 40"))
    assert main() == 0
    payload = json.loads(capsys.readouterr().out)
    sources = {a["field"]: a["source"] for a in payload["request"]["nest"]["assumed"]}
    assert sources["time_window"] == "PoC assumption: default time window from context"
    assert sources["dl_throughput_mbps"].startswith("PoC assumption:")
    assert payload["request"]["nest"]["area"] == [40]


@pytest.mark.parametrize("kind,text,result", [
    ("new", "Can slice s17 host a new eMBB service for 25 devices?", {
        "kind": "new", "nest": {"slice_type": "eMBB", "max_devices": 25}}),
    ("modify", ("Slice s17 already covers the new tenant.", "Set its device count to 25 devices."), {
        "kind": "modify", "target_slice_id": "s17", "metric": "max_devices", "change_type": "set_absolute",
        "value": 25}),
])
def test_route_and_extraction_use_all_turns(monkeypatch, kind, text, result):
    calls = []

    def chat(turns, instructions, schema, endpoint, timeout):
        calls.append((turns, schema))
        return json.dumps({"kind": kind} if len(calls) == 1 else result)

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    translated, engine = ollama_translator.translate_with_fallback(text, now=NOW)
    assert engine == "ollama" and translated.kind == kind
    assert len(calls) == 2 and calls[0][0] == calls[1][0]
    if isinstance(text, tuple):
        assert calls[0][0] == "\n".join(text)
    assert "anyOf" in calls[1][1]


def test_wrong_extraction_branch_cannot_override_route(monkeypatch):
    def chat(text, instructions, schema, endpoint, timeout):
        return json.dumps({"kind": "new"} if schema.get("title") == "Route" else {
            "kind": "modify", "target_slice_id": "fake", "metric": "max_devices",
            "change_type": "set_absolute", "value": 42})

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    text = "Could the existing coverage host 42 eMBB devices?"
    with pytest.raises(ValueError):
        ollama_translator.translate(text, now=NOW)
    req, engine = ollama_translator.translate_with_fallback(text, now=NOW)
    assert engine == "rules" and req.kind == "new" and req.nest.max_devices == 42


def test_routing_conflict_reextracts_original_turns(monkeypatch):
    text = "Can an existing slice host our URLLC service for 25 devices?"
    calls = []

    def chat(turns, instructions, schema, endpoint, timeout):
        assert turns == text
        calls.append(schema)
        if len(calls) == 1:
            return '{"kind":"new"}'
        if len(calls) == 2:
            return '{"kind":"modify","target_slice_id":"support","metric":"max_devices","change_type":"set_absolute","value":25}'
        assert schema["properties"]["kind"]["const"] == "new"
        return '{"kind":"new","nest":{"slice_type":"URLLC","max_devices":25}}'

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    request = ollama_translator.translate(text, now=NOW)
    assert len(calls) == 3
    assert request.kind == "new" and request.nest.max_devices == 25
    assert request.target_slice_id is None


def test_fallback_cannot_silently_switch_kind(monkeypatch):
    def chat(text, instructions, schema, endpoint, timeout):
        if schema.get("title") == "Route":
            return '{"kind":"modify"}'
        raise URLError("unavailable")

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    with pytest.raises(ValueError, match="disagree"):
        ollama_translator.translate_with_fallback("Can existing coverage host 42 eMBB devices?", now=NOW)


@pytest.mark.parametrize("translate", [ollama_translator.translate, ollama_translator.translate_with_fallback])
def test_clarify_route_stops_before_extraction(monkeypatch, translate):
    def chat(text, instructions, schema, endpoint, timeout):
        assert schema["title"] == "Route"
        return '{"kind":"clarify"}'

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    with pytest.raises(ValueError, match="Clarify"):
        translate("Please change the existing service.", now=NOW)


@pytest.mark.parametrize("invented", ["s99", "existing coverage", "", "8"])
def test_modification_requires_a_grounded_service(invented):
    draft = DRAFT.validate_python(dict(kind="modify", target_slice_id=invented, metric="ul_throughput_mbps",
                                       change_type="increase_percent", value=8))
    with pytest.raises(ValueError, match="Clarify"):
        finish(draft, "Raise the uplink by 8% within the existing coverage.", NOW)


def test_service_can_be_identified_by_its_bare_tenant_key():
    draft = DRAFT.validate_python(dict(kind="modify", target_slice_id="West/T-42", metric="latency_ms",
                                       change_type="set_absolute", value=6))
    assert finish(draft, "Set latency to 6 ms for WEST/T-42.", NOW).target_slice_id == "WEST/T-42"


def test_placement_verb_is_not_a_service_identifier():
    from slicesel.intent.translation import explicit_scope

    assert explicit_scope("Could an existing slice support these devices?") == (None, None)
    assert explicit_scope("Change slice ID support in cell identifier 5.") == ("support", 5)
    assert explicit_scope("The slice is ID 1. Its cell identifier is 3.") == ("1", 3)


def test_grounded_modification_survives_incorrect_placement_classification(monkeypatch):
    text = ("Slice ABC in cell 9 is the focus.", "Deliver a 12 percent uplift in uplink throughput.")
    draft = {"kind": "modify", "target_slice_id": "ABC", "target_cell_id": 9,
             "metric": "ul_throughput_mbps", "change_type": "increase_percent", "value": 12}

    def chat(turns, instructions, schema, endpoint, timeout):
        return json.dumps({"kind": "new"} if schema.get("title") == "Route" else draft)

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    assert ollama_translator.translate(text, now=NOW).kind == "modify"


def test_conflicting_quantity_cannot_corroborate_a_modification(monkeypatch):
    draft = {"kind": "modify", "target_slice_id": "ABC", "metric": "latency_ms",
             "change_type": "set_absolute", "value": 40}
    replies = iter([{"kind": "new"}, draft])

    def chat(text, instructions, schema, endpoint, timeout):
        return json.dumps(next(replies))

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    with pytest.raises(ValueError, match="Clarify"):
        ollama_translator.translate("Set latency on slice ABC to 6 ms.", now=NOW)


CELL_CASES = [
    ("mMTC admission request: cells 601 and 602, 125 devices in total.", [601, 602]),
    ("eMBB service in cells 601, 602 and 603 at the stadium for 20 devices.", [601, 602, 603]),
    ("URLLC service in cell 507, 30 devices.", [507]),
    ("mMTC in cells 10, 11, 40 sensors each.", [10, 11]),
    ("Provide eMBB in cells 601 and 602 during the event.", [601, 602]),
    ("Cells 601 and 602 need eMBB coverage.", [601, 602]),
    ("Provide eMBB in cells 601 and 602, 12.5 Mbps per device.", [601, 602]),
    ("Provide eMBB in cells 601, 602 and 603 now.", [601, 602, 603]),
    ("URLLC in cells 601 and 602, 8 controllers.", [601, 602]),
    ("eMBB in cell 40", [40]),
    ("In cell 4088 users need an eMBB service.", [4088]),
    ("Provide eMBB in cells 601 and 602 and 603.", [601, 602, 603]),
    ("Provide eMBB in cells 601, 602, 20 mobile devices.", [601, 602]),
    ("Provide eMBB in cells 601, 602, and 603.", [601, 602, 603]),
    ("Cells 601 and 602 serve users of an eMBB service.", [601, 602]),
]


def _ollama_new(monkeypatch, slice_type):
    def chat(turns, instructions, schema, endpoint, timeout):
        return '{"kind":"new"}' if schema.get("title") == "Route" else json.dumps(
            {"kind": "new", "nest": {"slice_type": slice_type}})
    monkeypatch.setattr(ollama_translator, "_chat", chat)


@pytest.mark.parametrize("text,cells", CELL_CASES)
def test_cell_list_reaches_admission_through_every_translator(monkeypatch, text, cells):
    """The NEST handed to admission covers exactly the named cells, marked as explicit."""
    slice_type = next(t for t in ("eMBB", "URLLC", "mMTC") if t in text)
    _ollama_new(monkeypatch, slice_type)
    for request in (rules_parser.translate(text, now=NOW), ollama_translator.translate(text, now=NOW),
                    ollama_translator.translate_with_fallback(text, now=NOW)[0]):
        assert list(request.nest.area) == cells
        assert "area" not in {a.field for a in request.nest.assumed}


def test_cell_reference_without_a_cell_id_requires_clarification():
    from slicesel.intent.translation import area_ids

    with pytest.raises(ValueError, match="Clarify which cells"):
        area_ids("Provide eMBB in cells 12.5 wide.")


def test_auto_prefers_model_reextraction_over_rules(monkeypatch):
    text = "Put 16 eMBB cameras at the stadium on capacity we already pay for. Each uploads at 12 Mbps."
    calls = []

    def chat(turns, instructions, schema, endpoint, timeout):
        calls.append(schema)
        if len(calls) == 1:
            return '{"kind":"new"}'
        if len(calls) == 2:
            return '{"kind":"modify","target_slice_id":"x","metric":"max_devices","change_type":"set_absolute","value":16}'
        return '{"kind":"new","nest":{"slice_type":"eMBB","max_devices":16,"ul_throughput_mbps":12}}'

    monkeypatch.setattr(ollama_translator, "_chat", chat)
    request, engine = ollama_translator.translate_with_fallback(text, now=NOW)
    assert engine == "ollama" and len(calls) == 3
    assert request.nest.max_devices == 16 and request.nest.ul_throughput_mbps == 12


def test_grounding_multizone_and_negated_isolation():
    from slicesel.intent.translation import New, finish
    from slicesel.nest.schema import PartialNEST

    text = "Provide eMBB in downtown and the university campus. Shared isolation is enough; do not use dedicated isolation."
    area = set(resolve_area("downtown").cells) | set(resolve_area("campus").cells)
    draft = New(kind="new", nest=PartialNEST(slice_type="eMBB", isolation="dedicated", area=[1]))
    for req in (rules(text), finish(draft, text, NOW)):
        assert len(req.nest.area) == 34 and set(req.nest.area) == area
        assert req.nest.isolation == "shared"
    assert resolve_area("industrial park").zone == "industrial_zone"
    for text in ("Provide eMBB in downtown or the campus.", "Provide eMBB without dedicated isolation."):
        with pytest.raises(ValueError, match="Clarify"):
            rules(text)


def test_model_cannot_supply_an_unmentioned_target_cell():
    from slicesel.intent.translation import Modify, finish

    draft = Modify(kind="modify", target_slice_id="A", target_cell_id=77, metric="latency_ms",
                   change_type="set_absolute", value=20)
    assert finish(draft, "Set latency on slice A to 20 ms.", NOW).target_cell_id is None


@pytest.mark.parametrize("text,area", [
    ("Provide eMBB in cell 5060 and cell 5061 for 20 devices.", {5060, 5061}),
    ("Provide eMBB in cell 5060 and cell 5061 at the stadium.", {5060, 5061}),
    ("Provide city-wide eMBB except cell 5060.", set(scenario_area()) - {5060}),
    ("Provide eMBB downtown except for cells 5060 and 5061.", set(resolve_area("downtown").cells) - {5060, 5061}),
    ("Provide city-wide eMBB excluding the campus.", set(scenario_area()) - set(resolve_area("campus").cells)),
])
def test_shared_extraction_grounds_coverage(text, area):
    draft = DRAFT.validate_python({"kind": "new", "nest": {"slice_type": "eMBB", "area": [5060]}})
    for request in rules(text), finish(draft, text, NOW):
        assert set(request.nest.area) == area


@pytest.mark.parametrize("location", ["except cell 5060", "in cell 5060 or cell 5061", "in cells 5060–5062",
                                      "in cell 5060 except cell 5060"])
def test_uncertain_or_empty_coverage_needs_clarification(location):
    with pytest.raises(ValueError, match="Clarify"):
        rules("Provide eMBB " + location)


def test_explicit_mandatory_start():
    assert rules("Provide eMBB. It must start at 2026-01-01T10:00:00Z.").nest.time_window.start_required
    assert rules("Provide eMBB. It must start now.").nest.time_window.start == NOW
    with pytest.raises(ValueError, match="Clarify"):
        rules("Provide eMBB. It must start at the agreed time.")


@pytest.mark.parametrize("location,expected", [
    ("downtown and the stadium, not the airport. Fans travel from the stadium.",
     set(resolve_area("downtown").cells + resolve_area("stadium").cells)),
    ("downtown and the stadium, not the airport where fans travel from the stadium.",
     set(resolve_area("downtown").cells + resolve_area("stadium").cells)),
    ("the airport as well as cells 100 and 101", set(resolve_area("airport").cells) | {100, 101}),
    ("cells 100 and 101 along with the airport", set(resolve_area("airport").cells) | {100, 101}),
    ("the airport and also cells 100 and 101", set(resolve_area("airport").cells) | {100, 101}),
    ("the airport, and also cells 100 and 101", set(resolve_area("airport").cells) | {100, 101}),
    ("cells 100 and 101 plus also the stadium", set(resolve_area("stadium").cells) | {100, 101}),
    ("downtown except cell 5060. Also include the airport.",
     (set(resolve_area("downtown").cells) - {5060}) | set(resolve_area("airport").cells)),
])
def test_grounding_combines_the_requested_areas(location, expected):
    request = rules("Provide eMBB in " + location)
    assert set(request.nest.area) == expected
    assert "area" not in {a.field for a in request.nest.assumed}


@pytest.mark.parametrize("words,level,assumed", [
    ("a dedicated team handles traffic cameras", "shared", True),
    ("a slice dedicated to traffic cameras", "shared", True),
    ("we don't need dedicated isolation", "shared", True),
    ("dedicated isolation is not required", "shared", True),
    ("a dedicated slice is not required", "shared", True),
    ("a dedicated slice isn't needed", "shared", True),
    ("dedicated resources are optional", "shared", True),
    ("a slice dedicated to robots, logical isolation is fine", "logical", False),
    ("isolation must not be shared. Use logical isolation", "logical", False),
])
def test_isolation_requirement_is_grounded_even_if_model_asserts_dedicated(words, level, assumed):
    draft = DRAFT.validate_python({"kind": "new", "nest": {"slice_type": "eMBB", "isolation": "dedicated"}})
    for req in (finish(draft, words, NOW), rules("Provide eMBB, " + words)):
        assert req.nest.isolation == level
        assert ("isolation" in {a.field for a in req.nest.assumed}) == assumed


def test_prohibition_with_multiple_possible_levels_requires_clarification():
    draft = DRAFT.validate_python({"kind": "new", "nest": {"slice_type": "eMBB", "isolation": "shared"}})
    with pytest.raises(ValueError, match="Clarify"):
        finish(draft, "Isolation must not be shared.", NOW)


@pytest.mark.parametrize("scope", ["Cell-1, Slice-1", "Cell1/Slice1", "Cell-1 / Slice-1", "Cell 1/Slice-1", "Slice-1/Cell-1"])
def test_compact_cell_and_slice_identifiers(scope):
    request = rules(scope, "Increase downlink throughput by 5% within 30 minutes.")
    assert (request.target_slice_id, request.target_cell_id) == ("1", 1)


MODIFY = "Increase DL throughput by 5% for slice 1 in cell 1 "


@pytest.mark.parametrize("words,minutes", [
    ("within 1.5 hours", 90), ("within 2.5 minutes", 2.5), ("within an hour", 60), ("within a minute", 1),
    ("within 1 hr", 60), ("within 2 hrs", 120), ("within 45 secs", .75), ("within 2 days", 2880),
    ("within 30 min", 30), ("within 10 minutes", 10), ("within half an hour", 30),
])
def test_stated_deadlines_are_read_exactly(words, minutes):
    assert rules(MODIFY + words).deadline == timedelta(minutes=minutes)


@pytest.mark.parametrize("words", ["within a few minutes", "within the hour", "deadline: soon-ish hours"])
def test_unreadable_deadline_requires_clarification_instead_of_the_default(words):
    with pytest.raises(ValueError, match="Clarify the deadline"):
        rules(MODIFY + words)


@pytest.mark.parametrize("stamp,expected", [
    ("2026-12-10T10:00:00.000+01:00", datetime(2026, 12, 10, 9, tzinfo=timezone.utc)),
    ("2026-12-10T10:00+0100", datetime(2026, 12, 10, 9, tzinfo=timezone.utc)),
    ("2026-12-10T10:00:00.5Z", datetime(2026, 12, 10, 10, 0, 0, 500000, tzinfo=timezone.utc)),
])
def test_iso_8601_start_variants(stamp, expected):
    assert rules("Provide eMBB downtown starting " + stamp).nest.time_window.start == expected
