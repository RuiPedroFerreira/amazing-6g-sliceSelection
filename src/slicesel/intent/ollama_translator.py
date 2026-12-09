"""Tradutor local com contexto recuperado do catálogo da PoC, saída JSON e validação."""
import json
import re
from typing import Literal
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict

from slicesel.intent import rules_parser
from slicesel.intent.translation import DRAFT, Modify, New, conversation, finish, requested_area
from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import load_template

MODEL = "qwen2.5:14b"
ENDPOINT = "http://127.0.0.1:11434/api/chat"
ROUTING = """Classify the service owner's request from all English user turns.
new: deliver a service for a workload or tenant with stated requirements. Asking if existing
coverage, capacity or even a named host could serve it is a placement question.
modify: change a setting of a particular existing service. The user must identify that
service and request a change, possibly across turns. An absolute SLA for a new workload
alone is not a change. A request to change a named service to accommodate new users is modify.
clarify: an intended change lacks its target, metric or desired value, the turns conflict, or the
requested outcome is unclear. Never infer a change merely from the word 'existing'."""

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
For both new and modify, put each expressed decision preference in the top-level "priorities"
object beside "kind". Use keys qos_fit, resource_cost, sla_risk, isolation or deployment_time,
and values normal, high or critical. Omit unexpressed preferences.
"Deployment time is high priority" gives "priorities":{"deployment_time":"high"}.
"Isolation is critical" gives "priorities":{"isolation":"critical"}.
Safety-critical security expresses critical isolation preference. Include nest.isolation only for
an explicitly requested level (shared, logical or dedicated). Include nest.priority only for an
explicit numeric service priority. If required information is absent or contradictory return
{"error":"clarify"}.
Use all turns. Do not copy reference defaults or invent times, deadlines or IDs."""


def _extraction_schema(model):
    schema = model.json_schema() if model is DRAFT else model.model_json_schema()
    # The caller grounds mandatory starts from the original text.
    if "TimeWindow" in schema.get("$defs", {}):
        del schema["$defs"]["TimeWindow"]["properties"]["start_required"]
    return schema


def response_schema():
    """Gramática do servidor local. A rejeição explícita é uma saída válida do modelo."""
    schema = _extraction_schema(DRAFT)
    branches = schema.pop("oneOf")
    schema.pop("discriminator", None)
    branches.append({"type": "object", "properties": {"error": {"const": "clarify"}},
                     "required": ["error"], "additionalProperties": False})
    schema["anyOf"] = branches
    return schema


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["new", "modify", "clarify"]


def retrieved_context(text):
    """Recuperação lexical de zona e das unidades de atributos do catálogo local."""
    area = requested_area(text)
    types = [t for t in SliceType if t.value.casefold() in text.casefold()]
    contexts = []
    if area.zone:
        contexts.append(f"Recognized zone: {area.zone}; omit numbered area.")
    elif not area.assumed:
        contexts.append(f"Requested coverage resolved to {len(area.cells)} cells after applying inclusions and exclusions. "
                        "The caller supplies the numbered area. Omit area from the extracted NEST.")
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
    preferences = rules_parser.priorities(text.lower())
    if preferences:
        contexts.append("Decision preferences expressed in this request: " + json.dumps(preferences)
                        + ". Include these under top-level priorities.")
        if "isolation" in preferences:
            contexts.append("Extract the isolation level from a separate requirement. If the only "
                            "isolation statement gives its importance, omit isolation from nest.")
    return "\n".join(contexts)


def _chat(text, instructions, schema, endpoint, timeout):
    payload = {"model": MODEL, "stream": False, "format": schema,
               "options": {"temperature": 0, "seed": 606},
               "messages": [{"role": "system", "content": instructions},
                            {"role": "user", "content": text}]}
    request = Request(endpoint, data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    with urlopen(request, timeout=timeout) as response:
        return json.load(response)["message"]["content"]


# Evaluation hook: when a list, every model call appends its schema title and raw response.
TRANSCRIPT = None


def _call(chat, text, instructions, schema, endpoint, timeout):
    content = chat(text, instructions, schema, endpoint, timeout)
    if TRANSCRIPT is not None:
        TRANSCRIPT.append({"schema": schema.get("title", "draft"), "content": content})
    return content


def _route(text, endpoint, timeout, chat):
    content = _call(chat, text, ROUTING, Route.model_json_schema(), endpoint, timeout)
    return Route.model_validate_json(content).kind


def _extract(kind, text, now, endpoint, timeout, fallback, chat):
    expected = New if kind == "new" else Modify
    instructions = INSTRUCTIONS + "\n" + retrieved_context(text)
    content = _call(chat, text, instructions, response_schema(), endpoint, timeout)
    if json.loads(content) == {"error": "clarify"}:
        raise ValueError("Clarify the requirements for this service request.")
    draft = DRAFT.validate_json(content)
    if not isinstance(draft, expected):
        try:
            literal = rules_parser.translate(text, now=now)
        except ValueError:
            literal = None
        if isinstance(draft, Modify) and literal is not None and literal.kind == "modify":
            # A named target and matching metric, operation and quantity corroborate a concrete change.
            candidate = finish(draft, text, now)
            change = ("target_slice_id", "target_cell_id", "metric", "change_type", "value")
            if all(getattr(candidate, field) == getattr(literal, field) for field in change):
                return candidate, "ollama"
            raise ValueError("Clarify the target, metric and value of the requested modification.")
        # The model's own scoped re-extraction comes first, also in automatic mode: the rules are
        # weaker at reading requirements. Rules remain the fallback if the re-extraction fails.
        # Re-extract the original turns. Values from the opposite branch describe a different operation.
        instructions += (
            f"\nThe service owner's requested outcome has been classified as {kind}. "
            "Extract only the explicit fields for that outcome. Use the exact property names below.\n"
        )
        schema = _extraction_schema(expected)
        instructions += json.dumps(schema["properties"])
        if kind == "new":
            instructions += "\nNEST fields: " + ", ".join(PartialNEST.model_fields)
        content = _call(chat, text, instructions, schema, endpoint, timeout)
        draft = expected.model_validate_json(content)
    return finish(draft, text, now), "ollama"


def _translate(text, now, endpoint, timeout, fallback, chat=None, engine="ollama"):
    """Shared routing and extraction. ``chat`` sends one prompt to a model; Ollama by default."""
    chat = chat or _chat
    text = conversation(text)
    kind = None
    try:
        kind = _route(text, endpoint, timeout, chat)
        if kind != "clarify":
            request, used = _extract(kind, text, now, endpoint, timeout, fallback, chat)
            return request, engine if used == "ollama" else used
    except (OSError, ValueError, KeyError):  # OSError covers URLError, timeouts and an unavailable API
        if not fallback:
            raise
        request = rules_parser.translate(text, now=now)
        if kind is not None and request.kind != kind:
            raise ValueError("The translators disagree about the request. Clarify the intended service or change.")
        return request, "rules"
    raise ValueError("Clarify the requested service or the target and desired change.")


def translate(text, *, now, endpoint=ENDPOINT, timeout=120, chat=None, engine="ollama"):
    request, _ = _translate(text, now, endpoint, timeout, fallback=False, chat=chat, engine=engine)
    return request


def translate_with_fallback(text, *, now, endpoint=ENDPOINT, chat=None, engine="ollama"):
    """Use rules only on transport or extraction failure, preserving any established request kind."""
    return _translate(text, now, endpoint, 120, fallback=True, chat=chat, engine=engine)
