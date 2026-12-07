"""Opt-in semantic checks against the real, local qwen2.5:14b model."""
from datetime import datetime, timezone
import os

import pytest

from slicesel.intent.ollama_translator import translate

pytestmark = pytest.mark.skipif(os.getenv("SLICESEL_TEST_OLLAMA") != "1", reason="requires local Ollama inference")
NOW = datetime(2013, 12, 4, tzinfo=timezone.utc)


@pytest.mark.parametrize("turns", [
    ["Could the current network host an additional broadband service for our cameras downtown?"],
    ["We have 20 new sensors to connect.", "Can their mMTC traffic use slice s07 as it stands?"],
    ["Check whether the existing service has room for a new URLLC tenant. Keep its configuration as it is."],
])
def test_request_to_place_workload_is_new(turns):
    request = translate(turns, now=NOW)
    assert request.kind == "new" and request.nest is not None and request.target_slice_id is None


@pytest.mark.parametrize("turns,target,metric,change,value", [
    (["The existing slice s07 covers downtown.",
      "Raise its uplink throughput by 8% so it can accommodate the new devices."],
     "s07", "ul_throughput_mbps", "increase_percent", 8),
    (["To support a new tenant, set the device count on slice ABC to 75 devices."],
     "ABC", "max_devices", "set_absolute", 75),
    (["Could the current coverage serve more cameras if we change it? Please reduce latency on service Gold to 6 ms."],
     "Gold", "latency_ms", "set_absolute", 6),
])
def test_change_to_existing_service_is_modify(turns, target, metric, change, value):
    request = translate(turns, now=NOW)
    assert (request.kind, request.target_slice_id, request.metric, request.change_type, request.value) == (
        "modify", target, metric, change, value)


@pytest.mark.parametrize("text", [
    "Raise the uplink throughput by 8% within the existing coverage.",
    "We need an adjustment to the existing service.",
])
def test_incomplete_change_requires_clarification(text):
    with pytest.raises(ValueError, match="Clarify"):
        translate(text, now=NOW)
