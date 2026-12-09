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


def _compact_scope(text):
    """Expand numeric CAIF scopes while preserving composite service identifiers."""
    def pair(hit):
        return f"{hit[1]} {hit[2]}, {hit[3]} {hit[4]}"

    for left, right in (("cell", "slice"), ("slice", "cell")):
        text = re.sub(rf"(?<![\w/-])({left})[ -]*(\d+)\s*/\s*({right})[ -]*(\d+)(?![\w/-])",
                      pair, text, flags=re.I)
    return re.sub(r"(?<![\w/-])(cell|slice)-?(\d+)(?![\w/-])", r"\1 \2", text, flags=re.I)


def explicit_scope(text):
    """Resolve literal identifiers before using inferred ones. Multiple targets need clarification."""
    def numeric_id(match):
        if re.match(r"[ -](?:hundred|thousand|million|billion)\b", text[match.end():], re.I):
            raise ValueError("Please give the target identifier in digits.")
        words = re.split("[ -]", match["number"].lower())
        return match["head"] + str(sum(NUMBER_WORDS[word] for word in words))

    text = SPOKEN_ID.sub(numeric_id, text)
    text = _compact_scope(text)
    services = {token for marker, token in SERVICE_ID.findall(text) if marker or token.lower() not in NON_IDS}
    cells = {int(token) for token in CELL_ID.findall(text)}
    if len(services) > 1 or len(cells) > 1:
        raise ValueError("The request specifies more than one target service or cell")
    return next(iter(services), None), next(iter(cells), None)


CELL_HEAD = re.compile(r"\bcells?\s+(?:ids?\s*)?(?=\d)", re.I)
ZONE_NAMES = {alias: zone for zone in load_zones() for alias in zone.synonyms}
ZONE_TERM = "|".join(re.escape(s) for s in sorted(ZONE_NAMES, key=len, reverse=True))
PLACE = re.compile(rf"(?<![\w-])(?:{CELL_HEAD.pattern}|(?P<zone>{ZONE_TERM})(?![\w-]))", re.I)
AREA_JOIN = re.compile(r"\s*(?:,\s*(?:(?:and|plus)\s+)?|(?:and|plus|as well as|along with|together with|in addition to)\s+)"
                      r"(?:also\s+)?(?:the\s+)?", re.I)


def _cell_items(text, pos):
    cells, after_and = [], False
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
    return cells, pos


def area_ids(text):
    """Literal cell lists; None if the text names no numbered cell."""
    return list(dict.fromkeys(c for head in CELL_HEAD.finditer(text) for c in _cell_items(text, head.end())[0])) or None


def _place_list(text, first):
    """Collect only places connected to the first one by a list separator."""
    cells = []
    numbered = False
    place = first
    while place:
        if place["zone"]:
            cells.extend(ZONE_NAMES[place["zone"].lower()].cells)
            end = place.end()
        else:
            ids, end = _cell_items(text, place.end())
            cells.extend(ids)
            numbered = True
        join = AREA_JOIN.match(text, end)
        place = PLACE.match(text, join.end()) if join else None
    return cells, numbered, end


def _included_area(text):
    named = resolve_area(text)
    if named.assumed:
        ids = area_ids(text)
        return ResolvedArea(tuple(ids), None, False) if ids else named
    if not CELL_HEAD.search(text):
        return named
    cells = []
    pos = 0
    while first := PLACE.search(text, pos):
        group, numbered, pos = _place_list(text, first)
        if numbered:
            cells.extend(group)
    return ResolvedArea(tuple(dict.fromkeys(cells)), None, False)


