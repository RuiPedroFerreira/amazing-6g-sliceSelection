"""Alternativas candidatas (etapa 4, decisão 1).

Novo serviço, para cada slice compatível k (matching.py) mais a criação:
- **A1 · reutilizar k:** o pedido entra em k como inquilino; a reserva de k não
  muda. Só se a área do pedido ⊆ área de k.
- **A2 · ajustar k:** o pedido entra como inquilino; a reserva de k passa a
  cobrir a procura nominal própria + inquilinos, com ρ_max = mínimo do de k e
  do do pedido; a área de k alarga-se às células do pedido. Num k ``shared``
  sem alargamento de área, A2 ≡ A1: não se gera.
- **A3 · criar:** um slice novo com o NEST do pedido e ``reservation.sizing``.

Modificação de um serviço existente (o alvo): aplica-se a alteração ao NEST
do alvo; *ajustar* = A2 no alvo; *migrar* = sem o alvo + A1/A2 num k
compatível; *criar* = sem o alvo + A3. ``target_cell_id`` só identifica o slice:
a alteração aplica-se ao slice todo (simplificação declarada).

As alternativas são só estados "depois"; as restrições e os critérios estão em
constraints.py. O dimensionamento vem sempre de ``reservation.sizing`` (nunca
de parâmetros do rádio aqui).
"""

from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum

from slicesel.intent.request import ChangeType, IntentKind, IntentRequest, Metric
from slicesel.matching import Candidate, match
from slicesel.nest.schema import NEST, IsolationLevel
from slicesel.twin import config, reservation
from slicesel.twin.inventory import ActiveSlice, ReservationSizing, Tenant, TwinState  # noqa: F401 (Tenant reexportado)
from slicesel.twin.transport import TransportShape


class Kind(StrEnum):
    REUSE = "A1"
    ADJUST = "A2"
    CREATE = "A3"


@dataclass(frozen=True)
class Settings:
    """Pressupostos PoC configuráveis (decisões 3–5 da etapa 4)."""

    # minutos; referências: OSM ≈ 4,4 min a instanciar (arXiv 2010.03849), meta 5G PPP 90 min
    deployment_min: dict[Kind, float] = field(
        default_factory=lambda: {Kind.REUSE: 0.0, Kind.ADJUST: 5.0, Kind.CREATE: 15.0}
    )
    migration_extra_min: float = 1.0  # reassociação dos UE ao slice de destino
    isolation_score: dict[IsolationLevel, float] = field(
        default_factory=lambda: {IsolationLevel.SHARED: 1.0, IsolationLevel.LOGICAL: 2.0, IsolationLevel.DEDICATED: 3.0}
    )
    own_slice_bonus: float = 1.0  # o serviço tem um slice só seu
    # energia (pressuposto PoC, a confirmar): parte do rádio proporcional aos PRB e
    # parte fixa de uma instância de slice (funções do núcleo dedicadas)
    energy_w_per_prb: float = 0.7
    slice_instance_w: float = 50.0
    default_deadline: timedelta = timedelta(minutes=30)  # só intents gerados; assumido


SETTINGS = Settings()


@dataclass(frozen=True)
class Alternative:
    alt_id: str  # "A1:s03", "A2:s03", "A3"; modificação: "ajustar:s01", "migrar-A1:s03", "criar"
    kind: Kind
    action: str  # reutilizar | ajustar | criar | migrar
    host_id: str  # slice onde o serviço fica
    service_id: str  # chave do serviço do pedido nos KPI (slice_id ou slice_id/tenant_id)
    service_nest: NEST
    before: TwinState
    after: TwinState
    deployment_min: float
    own_slice: bool  # o serviço fica num slice só seu (A3, ou ajustar um alvo sem inquilinos)
    new_instance: bool  # cria uma instância de slice nova (energia fixa)
    changed_cells: tuple[int, ...]  # células onde a admissão se verifica
    replaced: tuple[str, ...] = ()  # serviços que deixam de existir (o alvo de uma modificação)

    @property
    def host(self) -> ActiveSlice:
        return self.after.slice(self.host_id)

    @property
    def isolation(self) -> IsolationLevel:
        return self.host.nest.isolation


@dataclass(frozen=True)
class NotGenerated:
    alt_id: str
    reason: str


@dataclass(frozen=True)
class AlternativeSet:
    request_nest: NEST  # o NEST pedido (numa modificação, o do alvo já alterado)
    alternatives: tuple[Alternative, ...]
    not_generated: tuple[NotGenerated, ...]
    candidates: tuple[Candidate, ...]
    error: str | None = None  # o pedido não se pode dimensionar (p. ex. latência impossível)

    @property
    def k(self) -> int:
        return sum(c.compatible for c in self.candidates)


