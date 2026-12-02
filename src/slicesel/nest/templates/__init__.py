"""NESTs de referência (JSON) e preenchimento dos campos que o intent não indica."""

import math
from collections.abc import Sequence
from functools import cache
from importlib.resources import files
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from slicesel.nest.schema import (
    NEST,
    Assumption,
    Availability,
    IsolationLevel,
    Latency,
    MaxDevices,
    PartialNEST,
    Priority,
    SliceType,
    Throughput,
    TimeWindow,
)

DEFAULT_AREA_SOURCE = "pressuposto PoC: área por omissão do contexto"
DEFAULT_TIME_WINDOW_SOURCE = "pressuposto PoC: janela temporal por omissão do contexto"

T = TypeVar("T")


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Sourced(_Model, Generic[T]):
    """Valor de referência e a sua origem."""

    value: T
    source: str


class DeviceDensity(_Model):
    """N.º de dispositivos por célula (densidade × área da célula) × n.º de células."""

    per_km2: float = Field(gt=0)
    cell_area_km2: float = Field(gt=0)
    source: str

    def devices(self, n_cells: int) -> int:
        per_cell = math.floor(self.per_km2 * self.cell_area_km2 + 0.5)
        return per_cell * n_cells


class ReferenceNEST(_Model):
    slice_type: SliceType
    dl_throughput_mbps: Sourced[Throughput]
    ul_throughput_mbps: Sourced[Throughput]
    latency_ms: Sourced[Latency]
    availability_pct: Sourced[Availability]
    max_devices: Sourced[MaxDevices] | DeviceDensity
    isolation: Sourced[IsolationLevel]
    priority: Sourced[Priority]


@cache
def load_template(slice_type: SliceType) -> ReferenceNEST:
    path = files(__name__) / f"{slice_type.value.lower()}.json"
    return ReferenceNEST.model_validate_json(path.read_text(encoding="utf-8"))


def complete_nest(
    partial: PartialNEST,
    *,
    default_area: Sequence[int] | None = None,
    default_time_window: TimeWindow | None = None,
) -> NEST:
    """Completa um pedido parcial, registando em ``assumed`` o que foi assumido.

    A área e a janela temporal não pertencem ao NEST de referência: se o intent
    não as indicar, quem chama tem de as dar.
    """
    template = load_template(partial.slice_type)
    context = {
        "area": (default_area, DEFAULT_AREA_SOURCE),
        "time_window": (default_time_window, DEFAULT_TIME_WINDOW_SOURCE),
    }
    values: dict[str, object] = {}
    assumed: list[Assumption] = []

    # A área é resolvida primeiro: o n.º de dispositivos pode depender dela.
    area = partial.area if partial.area is not None else default_area
    if area is None:
        raise ValueError("falta area: o intent não a indica e não há valor por omissão")

    for name in PartialNEST.model_fields:
        value = getattr(partial, name)
        if value is None:
            if name in context:
                value, source = context[name]
                if value is None:
                    raise ValueError(f"falta {name}: o intent não o indica e não há valor por omissão")
            else:
                reference = getattr(template, name)
                if isinstance(reference, DeviceDensity):
                    value = reference.devices(len(area))
                else:
                    value = reference.value
                source = reference.source
            assumed.append(Assumption(field=name, source=source))
        values[name] = value

    return NEST(**values, assumed=tuple(assumed))
