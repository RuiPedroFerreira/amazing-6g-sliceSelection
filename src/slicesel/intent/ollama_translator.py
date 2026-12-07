"""Tradutor local com contexto recuperado do catálogo da PoC, saída JSON e validação."""
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from slicesel.intent.translation import DRAFT, conversation, finish
from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import load_template
from slicesel.twin.zones import resolve_area

MODEL = "qwen2.5:14b"
ENDPOINT = "http://127.0.0.1:11434/api/chat"
INSTRUCTIONS = """Extract ONE network service request from the English user turns. Use English for all output.
Respond with a sparse JSON object. Never propose a host or action A1/A2/A3.
New service, including a request to reuse coverage: {"kind":"new","nest":{"slice_type":"eMBB"}}.
Infer the service class from its application: broadband/media eMBB, massive IoT mMTC,
mission-critical low latency URLLC. Include only stated requirements. Optional nest keys:
dl_throughput_mbps, ul_throughput_mbps (per device), latency_ms, availability_pct (not reliability),
max_devices, priority (1-5), isolation (shared/logical/dedicated), time_window (start and optional
end, timezone required), area (only explicitly numbered cells; named zones resolved by caller).
Existing service change: kind modify and top-level target_slice_id (string, preserve spelling),
optional target_cell_id (integer), metric (dl_throughput_mbps, ul_throughput_mbps, latency_ms,
availability_pct, max_devices), change_type (increase_percent, decrease_percent, set_absolute),
value (5 for 5%), deadline only if stated (ISO duration). 'By 5%' is relative,
'to 99.95% availability' is absolute. Relative changes in Mbps are unsupported; return an error.
Optional top-level priorities: qos_fit, resource_cost, sla_risk, isolation, deployment_time.
Only include expressed priorities (normal/high/critical); safety-critical security means critical
isolation. If required information is absent or contradictory return {"error":"clarify"}.
Use all turns. Do not copy reference defaults or invent times, deadlines or IDs."""


def response_schema():
    """Gramática do servidor local. A rejeição explícita é uma saída válida do modelo."""
    schema = DRAFT.json_schema()
    branches = schema.pop("oneOf")
    schema.pop("discriminator", None)
    branches.append({"type": "object", "properties": {"error": {"const": "clarify"}},
                     "required": ["error"], "additionalProperties": False})
    schema["anyOf"] = branches
    return schema


def retrieved_context(text):
    """Recuperação lexical de zona e das unidades de atributos do catálogo local."""
    area = resolve_area(text)
    types = [t for t in SliceType if t.value.casefold() in text.casefold()]
    contexts = []
    if area.zone:
        contexts.append(f"Recognized zone: {area.zone}; omit numbered area.")
    for typ in types:
        template = load_template(typ)
        contexts.append(f"Catalog type: {template.slice_type.value}; availability refers to service uptime.")
    terms = {"availability_pct": r"availability|reliability",
             "dl_throughput_mbps": r"downlink|downstream|download|\bdl",
             "ul_throughput_mbps": r"uplink|upstream|upload|\bul",
             "latency_ms": r"latenc|delay",
             "max_devices": r"devices|sensors"}
    for field, pattern in terms.items():
        if re.search(pattern, text, re.I):
            contexts.append(f"{field}: {PartialNEST.model_fields[field].description}")
    return "\n".join(contexts)


def translate(text, *, now, endpoint=ENDPOINT, timeout=120):
    text = conversation(text)
    payload = {"model": MODEL, "stream": False, "format": response_schema(),
               "options": {"temperature": 0, "seed": 606},
               "messages": [{"role": "system", "content": INSTRUCTIONS + "\n" + retrieved_context(text)},
                            {"role": "user", "content": text}]}
    request = Request(endpoint, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=timeout) as response:
        message = json.load(response)["message"]["content"]
    draft = DRAFT.validate_json(message)
    return finish(draft, text, now)


def translate_with_fallback(text, *, now, endpoint=ENDPOINT):
    """Devolve o pedido e o nome do tradutor efetivamente utilizado."""
    from slicesel.intent import rules_parser

    try:
        return translate(text, now=now, endpoint=endpoint), "ollama"
    except (URLError, TimeoutError, ValueError, KeyError):
        return rules_parser.translate(text, now=now), "rules"
