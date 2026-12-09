"""Deterministic English parser for service requests and single-metric changes."""
import re

from slicesel.intent.request import Metric
from slicesel.intent.translation import Modify, New, conversation, explicit_scope, finish
from slicesel.nest.schema import PartialNEST, SliceType

NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
DL = r"(?:\bdl(?:throughput)?\b|downlink|downstream|download)"
UL = r"(?:\bul(?:throughput)?\b|uplink|upstream|upload)"
LATENCY = r"(?:latenc\w*|delay)"
DEVICES = r"(?:devices?|sensors?|endpoints?)"
AVAILABILITY = r"availability"
RATE_UNIT = r"(?:[kmg]bps|[kmg]bit/s)"
INCREASE = r"\b(?:increas\w*|rais\w*|rise|uplifts?|elevat\w*|boost\w*|improv\w*|enhanc\w*)\b"
# Direction indicated by a signed percentage or "more", even after a separate scope turn.
PERCENT_GAIN = rf"(?:\+\s*{NUMBER}\s*(?:%|percent\b)|{NUMBER}\s*(?:%|percent\b)\s+more\b|\bgain\s+{NUMBER}\s*(?:%|percent\b))"
DECREASE = r"\b(?:decreas\w*|reduc\w*|lower\w*)\b"
SET = r"\b(?:set|fix\w*|defin\w*|alter\w*)\b"
CLASS_HINTS = {
    SliceType.URLLC: r"\b(robot\w*|surgery|surgical|autonomous|mission.critical|emergency|safety|industrial automation|remote control|teleoperat\w*|critical communication)\b",
    SliceType.MMTC: r"\b(iot|sensors?|meters?|metering|telemetry|massive|monitoring devices|smart lighting)\b",
    SliceType.EMBB: r"\b(video|stream\w*|broadband|browsing|gaming|media|download\w*|headsets?|internet|viewers?|bandwidth|journalists?|4k|8k|vr|ar)\b",
}
METRICS = {Metric.DL_THROUGHPUT_MBPS: DL, Metric.UL_THROUGHPUT_MBPS: UL,
           Metric.LATENCY_MS: LATENCY, Metric.AVAILABILITY_PCT: AVAILABILITY,
           Metric.MAX_DEVICES: rf"(?:device count|{DEVICES})"}


# Quantidades por extenso e prazos adjetivais em conversas curtas.
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
         "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30}


def normalise_quantities(text):
    pattern = r"\b(" + "|".join(WORDS) + r")(?=[ -](?:percent|minut|hours?|seconds?))"
    text = re.sub(pattern, lambda m: str(WORDS[m[1]]), text)
    text = re.sub(r"\bhalf an hour\b", "30 minutes", text)
    return re.sub(r"(\d)-(?=minute|hour|second|percent)", r"\1 ", text)


# Minutes per unit of a stated deadline.
DEADLINE_UNITS = {"se": 1 / 60, "mi": 1, "hr": 60, "ho": 60, "da": 1440}
DEADLINE = re.compile(r"(?:(?<![\d.])(\d+(?:\.\d+)?)\s*|\b(an?)\s+)"
                      r"(sec(?:ond)?s?|min(?:ute)?s?|hrs?|hours?|days?)\b")
DEADLINE_CUE = re.compile(r"\b(?:within|deadline|no later than)\b[^.;\n]{0,30}?\b(?:sec(?:ond)?s?|min(?:ute)?s?|hrs?|hours?|days?)\b")


def stated_deadline(text):
    """ISO 8601 duration of the first stated deadline; None only if the text states none."""
    if match := DEADLINE.search(text):
        seconds = round(float(match[1] or 1) * DEADLINE_UNITS[match[3][:2]] * 60, 6)
        return f"PT{seconds / 60:g}M" if seconds % 60 == 0 else f"PT{seconds:g}S"
    if DEADLINE_CUE.search(text):
        raise ValueError("Clarify the deadline as a number of seconds, minutes, hours or days.")
    return None


def number(token):
    return float(token.replace(",", ""))


def quantity(text, marker, unit):
    """Valor com unidade junto da métrica. Não atravessa outro número nem outra direção."""
    gap = rf"(?:(?!{DL}|{UL}|\band\b)[^\d,;.!?\n]){{0,42}}?"
    match = re.search(rf"{marker}{gap}({NUMBER})\s*({unit})\b", text)
    if not match:
        match = re.search(rf"({NUMBER})\s*({unit})\s+(?:of )?{marker}", text)
    if match:
        return number(match[1]), match[2]


def rate_mbps(value, unit):
    return value * {"k": 0.001, "m": 1.0, "g": 1000.0}[unit[0]]