def resized(k: ActiveSlice, request_sizing: ReservationSizing | None = None) -> ReservationSizing:
    """Dimensionamento de A2, por sentido: ρ_max = mínimo do de k (e dos seus inquilinos) e do do pedido."""
    sizings = [sv.sizing for sv in k.services] + ([request_sizing] if request_sizing is not None else [])
    rho = tuple(min(z.rho_max[i] for z in sizings) for i in (0, 1))
    return ReservationSizing(rho_max=rho, factor=tuple(max(1 / r, config.MIN_RESERVATION_FACTOR) for r in rho))


def _slice_with(k: ActiveSlice, **update) -> ActiveSlice:
    """Cópia validada de k (model_copy não corre os validadores, p. ex. ids repetidos)."""
    return ActiveSlice.model_validate({**dict(k), **update})


def _changed(before: TwinState, after: TwinState) -> tuple[int, ...]:
    """Células dos slices novos ou alterados (as que a admissão tem de verificar)."""
    old = {s.slice_id: s for s in before.slices}
    cells: dict[int, None] = {}
    for s in after.slices:
        if old.get(s.slice_id) != s:
            cells.update(dict.fromkeys(s.footprint))
            if s.slice_id in old:
                cells.update(dict.fromkeys(old[s.slice_id].footprint))
    return tuple(cells)


def _host_alternatives(
    before: TwinState,
    base: TwinState,
    nest: NEST,
    sizing: ReservationSizing,
    profile: float,
    tenant_id: str,
    candidates: list[Candidate],
    settings: Settings,
    prefix: str = "",
    extra_min: float = 0.0,
    replaced: tuple[str, ...] = (),
) -> tuple[list[Alternative], list[NotGenerated]]:
    alts, skipped = [], []
    action = "migrar" if prefix else None
    for c in candidates:
        k = base.slice(c.slice_id)
        if not c.compatible:
            for kind in (Kind.REUSE, Kind.ADJUST):
                skipped.append(NotGenerated(f"{prefix}{kind.value}:{k.slice_id}", "; ".join(c.incompatible)))
            continue
        tenant = Tenant(tenant_id=tenant_id, nest=nest, sizing=sizing, profile=profile)
        service_id = f"{k.slice_id}/{tenant_id}"
        if c.covers_area:
            host = _slice_with(k, tenants=(*k.tenants, tenant))
            after = base.replacing(host)
            alts.append(Alternative(
                alt_id=f"{prefix}A1:{k.slice_id}", kind=Kind.REUSE, action=action or "reutilizar",
                host_id=k.slice_id, service_id=service_id, service_nest=nest, before=before, after=after,
                deployment_min=settings.deployment_min[Kind.REUSE] + extra_min, own_slice=False,
                new_instance=False, changed_cells=_changed(before, after), replaced=replaced,
            ))
        else:
            skipped.append(NotGenerated(f"{prefix}A1:{k.slice_id}",
                                        f"área do pedido fora de {k.slice_id}: células {list(c.missing_cells)}"))
        if k.nest.isolation is IsolationLevel.SHARED and c.covers_area:
            skipped.append(NotGenerated(f"{prefix}A2:{k.slice_id}", f"{k.slice_id} é shared e cobre a área: A2 ≡ A1"))
            continue
        tenants = tuple(t.model_copy(update={"reserved": True}) for t in k.tenants)
        new_sizing = k.sizing if k.nest.isolation is IsolationLevel.SHARED else resized(k, sizing)
        host = _slice_with(k, sizing=new_sizing, tenants=(*tenants, tenant.model_copy(update={"reserved": True})))
        after = base.replacing(host)
        alts.append(Alternative(
            alt_id=f"{prefix}A2:{k.slice_id}", kind=Kind.ADJUST, action=action or "ajustar",
            host_id=k.slice_id, service_id=service_id, service_nest=nest, before=before, after=after,
            deployment_min=settings.deployment_min[Kind.ADJUST] + extra_min, own_slice=False,
            new_instance=False, changed_cells=_changed(before, after), replaced=replaced,
        ))
    return alts, skipped


def _create(before, base, nest, sizing, profile, slice_id, settings, alt_id="A3", action="criar",
            extra_min=0.0, replaced=()) -> Alternative:
    new = ActiveSlice(slice_id=slice_id, nest=nest, sizing=sizing, profile=profile)
    after = base.with_slice(new)
    return Alternative(
        alt_id=alt_id, kind=Kind.CREATE, action=action, host_id=slice_id, service_id=slice_id,
        service_nest=nest, before=before, after=after,
        deployment_min=settings.deployment_min[Kind.CREATE] + extra_min, own_slice=True, new_instance=True,
        changed_cells=_changed(before, after), replaced=replaced,
    )