def requested_area(text):
    """Subtract explicit exclusions from the stated coverage before filling defaults."""
    text = _compact_scope(text)
    place = rf"(?:cells?\b|(?:{ZONE_TERM})\b)"
    qualifier = r"(?:\s+(?:for|in|at|around|the))*\s+"
    if re.search(r"\bor" + qualifier + place, text, re.I):
        raise ValueError("Clarify which areas must be included in the service coverage.")
    parts = re.split(r"\b(?:except|exclude|excluding|outside|without|not|instead of)" + qualifier + "(?=" + place + ")",
                     text, flags=re.I)
    base = _included_area(parts[0])
    if len(parts) == 1:
        return base
    included = set() if base.assumed else set(base.cells)
    excluded = set()
    for part in parts[1:]:
        first = PLACE.match(part)
        if first is None:
            raise ValueError("Clarify which cells or zones to exclude.")
        removed, _, end = _place_list(part, first)
        excluded.update(removed)
        # Later narrative mentions are context. An explicit coverage instruction opens a new list.
        for clause in re.split(r"[;.!?\n]|\b(?:but|and)\s+(?=(?:also\s+)?(?:cover|include|add)\b)",
                               part[end:], flags=re.I):
            if re.match(r"\s*(?:please\s+)?(?:also\s+)?(?:cover|include|add|extend coverage to|provide coverage in)\b",
                        clause, re.I):
                extra = _included_area(clause)
                if extra.assumed or excluded.intersection(extra.cells):
                    raise ValueError("Clarify which areas to include after the exclusion.")
                included.update(extra.cells)
    if not included:
        raise ValueError("Clarify the coverage to use before excluding cells or zones.")
    remaining = tuple(sorted(included - excluded))
    if not remaining:
        raise ValueError("Clarify the coverage: the exclusions remove the entire area.")
    return ResolvedArea(remaining, None, False)


def conversation(text: str | Sequence[str]) -> str:
    turns = [text] if isinstance(text, str) else text
    if not turns or not all(isinstance(turn, str) and turn.strip() for turn in turns):
        raise ValueError("The request must contain at least one non-empty English turn")
    return "\n".join(turns)


# The noun an isolation level qualifies ("dedicated slice", "shared resources").
RESOURCE = r"(?:\s+(?:isolation|slices?|network|infrastructure|resources?|capacity|spectrum|partition)\b)"


def stated_isolation(text, inferred=None):
    """Separate an isolation requirement from a forbidden, waived or descriptive level."""
    positive, excluded, waived = set(), set(), set()
    text = text.lower().replace("’", "'")
    text = re.sub(r"\b(do|does|is|are)n't\b", r"\1 not", text)
    for clause in re.split(r"[;,.!?\n]|\bbut\b", text):
        for level in re.finditer(r"\b(shared|logical|dedicated)\b", clause):
            before, after = clause[:level.start()], clause[level.end():]
            value = level.group()
            # A level can qualify a network resource or answer a question about isolation.
            resource = re.match(RESOURCE, after)
            predicate = re.search(r"\b(?:isolation|slice|network)\s+(?:(?:level|must|should|can|not|be|is|of)\s+)*$", before)
            standalone = not after.strip() or re.match(r"\s+(?:is|only|please)\b", after)
            if (value == "dedicated" and re.match(r"\s+to\b", after)) or not (resource or predicate or standalone):
                waived.add(value)
            elif (re.search(r"\b(?:no need for|(?:do|does) not (?:need|require))\s+(?:an?\s+)?$", before)
                  or re.match(rf"{RESOURCE}?\s+(?:(?:is|are)\s+)?(?:not required|not needed|optional)\b", after)):
                waived.add(value)
            elif (re.search(r"\b(?:not|no|never|avoid|without)(?:\s+(?:be|use|using|allow|a|the))*\s*$", before)
                  or re.match(rf"{RESOURCE}?\s+(?:(?:is|are)\s+)?(?:not allowed|forbidden)\b", after)):
                excluded.add(value)
            else:
                positive.add(value)
    if excluded & positive or len(positive) > 1 or (excluded and not positive):
        raise ValueError("Clarify which isolation level the service requires.")
    return next(iter(positive), None if inferred in waived else inferred)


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
    if level := stated_isolation(text, fields.pop("isolation", None)):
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
