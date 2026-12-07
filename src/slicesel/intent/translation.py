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
SERVICE_ID = re.compile(r"\b(?:slice|service)(?:[ _-]+id)?(?:[ _:#=]+)([\w]+(?:[-/][\w]+)*)", re.I)
CELL_ID = re.compile(r"\bcell(?:[ _-]+id)?(?:[ _:#=]+)(\d+)\b", re.I)
AREA_IDS = re.compile(r"\bcells?\s+(?:ids?\s*)?(\d+(?:\s*(?:,|and )\s*\d+)*)", re.I)
NON_IDS = {"is", "in", "within", "has", "located", "at", "of", "to", "for", "needs",
           "should", "must", "requires", "with", "and", "that", "on", "involves"}


def explicit_scope(text):
    """Resolve literal identifiers before using inferred ones. Multiple targets need clarification."""
    services = {token for token in SERVICE_ID.findall(text) if token.lower() not in NON_IDS}
    cells = {int(token) for token in CELL_ID.findall(text)}
    if len(services) > 1 or len(cells) > 1:
        raise ValueError("The request specifies more than one target service or cell")
    return next(iter(services), None), next(iter(cells), None)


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
        if service is not None:
            fields["target_slice_id"] = service
        if cell is not None:
            fields["target_cell_id"] = cell
        return IntentRequest.model_validate(fields)
    fields = draft.nest.model_dump(exclude_none=True)
    area = resolve_area(text)
    fields.pop("area", None)
    if explicit := AREA_IDS.search(text):
        fields["area"] = [int(c) for c in re.findall(r"\d+", explicit[1])]
    elif not area.assumed:
        fields["area"] = area.cells
    partial = PartialNEST.model_validate(fields)
    nest = complete_nest(partial, default_area=scenario_area(), default_time_window=TimeWindow(start=now))
    return IntentRequest(kind="new", nest=nest, priorities=draft.priorities)
