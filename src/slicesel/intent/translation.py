"""Shared extraction contract and grounding for English service requests."""
from collections.abc import Sequence
from datetime import datetime
import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from slicesel.intent.request import ChangeType, IntentRequest, Metric, Priorities
from slicesel.nest.schema import PartialNEST, TimeWindow
from slicesel.nest.templates import complete_nest
from slicesel.twin.zones import resolve_area, scenario_area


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
AREA_IDS = re.compile(r"\bcells?\s+(?:ids?\s*)?(\d+(?:\s*(?:,|and )\s*\d+)*)", re.I)
# Words that may follow a cell identifier. Any other word after a later item, such as
# "devices" or "Mbps", marks a quantity: "cells 601 and 602, 125 devices" covers two cells.
LIST_FOLLOWERS = {"and", "or", "at", "in", "of", "for", "to", "with", "within", "from", "on", "near",
                  "around", "only", "as", "are", "is", "the"}
NON_IDS = {"is", "in", "within", "has", "located", "at", "of", "to", "for", "needs",
           "should", "must", "requires", "with", "and", "that", "on", "involves", "by", "can", "could", "would",
           "support", "accommodate", "handle", "serve", "host", "carry",
           "coverage", "existing coverage", "existing", "current", "unknown", "none", "n/a",
           "existing slice", "current slice", "existing service", "the slice", "it", "slice", "service", "id", "identifier"}


def explicit_scope(text):
    """Resolve literal identifiers before using inferred ones. Multiple targets need clarification."""
    services = {token for marker, token in SERVICE_ID.findall(text) if marker or token.lower() not in NON_IDS}
    cells = {int(token) for token in CELL_ID.findall(text)}
    if len(services) > 1 or len(cells) > 1:
        raise ValueError("The request specifies more than one target service or cell")
    return next(iter(services), None), next(iter(cells), None)


def area_ids(text):
    """Literal cell list, stopping before a number that is a quantity rather than a cell."""
    if (explicit := AREA_IDS.search(text)) is None:
        return None
    cells = []
    for i, item in enumerate(re.finditer(r"\d+", explicit[1])):
        word = re.match(r"\s*([A-Za-z%]+)", text[explicit.start(1) + item.end():])
        if i and word and word[1].lower() not in LIST_FOLLOWERS:
            break
        cells.append(int(item[0]))
    return cells


def conversation(text: str | Sequence[str]) -> str:
    turns = [text] if isinstance(text, str) else text
    if not turns or not all(isinstance(turn, str) and turn.strip() for turn in turns):
        raise ValueError("The request must contain at least one non-empty English turn")
    return "\n".join(turns)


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
        if cell is not None:
            fields["target_cell_id"] = cell
        return IntentRequest.model_validate(fields)
    fields = draft.nest.model_dump(exclude_none=True)
    area = resolve_area(text)
    fields.pop("area", None)
    if explicit := area_ids(text):
        fields["area"] = explicit
    elif not area.assumed:
        fields["area"] = area.cells
    partial = PartialNEST.model_validate(fields)
    nest = complete_nest(partial, default_area=scenario_area(), default_time_window=TimeWindow(start=now))
    return IntentRequest(kind="new", nest=nest, priorities=draft.priorities)
