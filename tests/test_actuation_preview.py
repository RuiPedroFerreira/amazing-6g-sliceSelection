from datetime import datetime, timezone

from slicesel.actuation.preview import camara_booking
from slicesel.nest.schema import PartialNEST, TimeWindow
from slicesel.nest.templates import complete_nest


def test_camara_preview_preserves_out_of_range_count_and_exact_units():
    nest = complete_nest(PartialNEST(slice_type="eMBB", max_devices=25, dl_throughput_mbps=0.5,
                                    ul_throughput_mbps=2000, latency_ms=0.25, area=[1]),
                         default_time_window=TimeWindow(start=datetime(2026, 1, 1, tzinfo=timezone.utc)))
    area = {"areaType": "CIRCLE", "center": {"latitude": 45, "longitude": 9}, "radius": 100}
    preview = camara_booking(nest, area)
    assert preview["body"]["serviceArea"] == area
    assert "endDate" not in preview["body"]["serviceTime"]
    profile = preview["body"]["sliceQosProfile"]
    assert profile["maxNumOfDevices"] == 25
    assert profile["downStreamRatePerDevice"] == {"value": 500, "unit": "kbps"}
    assert profile["upStreamRatePerDevice"] == {"value": 2, "unit": "Gbps"}
    assert profile["downStreamDelayBudget"] == {"value": 250, "unit": "Microseconds"}
    assert len(preview["warnings"]) == 1 and "maxNumOfDevices" in preview["warnings"][0]
