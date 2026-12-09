"""Estado do digital twin: slices ativos, carga de fundo e ocupação por célula.

A partilha de PRB (shared / logical / dedicated) é física, não um modelo de
previsão: o twin analítico e o estado verdadeiro usam as mesmas regras, com
capacidades e procuras diferentes.

Inquilinos (decisão 1 da etapa 4): um slice pode servir, além do seu próprio
serviço (o seu NEST), serviços de outros pedidos (``Tenant``). A procura do
slice é a própria mais a dos inquilinos, cada um espalhado pelas **suas**
células e com o fator de atividade do **seu** tipo. Um inquilino com
``reserved=False`` (A1) não entra na reserva do slice; com ``reserved=True``
(A2) entra. O limite de ocupação numa célula é o menor ρ_max dos serviços que a
usam. Com ``tenants=()`` tudo fica como na etapa 3.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from slicesel.nest.schema import NEST, IsolationLevel, SliceType
from slicesel.twin import config
from slicesel.twin.config import CellConfig

NOMINAL_CELL = CellConfig()

# tolerância numérica comum à admissão e a SliceKPI.violation (revisão externa, ponto 1):
# o orçamento aditivo e a comparação do KPI usam a mesma fronteira numérica
NUMERIC_TOL = 1e-9


def exceeds(value: float, limit: float) -> bool:
    """value > limit, com a tolerância numérica relativa comum (NUMERIC_TOL)."""
    return value > limit + NUMERIC_TOL * max(1.0, abs(limit))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


Rho = Annotated[float, Field(gt=0, le=1)]
Factor = Annotated[float, Field(ge=1)]


class ReservationSizing(_Model):
    """Dimensionamento de um slice por sentido (DL, UL), etapa 3.1.

    ρ_max: maior ρ com p90 rádio + p90 transporte ≤ latência; reserva = nominal × factor.
    """

    rho_max: tuple[Rho, Rho] = Field(description="(DL, UL)")
    factor: tuple[Factor, Factor] = Field(description="(DL, UL)")

    @classmethod
    def symmetric(cls, rho_max: float, factor: float | None = None) -> "ReservationSizing":
        return cls(rho_max=(rho_max, rho_max), factor=(factor or 1 / rho_max,) * 2)


class Tenant(_Model):
    """Serviço de outro pedido servido por um slice existente (A1/A2 da etapa 4)."""

    tenant_id: str = Field(min_length=1, pattern=r"^[^/]+$")
    nest: NEST
    sizing: ReservationSizing = Field(description="reservation.sizing do NEST do serviço (o seu ρ_max)")
    profile: float = Field(default=1.0, ge=0, description="Perfil Milan do tipo do serviço, no instante")
    reserved: bool = Field(default=False, description="A reserva do slice cobre-o (A2) ou não (A1)")


@dataclass(frozen=True)
class Service:
    """Um serviço servido por um slice: o próprio (o NEST do slice) ou um inquilino."""

    service_id: str  # slice_id, ou slice_id/tenant_id
    nest: NEST
    sizing: ReservationSizing
    profile: float
    reserved: bool


class ActiveSlice(_Model):
    slice_id: str = Field(min_length=1, pattern=r"^[^/]+$")
    nest: NEST
    sizing: ReservationSizing = Field(description="twin.reservation.sizing(nest, transport)")
    profile: float = Field(default=1.0, ge=0, description="Perfil Milan do tipo na área, no instante")
    zone: str | None = None
    tenants: tuple[Tenant, ...] = ()

    @model_validator(mode="after")
    def _unique_tenants(self) -> "ActiveSlice":
        ids = [t.tenant_id for t in self.tenants]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.slice_id}: tenant_id repetido")
        return self

    @property
    def services(self) -> tuple[Service, ...]:
        own = Service(self.slice_id, self.nest, self.sizing, self.profile, True)
        return (own, *(Service(f"{self.slice_id}/{t.tenant_id}", t.nest, t.sizing, t.profile, t.reserved)
                       for t in self.tenants))

    @property
    def footprint(self) -> tuple[int, ...]:
        """Células onde o slice tem tráfego: a sua área e as dos inquilinos (pela ordem)."""
        cells = dict.fromkeys(self.nest.area)
        for t in self.tenants:
            cells.update(dict.fromkeys(t.nest.area))
        return tuple(cells)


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
        # slices e inquilinos partilham o espaço de nomes dos serviços (revisão externa, pontos 1 e 7):
        # um serviço encontra-se pelo id quer seja slice quer seja inquilino
        ids = [s.slice_id for s in self.slices] + [t.tenant_id for s in self.slices for t in s.tenants]
        if dup := {i for i in ids if ids.count(i) > 1}:
            raise ValueError(f"id de serviço repetido (slice ou inquilino): {', '.join(sorted(dup))}")
        cells = set(self.cells)
        for s in self.slices:
            if outside := set(s.footprint) - cells:
                raise ValueError(f"{s.slice_id}: células fora do estado: {sorted(outside)}")
        return self

    def at(self, instant, *, keep_scheduled=False) -> "TwinState":
        """Project the ledger at an instant. Retain future bookings only in a continuing ledger."""
        def included(service):
            window = service.nest.time_window
            return (window.end is None or instant < window.end) and (keep_scheduled or window.start <= instant)

        hosts = []
        for host in self.slices:
            tenants = tuple(t for t in host.tenants if included(t))
            if included(host):
                hosts.append(host if len(tenants) == len(host.tenants) else host.model_copy(update={"tenants": tenants}))
            elif tenants:
                raise ValueError(f"{host.slice_id}: janela de inquilino fora da janela do anfitrião")
        if instant == self.time and len(hosts) == len(self.slices) and all(a is b for a, b in zip(hosts, self.slices)):
            return self
        return self.model_copy(update={"time": instant, "slices": tuple(hosts)})

    def transitions(self):
        """Future instants where the set of active contracts can change."""
        return {stamp for host in self.slices for service in host.services
                for stamp in (service.nest.time_window.start, service.nest.time_window.end)
                if stamp is not None and stamp > self.time}

    def with_slice(self, new: ActiveSlice) -> "TwinState":
        return TwinState.model_validate({**dict(self), "slices": (*self.slices, new)})

    def without_slice(self, slice_id: str) -> "TwinState":
        kept = tuple(s for s in self.slices if s.slice_id != slice_id)
        return TwinState.model_validate({**dict(self), "slices": kept})

    def replacing(self, new: ActiveSlice) -> "TwinState":
        """O mesmo estado com o slice ``new.slice_id`` substituído por ``new`` (na mesma posição)."""
        if new.slice_id not in {s.slice_id for s in self.slices}:
            raise KeyError(new.slice_id)
        slices = tuple(new if s.slice_id == new.slice_id else s for s in self.slices)
        return TwinState.model_validate({**dict(self), "slices": slices})

    def slice(self, slice_id: str) -> ActiveSlice:
        for s in self.slices:
            if s.slice_id == slice_id:
                return s
        raise KeyError(slice_id)

    def locate_service(self, name: str) -> tuple[ActiveSlice, Tenant | None]:
        """Resolve o id estável do serviço ou a sua chave de KPI no anfitrião atual."""
        for host in self.slices:
            if name == host.slice_id:
                return host, None
            for tenant in host.tenants:
                if name in (tenant.tenant_id, f"{host.slice_id}/{tenant.tenant_id}"):
                    return host, tenant
        raise KeyError(name)

    @property
    def service_names(self) -> frozenset[str]:
        """Ids de todos os serviços: slice_id dos slices e tenant_id dos inquilinos."""
        return frozenset([s.slice_id for s in self.slices] + [t.tenant_id for s in self.slices for t in s.tenants])

    def fresh_id(self, prefix: str = "req") -> str:
        """``prefix``, ou ``prefix-2``, ``prefix-3``…: o primeiro id de serviço livre."""
        used, n, name = self.service_names, 1, prefix
        while name in used:
            n += 1
            name = f"{prefix}-{n}"
        return name

    def slices_in(self, cell: int) -> tuple[ActiveSlice, ...]:
        return tuple(s for s in self.slices if cell in s.footprint)


Demand = tuple[float, float]  # (DL, UL) em Mbps numa célula
SliceDemand = dict[int, Demand]  # célula → procura do slice (todos os seus serviços)


def nominal_per_cell(nest: NEST) -> Demand:
    """Dispositivos × débito × fator de atividade (por sentido), dividido pelas células da área."""
    a_dl, a_ul = config.ACTIVITY_FACTOR[nest.slice_type]
    k = nest.max_devices / len(nest.area)
    return nest.dl_throughput_mbps * k * a_dl, nest.ul_throughput_mbps * k * a_ul


def traffic_directions(nest: NEST) -> tuple[int, ...]:
    """Sentidos (0 = DL, 1 = UL) em que o serviço tem tráfego nominal; DL se não tiver nenhum.

    Só estes sentidos entram no dimensionamento, na admissão e no atraso (revisão
    externa, ponto 1): um serviço só DL não é rejeitado pelo F do UL.
    """
    nominal = nominal_per_cell(nest)
    return tuple(i for i in (0, 1) if nominal[i] > 0) or (0,)


def max_per_cell(nest: NEST) -> Demand:
    """Máximo do NEST: todos os dispositivos ao débito pedido."""
    k = nest.max_devices / len(nest.area)
    return nest.dl_throughput_mbps * k, nest.ul_throughput_mbps * k


def service_demand(nest: NEST, profile: float, activity: float = 1.0) -> Demand:
    """Procura de um serviço por célula da sua área: nominal × perfil × atividade, até ao máximo do NEST."""
    nominal, maximum = nominal_per_cell(nest), max_per_cell(nest)
    return tuple(min(n * profile * activity, m) for n, m in zip(nominal, maximum))


def demand_per_cell(s: ActiveSlice, activity: float = 1.0) -> Demand:
    """Procura do serviço próprio do slice (sem inquilinos) por célula da sua área."""
    return service_demand(s.nest, s.profile, activity)


def _add(total: SliceDemand, cells, d: Demand) -> None:
    for c in cells:
        prev = total.get(c)
        total[c] = d if prev is None else (prev[0] + d[0], prev[1] + d[1])


def slice_demand(s: ActiveSlice, activity: Mapping[str, float] | None = None) -> SliceDemand:
    """Procura do slice por célula: a própria mais a dos inquilinos, cada um nas suas células.

    ``activity``: atividade sorteada por serviço (``Service.service_id``); 1 se faltar.
    """
    total: SliceDemand = {}
    for sv in s.services:
        _add(total, sv.nest.area, service_demand(sv.nest, sv.profile, (activity or {}).get(sv.service_id, 1.0)))
    return total


def slice_nominal(s: ActiveSlice) -> SliceDemand:
    """Procura nominal (perfil 1, sem atividade) do slice por célula, com os inquilinos."""
    total: SliceDemand = {}
    for sv in s.services:
        _add(total, sv.nest.area, nominal_per_cell(sv.nest))
    return total


def reservation_per_cell(s: ActiveSlice, cell: int) -> Demand:
    """Reserva (nunca modulada pelo perfil) de um slice logical/dedicated numa célula.

    Em cada sentido, multiplicar a soma das procuras nominais pelo maior fator
    dos serviços cobertos que oferecem tráfego nessa célula. A reserva dedicada
    cobre pelo menos o maior débito por dispositivo desses serviços em cada sentido.
    """
    if s.nest.isolation is IsolationLevel.SHARED:
        return 0.0, 0.0
    services = [sv for sv in s.services if sv.reserved and cell in sv.nest.area]
    demand = [nominal_per_cell(sv.nest) for sv in services]
    reserved = tuple(
        sum(d[i] for d in demand) * max((sv.sizing.factor[i] for sv, d in zip(services, demand) if d[i] > 0),
                                         default=1.0)
        for i in (0, 1))
    if s.nest.isolation is IsolationLevel.DEDICATED:
        # A dedicated partition cannot borrow unused capacity outside it.
        peak_dl = max((sv.nest.dl_throughput_mbps for sv in services), default=0.0)
        peak_ul = max((sv.nest.ul_throughput_mbps for sv in services), default=0.0)
        return max(reserved[0], peak_dl), max(reserved[1], peak_ul)
    return reserved


def rho_limit(s: ActiveSlice, cell: int) -> tuple[float, float]:
    """Maior ρ admissível do slice numa célula, por sentido: o menor ρ_max dos serviços que a usam."""
    services = [sv for sv in s.services if cell in sv.nest.area]
    return tuple(min((sv.sizing.rho_max[i] for sv in services if i in traffic_directions(sv.nest)),
                     default=1.0) for i in (0, 1))


def background_mbps(u: float, cell_config: CellConfig = NOMINAL_CELL) -> Demand:
    """Fundo em Mbps a partir da fração u dos PRB DL: UL = DL × 10/90 (nunca a mesma fração)."""
    dl = u * cell_config.dl_capacity_mbps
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


Demands = Mapping[str, SliceDemand]  # slice_id → procura por célula


def _demands(state: TwinState, cell: int, demands: Demands | None) -> dict[str, Demand]:
    return {s.slice_id: ((demands or {}).get(s.slice_id) or slice_demand(s))[cell] for s in state.slices_in(cell)}


def cell_usage(
    state: TwinState,
    cell: int,
    cell_config: CellConfig = NOMINAL_CELL,
    demands: Demands | None = None,
) -> CellUsage:
    state = state.at(state.time)
    slices = state.slices_in(cell)
    d = _demands(state, cell, demands)
    u = state.background[cell]
    bg = background_mbps(u, cell_config)
    caps = (cell_config.dl_capacity_mbps, cell_config.ul_capacity_mbps)
    res = {s.slice_id: reservation_per_cell(s, cell) for s in slices}
    reserved = [sum(r[i] for r in res.values()) for i in (0, 1)]
    used = [sum(max(res[s.slice_id][i], d[s.slice_id][i]) for s in slices) for i in (0, 1)]
    mmtc = sum(
        sv.nest.max_devices / len(sv.nest.area)
        for s in slices
        for sv in s.services
        if sv.nest.slice_type is SliceType.MMTC and cell in sv.nest.area
    )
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
    demands: Demands | None = None,
    *, background_cell: CellConfig | None = None,
) -> dict[str, tuple[float, float]]:
    """ρ de cada slice na célula, por sentido (DL, UL); 0 num sentido sem tráfego do slice.

    dedicated: partição exclusiva = reserva.
    logical:   max(reserva, sobra do conjunto comum).
    shared:    carga comum (fundo + shared + excesso dos logical sobre a reserva)
               sobre o conjunto comum menos o que os logical usam da sua garantia.
    """
    state = state.at(state.time)
    slices = state.slices_in(cell)
    d = _demands(state, cell, demands)
    u = state.background[cell]
    result = {s.slice_id: [0.0, 0.0] for s in slices}
    background = background_mbps(u, background_cell or cell_config)
    caps = (cell_config.dl_capacity_mbps, cell_config.ul_capacity_mbps)
    for i in (0, 1):
        res = {s.slice_id: reservation_per_cell(s, cell)[i] for s in slices}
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
            if slice_nominal(s)[cell][i] <= 0:
                continue
            if iso[k] is IsolationLevel.DEDICATED:
                rho = _ratio(dem[k], res[k])
            elif iso[k] is IsolationLevel.LOGICAL:
                rho = _ratio(dem[k], max(res[k], common - (common_load - dem[k])))
            else:
                rho = _ratio(shared_load, shared_cap)
            result[k][i] = rho
    return {k: tuple(v) for k, v in result.items()}


@dataclass(frozen=True)
class SliceKPI:
    """KPIs de um slice: percentis da mistura das suas células, ponderada pelo tráfego."""

    slice_id: str
    utilization: float  # pior célula e pior sentido: é o que limita a capacidade
    radio_p50_ms: float
    radio_p90_ms: float
    radio_p95_ms: float
    radio_p99_ms: float
    transport_p50_ms: float
    transport_p90_ms: float
    latency_p90_ms: float  # pior sentido ativo, p90 da mistura de R + T por célula
    target_latency_ms: float
    lost: bool = False  # perda total no transporte de alguma célula
    # preditor (decisão 13): P(p90 transporte da mistura > latência − p90 rádio previsto),
    # combinado com a perda total em qualquer célula; None no estado verdadeiro
    p_violation: float | None = None
    per_cell_utilization: dict[int, float] = field(default_factory=dict)  # pior sentido
    per_cell_rho: dict[int, tuple[float, float]] = field(default_factory=dict)  # (DL, UL)

    @property
    def violation(self) -> bool:
        return self.lost or math.isnan(self.latency_p90_ms) or exceeds(self.latency_p90_ms, self.target_latency_ms)


def service_weights(nest: NEST, demand: Demand) -> dict[int, float]:
    """Peso de cada célula na mistura de um serviço: o seu tráfego (DL + UL) na célula."""
    dl, ul = demand
    weight = dl + ul if dl + ul > 0 else 1.0
    return {c: weight for c in nest.area}
