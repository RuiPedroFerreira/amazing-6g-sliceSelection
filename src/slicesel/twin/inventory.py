"""Estado do digital twin: slices ativos, carga de fundo e ocupação por célula.

A partilha de PRB (shared / logical / dedicated) é física, não um modelo de
previsão: o twin analítico e o estado verdadeiro usam as mesmas regras, com
capacidades e procuras diferentes.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from slicesel.nest.schema import NEST, IsolationLevel, SliceType
from slicesel.twin import config
from slicesel.twin.config import CellConfig

NOMINAL_CELL = CellConfig()


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ReservationSizing(_Model):
    """Dimensionamento de um slice: ρ_max pelo orçamento de latência; reserva = nominal × factor."""

    rho_max: float = Field(gt=0, le=1, description="Maior ρ com p90 rádio + p90 transporte ≤ latência")
    factor: float = Field(ge=1)


class ActiveSlice(_Model):
    slice_id: str = Field(min_length=1)
    nest: NEST
    sizing: ReservationSizing = Field(description="twin.reservation.sizing(nest, transport)")
    profile: float = Field(default=1.0, ge=0, description="Perfil Milan do tipo na área, no instante")
    zone: str | None = None


class BackgroundCalibration(_Model):
    """Fundo = scale × internet Milan; a célula de calibração chega a BACKGROUND_PEAK no pico."""

    scale: float = Field(gt=0)
    cell: int


class TwinState(_Model):
    """Snapshot reprodutível (JSON) do estado num instante."""

    time: AwareDatetime
    cells: tuple[int, ...] = Field(min_length=1)
    background: dict[int, float] = Field(
        description="Fração dos PRB DL ocupada pelo fundo (internet Milan); UL = DL × 10/90 em Mbps"
    )
    slices: tuple[ActiveSlice, ...] = ()
    load_level: str | None = None
    seed: int | None = None
    calibration: BackgroundCalibration | None = None

    @model_validator(mode="after")
    def _consistent(self) -> "TwinState":
        if set(self.background) != set(self.cells):
            raise ValueError("background tem de ter exatamente as células do estado")
        if any(not 0 <= u <= 1 for u in self.background.values()):
            raise ValueError("background tem de estar entre 0 e 1")
        ids = [s.slice_id for s in self.slices]
        if dup := {i for i in ids if ids.count(i) > 1}:
            raise ValueError(f"slice_id repetido: {', '.join(sorted(dup))}")
        cells = set(self.cells)
        for s in self.slices:
            if outside := set(s.nest.area) - cells:
                raise ValueError(f"{s.slice_id}: células fora do estado: {sorted(outside)}")
        return self

    def with_slice(self, new: ActiveSlice) -> "TwinState":
        return TwinState.model_validate({**dict(self), "slices": (*self.slices, new)})

    def without_slice(self, slice_id: str) -> "TwinState":
        kept = tuple(s for s in self.slices if s.slice_id != slice_id)
        return TwinState.model_validate({**dict(self), "slices": kept})

    def slices_in(self, cell: int) -> tuple[ActiveSlice, ...]:
        return tuple(s for s in self.slices if cell in s.nest.area)


Demand = tuple[float, float]  # (DL, UL) em Mbps numa célula


def nominal_per_cell(nest: NEST) -> Demand:
    """Dispositivos × débito × fator de atividade (por sentido), dividido pelas células da área."""
    a_dl, a_ul = config.ACTIVITY_FACTOR[nest.slice_type]
    k = nest.max_devices / len(nest.area)
    return nest.dl_throughput_mbps * k * a_dl, nest.ul_throughput_mbps * k * a_ul


def max_per_cell(nest: NEST) -> Demand:
    """Máximo do NEST: todos os dispositivos ao débito pedido."""
    k = nest.max_devices / len(nest.area)
    return nest.dl_throughput_mbps * k, nest.ul_throughput_mbps * k


def demand_per_cell(s: ActiveSlice, activity: float = 1.0) -> Demand:
    nominal, maximum = nominal_per_cell(s.nest), max_per_cell(s.nest)
    return tuple(min(n * s.profile * activity, m) for n, m in zip(nominal, maximum))


def reservation_per_cell(s: ActiveSlice) -> Demand:
    """Reserva (nunca modulada pelo perfil) de um slice logical/dedicated: nominal × fator do slice."""
    if s.nest.isolation is IsolationLevel.SHARED:
        return 0.0, 0.0
    return tuple(x * s.sizing.factor for x in nominal_per_cell(s.nest))


def background_mbps(u: float) -> Demand:
    """Fundo em Mbps a partir da fração u dos PRB DL: UL = DL × 10/90 (nunca a mesma fração)."""
    dl = u * NOMINAL_CELL.dl_capacity_mbps
    return dl, dl * config.BACKGROUND_UL_PER_DL


@dataclass(frozen=True)
class CellUsage:
    cell: int
    capacity_dl: float
    capacity_ul: float
    background: float
    background_dl: float
    background_ul: float
    reserved_dl: float
    reserved_ul: float
    demand_dl: dict[str, float]
    demand_ul: dict[str, float]
    free_dl: float
    free_ul: float
    mmtc_devices: float
    free_mmtc_devices: float


def _demands(state: TwinState, cell: int, demands: Mapping[str, Demand] | None) -> dict[str, Demand]:
    return {s.slice_id: (demands or {}).get(s.slice_id) or demand_per_cell(s) for s in state.slices_in(cell)}


def cell_usage(
    state: TwinState,
    cell: int,
    cell_config: CellConfig = NOMINAL_CELL,
    demands: Mapping[str, Demand] | None = None,
) -> CellUsage:
    slices = state.slices_in(cell)
    d = _demands(state, cell, demands)
    u = state.background[cell]
    bg = background_mbps(u)
    caps = (cell_config.dl_capacity_mbps, cell_config.ul_capacity_mbps)
    res = {s.slice_id: reservation_per_cell(s) for s in slices}
    reserved = [sum(r[i] for r in res.values()) for i in (0, 1)]
    used = [sum(max(res[s.slice_id][i], d[s.slice_id][i]) for s in slices) for i in (0, 1)]
    mmtc = sum(s.nest.max_devices / len(s.nest.area) for s in slices if s.nest.slice_type is SliceType.MMTC)
    return CellUsage(
        cell=cell,
        capacity_dl=caps[0],
        capacity_ul=caps[1],
        background=u,
        background_dl=bg[0],
        background_ul=bg[1],
        reserved_dl=reserved[0],
        reserved_ul=reserved[1],
        demand_dl={k: v[0] for k, v in d.items()},
        demand_ul={k: v[1] for k, v in d.items()},
        free_dl=caps[0] - bg[0] - used[0],
        free_ul=caps[1] - bg[1] - used[1],
        mmtc_devices=mmtc,
        free_mmtc_devices=config.MMTC_DEVICES_PER_CELL - mmtc,
    )


def _ratio(load: float, capacity: float) -> float:
    if load <= 0:
        return 0.0
    return load / capacity if capacity > 0 else math.inf


def utilizations(
    state: TwinState,
    cell: int,
    cell_config: CellConfig = NOMINAL_CELL,
    demands: Mapping[str, Demand] | None = None,
) -> dict[str, float]:
    """ρ de cada slice na célula: o pior dos sentidos em que o slice tem tráfego.

    dedicated: partição exclusiva = reserva.
    logical:   max(reserva, sobra do conjunto comum).
    shared:    carga comum (fundo + shared + excesso dos logical sobre a reserva)
               sobre o conjunto comum menos o que os logical usam da sua garantia.
    """
    slices = state.slices_in(cell)
    d = _demands(state, cell, demands)
    u = state.background[cell]
    result = {s.slice_id: 0.0 for s in slices}
    background = background_mbps(u)
    caps = (cell_config.dl_capacity_mbps, cell_config.ul_capacity_mbps)
    for i in (0, 1):
        res = {s.slice_id: reservation_per_cell(s)[i] for s in slices}
        iso = {s.slice_id: s.nest.isolation for s in slices}
        dem = {k: v[i] for k, v in d.items()}
        common = caps[i] - sum(res[k] for k in res if iso[k] is IsolationLevel.DEDICATED)
        bg = background[i]
        logical = [k for k in res if iso[k] is IsolationLevel.LOGICAL]
        shared = [k for k in res if iso[k] is IsolationLevel.SHARED]
        common_load = bg + sum(dem[k] for k in logical + shared)
        shared_load = bg + sum(dem[k] for k in shared) + sum(max(0.0, dem[k] - res[k]) for k in logical)
        shared_cap = common - sum(min(dem[k], res[k]) for k in logical)
        for s in slices:
            k = s.slice_id
            if nominal_per_cell(s.nest)[i] <= 0:
                continue
            if iso[k] is IsolationLevel.DEDICATED:
                rho = _ratio(dem[k], res[k])
            elif iso[k] is IsolationLevel.LOGICAL:
                rho = _ratio(dem[k], max(res[k], common - (common_load - dem[k])))
            else:
                rho = _ratio(shared_load, shared_cap)
            result[k] = max(result[k], rho)
    return result


@dataclass(frozen=True)
class SliceKPI:
    """KPIs de um slice: percentis da mistura das suas células, ponderada pelo tráfego."""

    slice_id: str
    utilization: float  # pior célula: é a que limita a capacidade
    radio_p50_ms: float
    radio_p90_ms: float
    radio_p95_ms: float
    radio_p99_ms: float
    transport_p50_ms: float
    transport_p90_ms: float
    latency_p90_ms: float  # rádio p90 + transporte p90 (majorante)
    target_latency_ms: float
    lost: bool = False  # perda total no transporte de alguma célula
    # preditor (decisão 13): P(p90 transporte da mistura > latência − p90 rádio previsto),
    # fração das réplicas Monte Carlo; None no estado verdadeiro
    p_violation: float | None = None
    per_cell_utilization: dict[int, float] = field(default_factory=dict)

    @property
    def violation(self) -> bool:
        return self.lost or not self.latency_p90_ms <= self.target_latency_ms


def traffic_weights(s: ActiveSlice, demands: Mapping[str, Demand] | None = None) -> dict[int, float]:
    """Peso de cada célula na mistura: tráfego do slice (DL + UL) na célula."""
    dl, ul = (demands or {}).get(s.slice_id) or demand_per_cell(s)
    weight = dl + ul if dl + ul > 0 else 1.0
    return {c: weight for c in s.nest.area}
