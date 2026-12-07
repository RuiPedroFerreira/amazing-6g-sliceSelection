"""English translation examples and reference fields. ORION text stays on local disk."""
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from random import Random

from slicesel.datasets.caif import load_caif
from slicesel.datasets.orion import load_orion
from slicesel.intent.request import IntentRequest
from slicesel.nest.schema import PartialNEST, TimeWindow
from slicesel.nest.templates import complete_nest
from slicesel.twin.zones import load_zones, scenario_area

NOW = datetime(2013, 12, 4, 12, tzinfo=timezone.utc)
WINDOW = TimeWindow(start=NOW)


@dataclass(frozen=True)
class Case:
    source: str
    uid: str
    turns: tuple[str, ...]
    expected: dict
    family: str


def labelled(request):
    """Include optionals, priorities and provenance so that invented fields count as errors."""
    row = request.model_dump(mode="json")
    result = {k: v for k, v in row.items() if k not in ("priorities", "nest")}
    result.update({f"priorities.{k}": v for k, v in row["priorities"].items()})
    if row["nest"]:
        result.update({f"nest.{k}": v for k, v in row["nest"].items()})
    return result


# Famílias inteiras de redação separadas antes de avaliar. Sem geração com LLM.
NEW_TEMPLATES = {
    "dev": "Create a {typ} service in {zone} for {n} devices with DL {rate} Mbps.",
    "test": "Our {n} devices at {zone} need {rate} Mbps downlink each. Could an existing slice support this {typ} service?",
}
MOD_TEMPLATES = {
    "dev": "On slice {sid} in cell {cell}, {action} {metric} {prep} {value}{unit}{deadline}.",
    "test": "Cell {cell} hosts slice {sid}. Please {action} its {metric} {prep} {value}{unit}{deadline}.",
}


def generated(split):
    offset = 30 if split == "dev" else 0
    zones = {z.name: z for z in load_zones()}
    for i, typ in enumerate(("eMBB", "URLLC", "mMTC")):
        for j, zone in enumerate(("downtown", "stadium", "airport")):
            n, rate = 11 + offset + 12*i + j, 1 + offset + 3*i + j
            text = NEW_TEMPLATES[split].format(typ=typ, zone=zone, n=n, rate=rate)
            priorities = {}
            extra = {}
            if j == 1:
                text += " Isolation is critical."
                priorities["isolation"] = "critical"
            if split == "test" and j == 0:
                text += " Use logical isolation and 99.95% availability. Deployment time is high priority."
                extra.update(isolation="logical", availability_pct=99.95)
                priorities["deployment_time"] = "high"
            if split == "test" and j == 2:
                text += " We also need 2 Mbps uplink, 12 ms latency, from 2030-01-02T10:00:00Z to 2030-01-02T12:00:00Z."
                extra.update(ul_throughput_mbps=2, latency_ms=12,
                             time_window={"start": "2030-01-02T10:00:00Z", "end": "2030-01-02T12:00:00Z"})
            nest = complete_nest(PartialNEST(slice_type=typ, area=zones[zone].cells, max_devices=n,
                                             dl_throughput_mbps=rate, **extra), default_time_window=WINDOW)
            req = IntentRequest(kind="new", nest=nest, priorities=priorities)
            yield Case("generated-new", f"{split}-{i}-{j}", (text,), labelled(req), split+"-service")
    metrics = [("downlink throughput", "dl_throughput_mbps", " Mbps", 8),
               ("uplink throughput", "ul_throughput_mbps", " Mbps", 6),
               ("latency", "latency_ms", " ms", 12),
               ("availability", "availability_pct", "%", 99.95),
               ("device count", "max_devices", " devices", 27)]
    for i, (metric, key, absolute_unit, absolute) in enumerate(metrics):
        for j, (action, change, prep) in enumerate((("raise", "increase_percent", "by"),
                                                   ("reduce", "decrease_percent", "by"),
                                                   ("set", "set_absolute", "to"))):
            value, unit = (absolute, absolute_unit) if j == 2 else (3+i+j, "%")
            sid, cell = f"s{7+offset+i:02}", 501+offset+i
            minutes = (None, 12, 45)[j]
            deadline = f" within {minutes} minutes" if minutes else ""
            text = MOD_TEMPLATES[split].format(sid=sid, cell=cell, action=action, metric=metric,
                                               prep=prep, value=value, unit=unit, deadline=deadline)
            req = IntentRequest(kind="modify", target_slice_id=sid, target_cell_id=cell, metric=key,
                                value=value, change_type=change, deadline=f"PT{minutes}M" if minutes else None)
            yield Case("generated-modify", f"{split}-{i}-{j}", (text,), labelled(req), split+"-modify")


def admission_briefs():
    """Expand the frozen human-readable labels independently of the request text."""
    path = Path(__file__).with_name("evaluation") / "stage6_admission_briefs.json"
    corpus = json.loads(path.read_text(encoding="utf-8"))
    areas = {zone.name: zone.cells for zone in load_zones()}
    for record in corpus["cases"]:
        fields = dict(record["nest"])
        if "zone" in fields:
            fields["area"] = areas[fields.pop("zone")]
        nest = complete_nest(PartialNEST(**fields), default_area=scenario_area(), default_time_window=WINDOW)
        request = IntentRequest(kind="new", nest=nest, priorities=record.get("priorities", {}))
        yield Case("admission-briefs", record["id"], tuple(record["turns"]), labelled(request), corpus["family"])


def cases(split="test", full=False):
    """Amostra estratificada fixa e emparelhada. full=True inclui o censo das duas fontes."""
    if split == "admission":
        yield from admission_briefs()
        return
    if split == "dev":
        yield from generated(split)
        return
    # The pilot used seed 606. Exclude its texts before drawing the final paired sample.
    pilot, final = Random(606), Random(607)

    def select(records, n, get_text):
        if full:
            return records
        seen = {get_text(row) for row in pilot.sample(records, min(n, len(records)))}
        eligible = {}
        for row in records:
            text = get_text(row)
            if text not in seen:
                eligible.setdefault(text, row)
        return final.sample(list(eligible.values()), min(n, len(eligible)))

    for typ, group in load_orion().groupby("slice_type", sort=True):
        records = list(group.itertuples())
        for row in select(records, 5, lambda r: r.text):
            yield Case("ORION", str(row.intent_id), (row.text,), {"kind": "new", "nest.slice_type": typ}, str(typ))
    fields = ("target_slice_id", "target_cell_id", "metric", "change_type", "value", "deadline")
    for shots, group in load_caif().groupby("shots", sort=True):
        records = list(group.itertuples())
        for row in select(records, 4, lambda r: r.conversation):
            req = IntentRequest(kind="modify", **{k: getattr(row, k) for k in fields})
            expected = req.model_dump(mode="json", include={"kind", *fields})
            yield Case("CAIF", row.uid, row.conversation, expected, str(shots))
    yield from generated(split)
