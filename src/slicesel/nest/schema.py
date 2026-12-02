"""NEST: subconjunto do GSMA NG.116 v10 usado nesta PoC.

``PartialNEST`` é o que um intent diz; ``NEST`` é o pedido completo, com o
registo dos campos que foram assumidos (ver ``slicesel.nest.templates``).

Os limites do CAMARA Network Slice Booking (ex.: 20 dispositivos) não são
herdados: são tratados na atuação.
"""

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

_ISO_8601_START = re.compile(r"^\d{4}-\d{2}-\d{2}T")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class SliceType(StrEnum):
    EMBB = "eMBB"
    URLLC = "URLLC"
    MMTC = "mMTC"


class IsolationLevel(StrEnum):
    """Escala própria e ordenada: shared < logical < dedicated.

    Pressuposto da PoC: na NG.116 v10 o atributo "Isolation level" (§3.4.9)
    está por definir (FFS).
    """

    SHARED = "shared"
    LOGICAL = "logical"
    DEDICATED = "dedicated"

    @property
    def rank(self) -> int:
        return list(IsolationLevel).index(self)

    # Sem isto, a comparação herdada de str seria alfabética.
    def _other_rank(self, other: object) -> int:
        if not isinstance(other, IsolationLevel):
            raise TypeError(f"não é possível comparar IsolationLevel com {type(other).__name__}")
        return other.rank

    def __lt__(self, other: object) -> bool:
        return self.rank < self._other_rank(other)

    def __le__(self, other: object) -> bool:
        return self.rank <= self._other_rank(other)

    def __gt__(self, other: object) -> bool:
        return self.rank > self._other_rank(other)

    def __ge__(self, other: object) -> bool:
        return self.rank >= self._other_rank(other)


class TimeWindow(_Model):
    """Janela temporal em ISO 8601 com fuso; sem ``end``, não tem fim."""

    start: AwareDatetime
    end: AwareDatetime | None = None

    @field_validator("start", "end", mode="before")
    @classmethod
    def _only_iso_8601(cls, value: object) -> object:
        if value is None or isinstance(value, datetime):
            return value
        if isinstance(value, str) and _ISO_8601_START.match(value):
            return value
        raise ValueError("a data tem de estar em ISO 8601, com fuso")

    @model_validator(mode="after")
    def _end_after_start(self) -> "TimeWindow":
        if self.end is not None and self.end <= self.start:
            raise ValueError("o fim da janela tem de ser posterior ao início")
        return self


def _unique(cells: tuple[int, ...]) -> tuple[int, ...]:
    if len(set(cells)) != len(cells):
        raise ValueError("há IDs de células repetidos")
    return cells


Throughput = Annotated[float, Field(ge=0, description="Mbps por dispositivo")]
Latency = Annotated[
    float,
    Field(
        gt=0,
        description=(
            "Latência alvo em ms. Na NG.116 divide-se em PDB do 5QI (UE→UPF, §3.4.26) "
            "e latência UPF→servidor (§3.4.36)"
        ),
    ),
]
Availability = Annotated[float, Field(gt=0, le=100, description="Disponibilidade em % (NG.116 §3.4.1)")]
MaxDevices = Annotated[int, Field(ge=1, description="N.º máximo de dispositivos")]
Area = Annotated[
    tuple[Annotated[int, Field(ge=1)], ...],
    Field(min_length=1, description="IDs das células do digital twin (ex.: quadrículas de Milan)"),
    AfterValidator(_unique),
]
Priority = Annotated[int, Field(ge=1, le=5, description="1 a 5; 5 é a mais alta")]


class Assumption(_Model):
    """Campo que o intent não indicava, com a origem do valor assumido."""

    field: str
    source: str


class PartialNEST(_Model):
    """O que um intent indica; só o tipo de slice é obrigatório."""

    slice_type: SliceType
    dl_throughput_mbps: Throughput | None = None
    ul_throughput_mbps: Throughput | None = None
    latency_ms: Latency | None = None
    availability_pct: Availability | None = None
    max_devices: MaxDevices | None = None
    area: Area | None = None
    time_window: TimeWindow | None = None
    isolation: IsolationLevel | None = None
    priority: Priority | None = None


class NEST(_Model):
    """Requisitos completos de um slice."""

    slice_type: SliceType
    dl_throughput_mbps: Throughput
    ul_throughput_mbps: Throughput
    latency_ms: Latency
    availability_pct: Availability
    max_devices: MaxDevices
    area: Area
    time_window: TimeWindow
    isolation: IsolationLevel
    priority: Priority
    assumed: tuple[Assumption, ...] = ()
