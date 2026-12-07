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
