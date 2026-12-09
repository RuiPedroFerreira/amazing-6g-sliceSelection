"""Shared extraction contract and grounding for English service requests."""
from collections.abc import Sequence
from datetime import datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from slicesel.intent.request import ChangeType, IntentRequest, Metric, Priorities
from slicesel.nest.schema import PartialNEST, TimeWindow
from slicesel.nest.templates import complete_nest
from slicesel.twin.zones import ResolvedArea, load_zones, resolve_area, scenario_area


class Extraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    priorities: Priorities = Priorities()


class New(Extraction):
    kind: Literal["new"]
    nest: PartialNEST


class Modify(Extraction):
    kind: Literal["modify"]
    target_slice_id: str
    target_cell_id: int | None = None
    metric: Metric
    change_type: ChangeType
    value: float
    deadline: str | None = None


DRAFT = TypeAdapter(Annotated[New | Modify, Field(discriminator="kind")])


# Token boundaries also preserve tenant keys such as Host/Sv-09.
ID_MARKER = r"(?:[ _-]+(?:is\s+)?id(?:entifier)?(?:\s+is)?)?"
SERVICE_ID = re.compile(rf"\b(?:slice|service)({ID_MARKER})[ _:#=]+([\w]+(?:[-/][\w]+)*)", re.I)
CELL_ID = re.compile(rf"\bcell{ID_MARKER}[ _:#=]+(\d+)\b", re.I)
# Normalise spoken numbers only in the identifier position. Composite tenant keys and
# numeric IDs with leading zeroes retain their spelling.
SMALL_NUMBERS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                 "fourteen fifteen sixteen seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER_WORDS = {word: i for i, word in enumerate(SMALL_NUMBERS)}
NUMBER_WORDS.update({word: 10 * i for i, word in enumerate(TENS, 2)})
SPOKEN_ID = re.compile(
    rf"(?<![\w/-])(?P<head>(?:slice|service|cell){ID_MARKER}[ _:#=]+)"
    rf"(?P<number>(?:{'|'.join(TENS)})(?:[ -](?:{'|'.join(SMALL_NUMBERS[1:10])}))?"
    rf"|{'|'.join(SMALL_NUMBERS)})(?![\w/-])", re.I)
# Cell lists. The number after "cell(s)" is always a cell. A later number is a quantity, and ends
# the list, when it is a decimal or is followed by a unit or by a device noun, possibly after one
# modifier ("20 mobile devices"). Items joined by "and" continue the list ("601 and 602 and 603");
# a comma after an "and" item closes it ("cells 601 and 602, 125 devices").
CELL_LIST_ITEM = re.compile(r"\s*(,\s*and\b|,|\band\b)?\s*(\d+(?:\.\d+)?)", re.I)
DEVICE_NOUN = (r"(?:devices?|sensors?|endpoints?|users?|cameras?|meters?|controllers?|terminals?|ues?"
               r"|vehicles?|robots?|phones?|subscribers?|machines?|tenants?)")
NOT_MODIFIERS = {"need", "needs", "require", "requires", "serve", "serves", "use", "uses", "have", "has",
                 "are", "is", "will", "must", "should", "can", "and", "or", "for", "with", "in", "at", "of",
                 "to", "on", "from", "during", "now", "only", "the"}
QUANTITY_AFTER = re.compile(
    rf"\s*(?:%|(?:[kmg]bps|[kmg]bit/s|ms|milliseconds?|seconds?|minutes?|hours?)\b"
    rf"|(?:(?P<modifier>[a-z][\w-]*)\s+)?{DEVICE_NOUN}\b)", re.I)


def _is_quantity(text, pos):
    after = QUANTITY_AFTER.match(text, pos)
    return bool(after) and (after.group("modifier") or "").lower() not in NOT_MODIFIERS


NON_IDS = {"is", "in", "within", "has", "located", "at", "of", "to", "for", "needs",
           "should", "must", "requires", "with", "and", "that", "on", "involves", "by", "can", "could", "would",
           "support", "accommodate", "handle", "serve", "host", "carry",
           "coverage", "existing coverage", "existing", "current", "unknown", "none", "n/a",
           "existing slice", "current slice", "existing service", "the slice", "it", "slice", "service", "id", "identifier"}


def explicit_scope(text):
    """Resolve literal identifiers before using inferred ones. Multiple targets need clarification."""
    def numeric_id(match):
        if re.match(r"[ -](?:hundred|thousand|million|billion)\b", text[match.end():], re.I):
            raise ValueError("Please give the target identifier in digits.")
        words = re.split("[ -]", match["number"].lower())
        return match["head"] + str(sum(NUMBER_WORDS[word] for word in words))

    text = SPOKEN_ID.sub(numeric_id, text)
    services = {token for marker, token in SERVICE_ID.findall(text) if marker or token.lower() not in NON_IDS}
    cells = {int(token) for token in CELL_ID.findall(text)}
    if len(services) > 1 or len(cells) > 1:
        raise ValueError("The request specifies more than one target service or cell")
    return next(iter(services), None), next(iter(cells), None)


def area_ids(text):
    """Literal cell list after "cell(s)"; None if the text names no cell."""
    result = []
    for head in re.finditer(r"\bcells?\s+(?:ids?\s*)?(?=\d)", text, re.I):
        cells, pos, after_and = [], head.end(), False
        while item := CELL_LIST_ITEM.match(text, pos):
            separator, number = (item.group(1) or "").lower(), item.group(2)
            joined_by_and = separator.endswith("and")
            if cells and (not separator or (after_and and not joined_by_and)):
                break
            if "." in number or (cells and _is_quantity(text, item.end())):
                break
            cells.append(int(number))
            after_and = after_and or joined_by_and
            pos = item.end()
        if not cells or re.match(r"\s*(?:[-–]|(?:to|through|or)\s+(?:cells?\s+)?\d)", text[pos:], re.I):
            raise ValueError("Clarify which cells the service should cover.")
        result.extend(cells)
    return list(dict.fromkeys(result)) or None