def for_new_service(
    nest: NEST,
    state: TwinState,
    transport: TransportShape,
    request_id: str | None = None,
    profile: float = 1.0,
    settings: Settings = SETTINGS,
) -> AlternativeSet:
    """A1 e A2 para cada slice compatível, mais A3 (2K+1 no máximo).

    ``request_id``: id do serviço pedido (único entre slices e inquilinos); por
    omissão, ``state.fresh_id()``.

    ``profile``: perfil Milan do tipo do pedido na sua área, no instante (critérios).
    """
    request_id = request_id or state.fresh_id()
    if request_id in state.service_names:
        raise ValueError(f"id do pedido já em uso no estado: {request_id} (usar state.fresh_id())")
    candidates = match(nest, state)
    try:
        sizing = reservation.sizing(nest, transport)
    except ValueError as e:
        return AlternativeSet(nest, (), (), tuple(candidates), error=f"pedido impossível de dimensionar: {e}")
    alts, skipped = _host_alternatives(state, state, nest, sizing, profile, request_id, candidates, settings)
    alts.append(_create(state, state, nest, sizing, profile, request_id, settings))
    return AlternativeSet(nest, tuple(alts), tuple(skipped), tuple(candidates))


def modified_nest(nest: NEST, metric: Metric, change_type: ChangeType, value: float) -> NEST:
    """O NEST com a alteração aplicada (``value`` em % ou na unidade do campo)."""
    metric, change_type = Metric(metric), ChangeType(change_type)
    current = getattr(nest, metric.value)
    if change_type is ChangeType.INCREASE_PERCENT:
        new = current * (1 + value / 100)
    elif change_type is ChangeType.DECREASE_PERCENT:
        new = current * (1 - value / 100)
    else:
        new = value
    if metric is Metric.MAX_DEVICES:
        new = max(1, round(new))
    return NEST.model_validate({**dict(nest), metric.value: new})


def for_modification(
    request: IntentRequest,
    state: TwinState,
    transport: TransportShape,
    settings: Settings = SETTINGS,
) -> AlternativeSet:
    """Ajustar o alvo, migrar para outro slice compatível (A1/A2) ou criar um slice novo."""
    if request.kind is not IntentKind.MODIFY:
        raise ValueError("for_modification só aceita kind=modify")
    target = state.slice(request.target_slice_id)
    try:
        nest = modified_nest(target.nest, request.metric, request.change_type, request.value)
    except ValueError as e:
        return AlternativeSet(target.nest, (), (), (), error=f"alteração inválida: {e}")
    candidates = match(nest, state, exclude=(target.slice_id,))
    try:
        sizing = reservation.sizing(nest, transport)
    except ValueError as e:
        return AlternativeSet(nest, (), (), tuple(candidates), error=f"pedido impossível de dimensionar: {e}")

    alts: list[Alternative] = []
    adjusted_own = _slice_with(target, nest=nest, sizing=sizing)
    adjusted = _slice_with(adjusted_own, sizing=resized(adjusted_own))
    after = state.replacing(adjusted)
    alts.append(Alternative(
        alt_id=f"ajustar:{target.slice_id}", kind=Kind.ADJUST, action="ajustar", host_id=target.slice_id,
        service_id=target.slice_id, service_nest=nest, before=state, after=after,
        deployment_min=settings.deployment_min[Kind.ADJUST], own_slice=not target.tenants, new_instance=False,
        changed_cells=_changed(state, after),
    ))
    skipped: list[NotGenerated] = []
    if target.tenants:
        reason = f"{target.slice_id} serve outros serviços (inquilinos): migrar ou recriar ficam fora desta etapa"
        skipped += [NotGenerated("migrar", reason), NotGenerated("criar", reason)]
        return AlternativeSet(nest, tuple(alts), tuple(skipped), tuple(candidates))
    base = state.without_slice(target.slice_id)
    extra = settings.migration_extra_min
    moved, not_moved = _host_alternatives(
        state, base, nest, sizing, target.profile, target.slice_id, candidates, settings,
        prefix="migrar-", extra_min=extra, replaced=(target.slice_id,),
    )
    alts += moved
    skipped += not_moved
    alts.append(_create(state, base, nest, sizing, target.profile, target.slice_id, settings,
                        alt_id="criar", action="criar", extra_min=extra, replaced=(target.slice_id,)))
    return AlternativeSet(nest, tuple(alts), tuple(skipped), tuple(candidates))
