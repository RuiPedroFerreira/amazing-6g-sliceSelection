"""Build offline TMF921 intent and CAMARA booking previews for a selected alternative."""
from decimal import Decimal

from slicesel.actuation.area import area_problem
from slicesel.alternatives import Alternative
from slicesel.nest.schema import NEST

ACTIONS = {"reutilizar": "reuse", "ajustar": "adjust", "migrar": "migrate", "criar": "create"}


def _quantity(value, units, limit, field, warnings):
    original = Decimal(str(value))
    for unit, multiplier in units:
        converted = original * Decimal(multiplier)
        if converted == converted.to_integral_value() and converted <= limit:
            return {"value": int(converted), "unit": unit}
    warnings.append(f"{field} cannot be represented exactly as a permitted integer and unit.")
    return {"value": value, "unit": units[0][0]}


def camara_booking(nest: NEST, service_area: dict | None, *, area_issue=None, expected_start=None) -> dict:
    warnings = []
    if issue := area_issue or area_problem(service_area):
        warnings.append(issue)
    if nest.max_devices > 20:
        warnings.append(f"maxNumOfDevices is {nest.max_devices}; the booking schema permits up to 20.")
    rate_units = (("Mbps", "1"), ("kbps", "1000"), ("bps", "1000000"),
                  ("Gbps", "0.001"), ("Tbps", "0.000001"))
    delay_units = (("Milliseconds", "1"), ("Microseconds", "1000"), ("Nanoseconds", "1000000"))
    delay = _quantity(nest.latency_ms, delay_units, 2**31 - 1, "delay budget", warnings)
    window = {"startDate": (expected_start or nest.time_window.start).isoformat()}
    if nest.time_window.end is not None:
        window["endDate"] = nest.time_window.end.isoformat()
    profile = {"maxNumOfDevices": nest.max_devices,
               "downStreamRatePerDevice": _quantity(nest.dl_throughput_mbps, rate_units, 1024, "downlink", warnings),
               "upStreamRatePerDevice": _quantity(nest.ul_throughput_mbps, rate_units, 1024, "uplink", warnings),
               "downStreamDelayBudget": delay, "upStreamDelayBudget": delay}
    return {"body": {"serviceTime": window, "serviceArea": service_area, "sliceQosProfile": profile},
            "warnings": warnings, "status": "needs_adaptation" if warnings else "representable"}


def mock_actuation(alt: Alternative, service_area: dict | None, *, area_issue=None) -> dict:
    """Describe the selected change and project its resulting service requirements into CAMARA."""
    action = ACTIONS[alt.action]
    iri = f"urn:slicesel:intent:{alt.service_id}"
    graph = {"@context": {"@vocab": "urn:slicesel:poc:"},
             "@graph": [{"@id": iri, "@type": "SliceDecision", "action": action,
                         "service": alt.service_id, "host": alt.host_id,
                         "requirements": alt.service_nest.model_dump(mode="json", exclude={"assumed"},
                                                                    exclude_none=True)}]}
    return {"activation": {"requested": alt.requested_start.isoformat(), "expected": alt.expected_start.isoformat(),
                           "confirmed": None}, "tmf921": {"@type": "Intent", "name": f"{action.title()} {alt.service_id}",
                       "expression": {"@type": "JsonLdExpression", "iri": iri, "expressionValue": graph}},
            "camara": camara_booking(alt.service_nest, service_area, area_issue=area_issue, expected_start=alt.expected_start)}