def priorities(text):
    result = {}
    markers = {"isolation": "isolation|security", "qos_fit": "qos",
               "resource_cost": "cost", "deployment_time": "deployment time",
               "sla_risk": "sla risk"}
    for field, names in markers.items():
        link = r"\s+(?:(?:is|priority|for)\s+){0,3}"
        labels = r"(critical|high|normal)"
        pattern = rf"(?:{names}){link}{labels}\b|\b{labels}{link}(?:{names})\b"
        if match := re.search(pattern, text):
            label = match[1] or match[2]
            result[field] = "critical" if label.startswith("crit") else "normal" if label == "normal" else "high"
    return result


def requested_type(text):
    explicit = [typ for typ in SliceType if re.search(rf"\b{typ.value.lower()}\b", text)]
    if len(explicit) == 1:
        return explicit[0]
    if not explicit:
        for typ, pattern in CLASS_HINTS.items():
            if re.search(pattern, text):
                return typ
    raise ValueError("Missing or ambiguous service class")


def new_request(original, text):
    fields = {"slice_type": requested_type(text)}
    for key, marker in (("dl_throughput_mbps", DL), ("ul_throughput_mbps", UL)):
        if value := quantity(text, marker, RATE_UNIT):
            fields[key] = rate_mbps(*value)
    if value := quantity(text, LATENCY, "ms|milliseconds?"):
        fields["latency_ms"] = value[0]
    device_class = fields["slice_type"].value.lower()
    if devices := re.search(rf"\b(\d{{1,3}}(?:,\d{{3}})+|\d+)\s+(?:{device_class}\s+)?{DEVICES}\b", text):
        fields["max_devices"] = int(devices[1].replace(",", ""))
    if avail := re.search(rf"{AVAILABILITY}[^\d;,.]{{0,20}}({NUMBER})\s*%|({NUMBER})\s*%\s*{AVAILABILITY}", text):
        fields["availability_pct"] = number(avail[1] or avail[2])
    if priority := re.search(r"\bpriority\s*([1-5])\b", text):
        fields["priority"] = int(priority[1])
    dates = [re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", d) for d in re.findall(
        r"\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?(?![\d:])", original)]
    if dates:
        if len(dates) > 2:
            raise ValueError("Ambiguous time window")
        fields["time_window"] = {"start": dates[0], "end": dates[1] if len(dates) == 2 else None}
    return New(kind="new", nest=PartialNEST(**fields), priorities=priorities(text))


def modification(original, text):
    target, cell = explicit_scope(original)
    metrics = [k for k, pattern in METRICS.items() if re.search(pattern, text)]
    if target is None or len(metrics) != 1:
        raise ValueError("Specify one target service, one metric and at most one cell")
    metric = metrics[0]
    increase = re.search(INCREASE, text) or re.search(PERCENT_GAIN, text)
    decrease = re.search(DECREASE, text)
    absolute = re.search(rf"\bto\s+{NUMBER}", text)
    if not absolute and not (increase or decrease):
        absolute = re.search(SET, text)
    percent = re.findall(rf"({NUMBER})\s*(?:%|percent\b)", text)
    if not absolute:
        if len(percent) != 1 or bool(increase) == bool(decrease):
            raise ValueError("A relative change requires a direction and a percentage")
        change, value = ("increase_percent" if increase else "decrease_percent"), number(percent[0])
    else:
        change = "set_absolute"
        units = {Metric.DL_THROUGHPUT_MBPS: RATE_UNIT, Metric.UL_THROUGHPUT_MBPS: RATE_UNIT,
                 Metric.LATENCY_MS: r"ms\b|milliseconds?\b", Metric.MAX_DEVICES: DEVICES,
                 Metric.AVAILABILITY_PCT: r"%|percent\b"}
        # "from 10 Mbps to 20 Mbps" indica o segundo valor.
        bound = re.search(rf"\bto\s+(?={NUMBER})", text)
        value_text = text[bound.end():] if bound else text
        match = re.search(rf"({NUMBER})\s*({units[metric]})", value_text)
        if not match and metric is Metric.MAX_DEVICES:
            match = re.search(r"\bto\s+(\d+)\b", text)
        if not match:
            raise ValueError("An absolute change requires a value in the metric unit")
        value = number(match[1])
        if metric in (Metric.DL_THROUGHPUT_MBPS, Metric.UL_THROUGHPUT_MBPS):
            value = rate_mbps(value, match[2])
    deadline = stated_deadline(text)
    return Modify(kind="modify", target_slice_id=target, target_cell_id=cell,
                  metric=metric, change_type=change, value=value, deadline=deadline, priorities=priorities(text))


def translate(text, *, now):
    original = conversation(text)
    text = normalise_quantities(original.lower())
    action = re.search(INCREASE, text) or re.search(DECREASE, text) or re.search(SET, text)
    # "set up a slice" é aprovisionamento de um serviço novo.
    new = re.search(r"\b(?:creat\w*|provision\w*|set up|deploy|establish)\b", text)
    if not new and not action and re.search(PERCENT_GAIN, text):
        action = explicit_scope(original)[0]
    if action and not new:
        draft = modification(original, text)
    else:
        draft = new_request(original, text)
    return finish(draft, original, now)
