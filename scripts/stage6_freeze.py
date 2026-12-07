"""Validate independently labelled English requests offline and print the corpus fingerprint."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from slicesel.intent.request import IntentRequest
from slicesel.intent.translation import Modify, New
from slicesel.nest.templates import complete_nest
from slicesel.twin.zones import load_zones, scenario_area
from stage6_cases import WINDOW

Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]


class NewLabel(New):
    zone: Text | None = None


class Clarification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["clarify"]
    reason: Text


class LabelledCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Text
    turns: list[Text] = Field(min_length=1)
    expected: NewLabel | Modify | Clarification = Field(discriminator="kind")


class Corpus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cases: list[LabelledCase] = Field(min_length=1)


def reference(label: NewLabel | Modify | Clarification) -> IntentRequest | Clarification:
    if isinstance(label, Clarification):
        return label
    if isinstance(label, Modify):
        return IntentRequest.model_validate(label.model_dump())
    partial = label.nest
    if label.zone is not None:
        zones = {zone.name: zone for zone in load_zones()}
        if label.zone not in zones or partial.area is not None:
            raise ValueError("Specify one catalogue zone or an explicit cell list.")
        partial = partial.model_copy(update={"area": zones[label.zone].cells})
    nest = complete_nest(partial, default_area=scenario_area(), default_time_window=WINDOW)
    return IntentRequest(kind="new", nest=nest, priorities=label.priorities)


def fingerprint(data: bytes) -> tuple[str, Counter]:
    corpus = Corpus.model_validate_json(data)
    ids = set()
    counts = Counter()
    for case in corpus.cases:
        if case.id in ids:
            raise ValueError("Each case needs a unique ID.")
        ids.add(case.id)
        reference(case.expected)
        counts[case.expected.kind] += 1
    return sha256(data).hexdigest(), counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    try:
        digest, counts = fingerprint(args.corpus.read_bytes())
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False):
            print(".".join(map(str, error["loc"])), error["msg"])
        parser.exit(1)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"SHA-256 {digest}")
    print(" ".join(f"{kind}={counts[kind]}" for kind in ("new", "modify", "clarify")))
