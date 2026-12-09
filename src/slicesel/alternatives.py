"""Alternativas candidatas (etapa 4, decisão 1).

Novo serviço, para cada slice compatível k (matching.py) mais a criação:
- **A1 · reutilizar k:** o pedido entra em k como inquilino; a reserva de k não
  muda. Só se a área do pedido ⊆ área de k.
- **A2 · ajustar k:** o pedido entra como inquilino; a reserva de k passa a
  cobrir a procura nominal própria + inquilinos, com o fator por célula dos
  serviços com tráfego nessa célula; a área de k alarga-se às células do
  pedido. Só se gera se a área do pedido intersetar a cobertura atual de k
  (com inquilinos): alargar k a uma zona disjunta é criar, e isso é o A3.
- Alternativas com o mesmo estado operacional (``physical_signature``)
  fundem-se, ficando a de menor tempo de implementação (p. ex. A2 ≡ A1 num
  k ``shared`` que já cobre a área).
- **A3 · criar:** um slice novo com o NEST do pedido e ``reservation.sizing``.

Modificação de um serviço existente (o alvo): aplica-se a alteração ao NEST
do alvo; *ajustar* = A2 no alvo; *migrar* = sem o alvo + A1/A2 num k
compatível; *criar* = sem o alvo + A3. ``target_cell_id`` só identifica o slice:
a alteração aplica-se ao slice todo (simplificação declarada).

As alternativas são só estados "depois"; as restrições e os critérios estão em
constraints.py. O dimensionamento vem sempre de ``reservation.sizing`` (nunca
de parâmetros do rádio aqui).
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import StrEnum

from slicesel.intent.request import ChangeType, IntentKind, IntentRequest, Metric
from slicesel.matching import Candidate, match
from slicesel.nest.schema import NEST, IsolationLevel
from slicesel.twin import reservation
from slicesel.twin.inventory import ActiveSlice, ReservationSizing, Tenant, TwinState, reservation_per_cell  # noqa: F401 (Tenant reexportado)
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
        default_factory=lambda: {IsolationLevel.SHARED: 2.0, IsolationLevel.LOGICAL: 4.0, IsolationLevel.DEDICATED: 6.0}
    )
    own_slice_bonus: float = 1.0  # o serviço tem um slice só seu
    # energia (pressuposto PoC, a confirmar): parte do rádio proporcional aos PRB e
    # parte fixa de uma instância de slice (funções do núcleo dedicadas)
    energy_w_per_prb: float = 0.7
    slice_instance_w: float = 50.0
    default_deadline: timedelta = timedelta(minutes=30)  # só intents gerados; assumido
    merge_equivalent: bool = True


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

    original_start: datetime | None = None  # início contratual anterior ao recorte no snapshot

    @property
    def requested_start(self) -> datetime:
        return self.original_start or self.service_nest.time_window.start

    @property
    def expected_start(self) -> datetime:
        return max(self.service_nest.time_window.start, self.before.time + timedelta(minutes=self.deployment_min))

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
    request_nest: NEST | None  # o NEST pedido (numa modificação, o do alvo já alterado)
    alternatives: tuple[Alternative, ...]
    not_generated: tuple[NotGenerated, ...]
    candidates: tuple[Candidate, ...]
    error: str | None = None  # o pedido não se pode dimensionar (p. ex. latência impossível)

    invalid_request: bool = False

    @property
    def k(self) -> int:
        return sum(c.compatible for c in self.candidates)


def _slice_with(k: ActiveSlice, **update) -> ActiveSlice:
    """Cópia validada de k (model_copy não corre os validadores, p. ex. ids repetidos)."""
    return ActiveSlice.model_validate({**dict(k), **update})


def _changed(before: TwinState, after: TwinState) -> tuple[int, ...]:
    """Compare host membership, service requirements and reservations locally."""
    def local_services(host):
        cells = {}
        if host is not None:
            for service in host.services:
                for cell in service.nest.area:
                    cells.setdefault(cell, {})[service.service_id] = (
                        host.nest.isolation, service.nest, service.sizing, service.profile,
                        service.reserved and host.nest.isolation is not IsolationLevel.SHARED,
                    )
        return cells

    old = {s.slice_id: s for s in before.slices}
    new = {s.slice_id: s for s in after.slices}
    changed = set()
    for sid in old.keys() | new.keys():
        if old.get(sid) != new.get(sid):
            left, right = local_services(old.get(sid)), local_services(new.get(sid))
            changed.update(c for c in left.keys() | right.keys() if left.get(c) != right.get(c))
    return tuple(sorted(changed))


def _stable_ids(k: ActiveSlice, cell: int) -> frozenset[str]:
    """Ids estáveis (independentes do anfitrião) dos serviços de k com tráfego na célula."""
    ids = [k.slice_id] if cell in k.nest.area else []
    return frozenset(ids + [t.tenant_id for t in k.tenants if cell in t.nest.area])


def physical_signature(state: TwinState) -> tuple:
    """Estado operacional por célula, sem ids de slice (revisão externa, ponto 8).

    Em cada célula, cada slice presente dá (isolamento, reserva DL, reserva UL,
    ids estáveis dos seus serviços com tráfego na célula). Preserva o
    agrupamento dos serviços em slices; dois clientes com NESTs iguais
    continuam distintos, porque contam os ids e não os NESTs.
    """
    return tuple(
        (c, tuple(sorted(
            (k.nest.isolation.value, *(round(x, 9) for x in reservation_per_cell(k, c)), tuple(sorted(_stable_ids(k, c))))
            for k in state.slices_in(c)
        )))
        for c in state.cells
    )


def _distinct(nest, alts, skipped, candidates, settings, original_start):
    """Funde as alternativas com o mesmo estado operacional; fica a de menor tempo de implementação."""
    if original_start != nest.time_window.start:
        alts = [replace(a, original_start=original_start) for a in alts]
    if not settings.merge_equivalent:
        return AlternativeSet(nest, tuple(alts), tuple(skipped), tuple(candidates))
    best: dict[tuple, Alternative] = {}
    for alt in alts:
        # Equivalent at booking time need not mean equivalent when a tenant starts or expires.
        times = sorted({alt.after.time} | alt.after.transitions())
        key = tuple((time, physical_signature(alt.after.at(time))) for time in times)
        previous = best.get(key)
        if previous is None:
            best[key] = alt
            continue
        winner, duplicate = sorted((previous, alt), key=lambda a: a.deployment_min)  # estável: empate → o primeiro
        best[key] = winner
        skipped.append(NotGenerated(duplicate.alt_id, f"estado equivalente a {winner.alt_id}"))
    return AlternativeSet(nest, tuple(best.values()), tuple(skipped), tuple(candidates))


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
        if not set(nest.area) & set(k.footprint):
            # alargar k a uma zona disjunta é, na prática, criar um slice: fica representado por A3
            skipped.append(NotGenerated(f"{prefix}A2:{k.slice_id}",
                                        f"área do pedido disjunta da cobertura de {k.slice_id}: criar é o A3"))
            continue
        tenants = tuple(t.model_copy(update={"reserved": True}) for t in k.tenants)
        host = _slice_with(k, tenants=(*tenants, tenant.model_copy(update={"reserved": True})))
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


def _invalid(nest, reason):
    return AlternativeSet(nest, (), (), (), error=reason, invalid_request=True)


def remaining_contract(nest: NEST, state: TwinState) -> NEST | None:
    window = nest.time_window
    if window.end is not None and window.end <= state.time:
        return None
    if window.start >= state.time:
        return nest
    return nest.model_copy(update={"time_window": window.model_copy(update={"start": state.time})})


EXPIRED_START = "início obrigatório expirado"


def for_new_service(
    nest: NEST,
    state: TwinState,
    transport: TransportShape,
    request_id: str | None = None,
    profile: float = 1.0,
    settings: Settings = SETTINGS,
    *, sizing_fn=None,
) -> AlternativeSet:
    """A1 e A2 para cada slice compatível, mais A3 (2K+1 no máximo).

    ``request_id``: id do serviço pedido (único entre slices e inquilinos); por
    omissão, ``state.fresh_id()``.

    ``profile``: perfil Milan do tipo do pedido na sua área, no instante (critérios).
    """
    request_id = request_id or state.fresh_id()
    if request_id in state.service_names:
        raise ValueError(f"id do pedido já em uso no estado: {request_id} (usar state.fresh_id())")
    outside = sorted(set(nest.area) - set(state.cells))
    if outside:
        return _invalid(nest, f"células fora do inventário: {outside}")
    remaining = remaining_contract(nest, state)
    if remaining is None:
        return _invalid(nest, "janela de serviço expirada")
    original_start = nest.time_window.start
    if nest.time_window.start_required and original_start < state.time:
        return _invalid(nest, EXPIRED_START)
    nest = remaining
    candidates = match(nest, state)
    try:
        sizing = sizing_fn(nest) if sizing_fn else reservation.sizing(nest, transport)
    except ValueError as e:
        return AlternativeSet(nest, (), (), tuple(candidates), error=f"pedido impossível de dimensionar: {e}")
    alts, skipped = _host_alternatives(state, state, nest, sizing, profile, request_id, candidates, settings)
    alts.append(_create(state, state, nest, sizing, profile, request_id, settings))
    return _distinct(nest, alts, skipped, candidates, settings, original_start)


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
    *, sizing_fn=None,
) -> AlternativeSet:
    """Ajustar o alvo, migrar para outro slice compatível (A1/A2) ou criar um slice novo."""
    if request.kind is not IntentKind.MODIFY:
        raise ValueError("for_modification só aceita kind=modify")
    try:
        host, tenant = state.locate_service(request.target_slice_id)
    except KeyError:
        return _invalid(None, f"serviço inexistente: {request.target_slice_id}")
    target = tenant or host
    if request.target_cell_id is not None and request.target_cell_id not in target.nest.area:
        return _invalid(target.nest, f"serviço fora da célula {request.target_cell_id}")
    name = tenant.tenant_id if tenant else host.slice_id
    old_key = f"{host.slice_id}/{name}" if tenant else name
    try:
        nest = modified_nest(target.nest, request.metric, request.change_type, request.value)
    except ValueError as e:
        return AlternativeSet(target.nest, (), (), (), error=f"alteração inválida: {e}")
    remaining = remaining_contract(nest, state)
    if remaining is None:
        return _invalid(nest, "janela de serviço expirada")
    nest = remaining
    candidates = match(nest, state, exclude=(host.slice_id,))
    try:
        sizing = sizing_fn(nest) if sizing_fn else reservation.sizing(nest, transport)
    except ValueError as e:
        return AlternativeSet(nest, (), (), tuple(candidates), error=f"pedido impossível de dimensionar: {e}")

    alts: list[Alternative] = []
    tenants = tuple(t.model_copy(update={"reserved": True}) for t in host.tenants)
    in_place = nest.model_copy(update={"time_window": target.nest.time_window})
    if tenant:
        tenants = tuple(t.model_copy(update={"nest": in_place, "sizing": sizing}) if t.tenant_id == name else t
                        for t in tenants)
        adjusted = _slice_with(host, tenants=tenants)
    else:
        adjusted = _slice_with(host, nest=in_place, sizing=sizing, tenants=tenants)
    after = state.replacing(adjusted)
    alts.append(Alternative(
        alt_id=f"ajustar:{name}", kind=Kind.ADJUST, action="ajustar", host_id=host.slice_id,
        service_id=old_key, service_nest=nest, before=state, after=after,
        deployment_min=settings.deployment_min[Kind.ADJUST], own_slice=not adjusted.tenants, new_instance=False,
        changed_cells=_changed(state, after), replaced=(old_key,),
    ))
    skipped: list[NotGenerated] = []
    if tenant:
        base = state.replacing(_slice_with(host, tenants=tuple(t for t in host.tenants if t != tenant)))
    elif host.tenants:
        reason = f"{name} serve outros serviços (inquilinos): migrar ou recriar ficam fora desta etapa"
        skipped += [NotGenerated("migrar", reason), NotGenerated("criar", reason)]
        return _distinct(nest, alts, skipped, candidates, settings, target.nest.time_window.start)
    else:
        base = state.without_slice(name)
    extra = settings.migration_extra_min
    moved, not_moved = _host_alternatives(
        state, base, nest, sizing, target.profile, name, candidates, settings,
        prefix="migrar-", extra_min=extra, replaced=(old_key,),
    )
    alts += moved
    skipped += not_moved
    alts.append(_create(state, base, nest, sizing, target.profile, name, settings,
                        alt_id="criar", action="criar", extra_min=extra, replaced=(old_key,)))
    return _distinct(nest, alts, skipped, candidates, settings, target.nest.time_window.start)