def _included_area(text):
    named = resolve_area(text)
    explicit = area_ids(text)
    if explicit is None:
        return named
    if not named.assumed:
        aliases = "|".join(re.escape(alias) for zone in load_zones() for alias in zone.synonyms)
        join = r"\s*,?\s*(?:and|plus)\s+(?:the\s+)?"
        if re.search(rf"(?:\d{join}(?:{aliases})\b|\b(?:{aliases}){join}cells?\b)", text, re.I):
            return ResolvedArea(tuple(sorted(set(explicit).union(named.cells))), None, False)
    return ResolvedArea(tuple(explicit), None, False)


def requested_area(text):
    """Subtract explicit exclusions from the stated coverage before filling defaults."""
    aliases = [alias for zone in load_zones() for alias in zone.synonyms]
    place = r"(?:cells?\b|" + "|".join(map(re.escape, aliases)) + r")"
    qualifier = r"(?:\s+(?:for|in|at|around|the))*\s+"
    if re.search(r"\bor" + qualifier + place, text, re.I):
        raise ValueError("Clarify which areas must be included in the service coverage.")
    parts = re.split(r"\b(?:except|excluding|outside|without|not|instead of)" + qualifier + "(?=" + place + ")",
                     text, flags=re.I)
    base = _included_area(parts[0])
    if len(parts) == 1:
        return base
    if base.assumed:
        raise ValueError("Clarify the coverage to use before excluding cells or zones.")
    excluded = set()
    for part in parts[1:]:
        if re.search(r"\b(?:but|also|include|including|add)\b[^.!?;]*?\b" + place, part, re.I):
            raise ValueError("Clarify which areas to include after the exclusion.")
        exclusion = _included_area(part)
        if exclusion.assumed:
            raise ValueError("Clarify which cells or zones to exclude.")
        excluded.update(exclusion.cells)
    remaining = tuple(c for c in base.cells if c not in excluded)
    if not remaining:
        raise ValueError("Clarify the coverage: the exclusions remove the entire area.")
    return ResolvedArea(remaining, None, False)


def conversation(text: str | Sequence[str]) -> str:
    turns = [text] if isinstance(text, str) else text
    if not turns or not all(isinstance(turn, str) and turn.strip() for turn in turns):
        raise ValueError("The request must contain at least one non-empty English turn")
    return "\n".join(turns)


def stated_isolation(text):
    """Ground explicit isolation levels, including simple exclusions."""
    positive, excluded = set(), set()
    for clause in re.split(r"[;,.!?\n]|\bbut\b", text.lower()):
        for level in re.finditer(r"\b(shared|logical|dedicated)\b", clause):
            before, after = clause[:level.start()], clause[level.end():]
            negated = (re.search(r"\b(?:not|no|never|avoid|without)(?:\s+(?:use|using|require|need|a|the))*\s*$", before)
                       or re.match(r"(?:\s+isolation)?\s+(?:is\s+)?(?:not (?:allowed|required)|forbidden)", after))
            (excluded if negated else positive).add(level.group())
    if excluded & positive or len(positive) > 1 or (excluded and not positive):
        raise ValueError("Clarify which isolation level the service requires.")
    return next(iter(positive), None)


def finish(draft: New | Modify, text: str, now: datetime) -> IntentRequest:
    if isinstance(draft, Modify):
        if re.search(r"\bby\s+\d+(?:[.,]\d+)?\s*[kmg](?:bps|bit/s)\b", text, re.I):
            raise ValueError("Specify a percentage change or a final rate in Mbps")
        fields = draft.model_dump()
        service, cell = explicit_scope(text)
        if service is None:
            # A bare tenant key can occur without the words "slice" or "service".
            target = draft.target_slice_id.strip()
            literal = re.search(rf"(?<![\w/-]){re.escape(target)}(?![\w/-])", text, re.I)
            if not target or target.isdecimal() or target.lower() in NON_IDS or literal is None:
                raise ValueError("Clarify which existing service should be modified.")
            fields["target_slice_id"] = literal.group()
        else:
            fields["target_slice_id"] = service
        fields["target_cell_id"] = cell
        return IntentRequest.model_validate(fields)
    fields = draft.nest.model_dump(exclude_none=True)
    if level := stated_isolation(text):
        fields["isolation"] = level
    area = requested_area(text)
    fields.pop("area", None)
    if not area.assumed:
        fields["area"] = area.cells
    strict = re.search(r"\b(?:must (?:start|be active)|(?:mandatory|hard|fixed) start|start exactly)\b", text, re.I)
    if fields.get("time_window"):
        fields["time_window"].pop("start_required", None)
    if strict:
        if not fields.get("time_window"):
            if not re.match(r"\s+(?:now|immediately)\b", text[strict.end():], re.I):
                raise ValueError("Clarify the mandatory start time.")
            fields["time_window"] = {"start": now}
        fields["time_window"]["start_required"] = True
    partial = PartialNEST.model_validate(fields)
    nest = complete_nest(partial, default_area=scenario_area(), default_time_window=TimeWindow(start=now))
    return IntentRequest(kind="new", nest=nest, priorities=draft.priorities)
