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


def test_exact_area_and_unrepresentable_grid_selections():
    from slicesel.actuation.area import booking_area

    grid = {}
    for y in range(3):
        for x in range(5):
            grid[y*5+x] = ((x,y), (x+1,y), (x+1,y+1), (x,y+1), (x,y))
    simple, error = booking_area([0, 1, 5], grid)
    assert error is None and len(simple["boundary"]) == 8
    for cells in ([0, 4], [0, 6], [0, 1, 2, 5, 7, 10, 11, 12], [80]):
        area, issue = booking_area(cells, grid)
        assert area is None and "serviceArea" in issue
    nest = complete_nest(PartialNEST(slice_type="eMBB", max_devices=1, area=[1]),
                         default_time_window=TimeWindow(start=datetime(2026, 1, 1, tzinfo=timezone.utc)))
    assert camara_booking(nest, simple)["status"] == "representable"
    big, issue = booking_area(list(grid), grid)
    assert issue is None and len(big["boundary"]) == 16
    preview = camara_booking(nest, big)
    assert preview["status"] == "needs_adaptation" and "16" in preview["warnings"][0]
    assert camara_booking(nest, None, area_issue="serviceArea: indisponível")["status"] == "needs_adaptation"


def test_invalid_contours_never_report_readiness():
    from slicesel.actuation.area import area_problem

    crossing = {"areaType": "POLYGON", "boundary": [{"longitude": x, "latitude": y}
                for x,y in [(0,0), (1,1), (0,1), (1,0)]]}
    assert "cruzamento" in area_problem(crossing)
    assert area_problem({"areaType": "CIRCLE", "radius": 4, "center": {"latitude": 150, "longitude": 5}})
