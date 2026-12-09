"""Restrições rígidas, critérios e contraproposta (etapa 4, decisões 3–7).

Só usa o preditor (``AnalyticTwin``); o estado verdadeiro serve apenas para avaliar.

Restrições rígidas, todas com procura **nominal** (perfil 1), pela regra de
admissão partilhada (twin/admission.py), nas células que a alternativa muda:
- pedido: ρ do slice onde o serviço fica ≤ ρ_max nas células do pedido (o ρ_max
  do pedido entra pelo seu dimensionamento: ``inventory.rho_limit``). Não há
  limiar em ``p_violation`` (decisão 3);
- slices ativos: a regra de admissão do gerador (ρ ≤ ρ_max, reservas ≤
  capacidade, dispositivos mMTC ≤ 5 500 por célula);
- isolamento, disponibilidade e janela do slice onde o serviço fica ≥ os pedidos;
- só em modificações: tempo de implementação ≤ prazo (PT30M por omissão, assumido).

Critérios (com o perfil do instante do snapshot), decisão 5:
qos_fit (benefício), resource_cost, isolation (benefício), sla_risk,
deployment_time (custo). A variação de potência é um KPI informativo.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import timedelta

import pandas as pd

from slicesel import alternatives as alt_mod
from slicesel.alternatives import Alternative, AlternativeSet, Settings, SETTINGS
from slicesel.intent.request import ChangeType, Criterion, IntentKind, IntentRequest, Metric
from slicesel.matching import requirement_gaps
from slicesel.nest.schema import NEST, Assumption
from slicesel.twin.admission import admission_failures
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.inventory import NOMINAL_CELL, TwinState, cell_usage, exceeds, traffic_directions

BENEFIT = {Criterion.QOS_FIT: True, Criterion.RESOURCE_COST: False, Criterion.ISOLATION: True,
           Criterion.SLA_RISK: False, Criterion.DEPLOYMENT_TIME: False}
DEADLINE_SOURCE = "PoC assumption: operator default deadline (PT30M, stage 4)"
START_DIMENSION = "início obrigatório"
LATENCY_RELAX_MAX = 10.0  # a contraproposta de latência procura até 10 × a pedida


# --- restrições ---------------------------------------------------------------------------

def _capacity_failures(alt, cell_config, first_only=False):
    # Background is the last available estimate. The service calendar is known.
    now = alt.before.time
    transitions = {now} | alt.before.transitions() | alt.after.transitions()
    target = next(s for s in alt.host.services if s.service_id == alt.service_id)
    directions = traffic_directions(target.nest)
    window = target.nest.time_window
    for instant in sorted(transitions):
        before, after = alt.before.at(instant), alt.after.at(instant)
        cells = alt.changed_cells if before is alt.before and after is alt.after else alt_mod._changed(before, after)
        active = window.start <= instant and (window.end is None or instant < window.end)
        if active:
            cells = sorted(set(cells).union(target.nest.area))
        if not cells:
            continue
        failures = admission_failures(after, cells, cell_config=cell_config)
        if not failures:
            continue
        baseline = {(f.cell, f.rule, f.slice_id): f for f in admission_failures(before, cells, cell_config=cell_config)}
        for failure in failures:
            old = baseline.get((failure.cell, failure.rule, failure.slice_id))
            residual = old is not None and not exceeds(failure.value - failure.limit, old.value - old.limit)
            if residual:
                if not active or failure.slice_id != alt.host_id or failure.cell not in target.nest.area:
                    continue
                i = failure.rho_direction
                if i in directions and exceeds(failure.value, target.sizing.rho_max[i]):
                    failure = replace(failure, limit=target.sizing.rho_max[i])
                elif failure.service_id != alt.service_id:
                    continue
            yield instant, failure, old if residual else None
            if first_only:
                return


def violations(alt: Alternative, deadline: timedelta | None = None, first_only: bool = False, *, cell_config=NOMINAL_CELL) -> tuple[str, ...]:
    """Motivos por que a alternativa é inviável (vazio = viável)."""
    found: list[str] = []
    gaps = requirement_gaps(alt.host.nest, alt.service_nest)
    found += [f"slice {alt.host_id}: {g}" for g in gaps]
    for tenant in alt.host.tenants:
        if f"{alt.host_id}/{tenant.tenant_id}" == alt.service_id:
            continue
        remaining = alt_mod.remaining_contract(tenant.nest, alt.before)
        if remaining is not None:
            found.extend(f"inquilino {tenant.tenant_id}: {gap}" for gap in requirement_gaps(alt.host.nest, remaining))
    window = alt.service_nest.time_window
    if window.start_required and (not alt.replaced or alt.requested_start > alt.before.time):
        if alt.expected_start > alt.requested_start:
            found.append(f"início obrigatório {alt.requested_start.isoformat()} anterior à ativação prevista")
    if window.end is not None and alt.expected_start >= window.end:
        found.append("a implementação termina após o último instante útil da janela")
    if deadline is not None and alt.deployment_min > deadline.total_seconds() / 60:
        found.append(f"prazo: {alt.deployment_min:g} min > {deadline.total_seconds() / 60:g} min")
    if found and first_only:
        return tuple(found)
    request_cells = set(alt.service_nest.area)
    for instant, f, previous in _capacity_failures(alt, cell_config, first_only):
        if f.slice_id is None:
            who = "célula"
        elif f.slice_id == alt.host_id and f.cell in request_cells:
            who = "pedido"
        else:
            who = "slice ativo"
        when = f" em {instant.isoformat()}" if instant != alt.before.time else ""
        residual = ""
        if previous is not None:
            improved = exceeds(previous.value, f.value)
            status = "mitigação parcial" if improved else "violação residual"
            residual = f" ({status}, valor anterior {previous.value:.4g}; requisito do pedido por cumprir)"
        found.append(f"{who}{when}: {f}{residual}")
    return tuple(found)


def failing_cells(alt: Alternative, cell_config=NOMINAL_CELL) -> set[int]:
    return {f.cell for _, f, _ in _capacity_failures(alt, cell_config)}


# --- critérios ----------------------------------------------------------------------------

def occupied_prb(state: TwinState, cells, cell_config=NOMINAL_CELL) -> float:
    """PRB ocupados ou reservados (capacidade − livre), DL + UL, somados pelas células."""
    total = 0.0
    dl_prb = cell_config.dl_capacity_mbps / cell_config.prb
    ul_prb = cell_config.ul_capacity_mbps / cell_config.prb
    for c in cells:
        u = cell_usage(state, c, cell_config)
        total += (u.capacity_dl - u.free_dl) / dl_prb + (u.capacity_ul - u.free_ul) / ul_prb
    return total


def _service_areas(state: TwinState) -> dict[str, tuple[int, ...]]:
    return {sv.service_id: sv.nest.area for s in state.slices for sv in s.services}


QOS_FIT_FLOOR = -1.0  # p90 previsto = 2 × latência (revisão externa, ponto 2)


def criteria(alt: Alternative, twin: AnalyticTwin, before_kpi: dict, settings: Settings = SETTINGS
             ) -> dict[Criterion, float]:
    if alt.service_nest.time_window.start > alt.before.time:
        before_kpi = twin.predict(alt.before.at(alt.service_nest.time_window.start))
    return _score(alt, twin, before_kpi, settings)[0]


def _score(alt: Alternative, twin: AnalyticTwin, before_kpi: dict, settings: Settings
           ) -> tuple[dict[Criterion, float], bool]:
    """(critérios, saturada no instante).

    Uma alternativa viável (restrições com procura nominal) pode ter p90
    infinito com a carga do instante: continua viável, o qos_fit fica no piso
    QOS_FIT_FLOOR e a explicação marca-a como "saturada no instante".
    """
    instant = max(alt.before.time, alt.service_nest.time_window.start)
    before, after = alt.before.at(instant), alt.after.at(instant)
    after_kpi = twin.predict(after)
    kpi = after_kpi[alt.service_id]
    lat = alt.service_nest.latency_ms
    old_areas = _service_areas(before)
    touched = set(alt.changed_cells) | {c for sid in alt.replaced for c in old_areas.get(sid, ())}
    delta_prb = occupied_prb(after, touched, twin.cell) - occupied_prb(before, touched, twin.cell)
    changed = set(alt.changed_cells)
    risks = [
        after_kpi[sid].p_violation - before_kpi[sid].p_violation
        for sid, area in old_areas.items()
        if sid not in alt.replaced and sid in after_kpi and changed & set(area)
    ]
    saturated = math.isinf(kpi.latency_p90_ms)
    return {
        Criterion.QOS_FIT: max((lat - kpi.latency_p90_ms) / lat, QOS_FIT_FLOOR),
        Criterion.RESOURCE_COST: delta_prb,
        Criterion.ISOLATION: settings.isolation_score[alt.isolation] + (settings.own_slice_bonus if alt.own_slice else 0.0),
        Criterion.SLA_RISK: max(risks, default=0.0),
        Criterion.DEPLOYMENT_TIME: alt.deployment_min,
    }, saturated


# --- avaliação ----------------------------------------------------------------------------

@dataclass(frozen=True)
class Relaxation:
    """Contraproposta numa dimensão: o valor mínimo de relaxamento que torna alguma alternativa viável."""

    dimension: str
    requested: object
    proposed: object | None  # None: relaxar esta dimensão sozinha não chega
    feasible: tuple[str, ...] = ()  # alternativas viáveis com o valor proposto
    note: str = ""


@dataclass(frozen=True)
class Assessment:
    kind: IntentKind
    alternatives: AlternativeSet
    eliminated: dict[str, tuple[str, ...]]  # alternativa gerada e inviável → motivos
    criteria: dict[str, dict[Criterion, float]]  # só as viáveis
    deadline: timedelta | None = None
    assumed: tuple[Assumption, ...] = ()
    choice: str | None = None  # só quando há uma única viável (decisão 6)
    choice_reason: str = ""
    counterproposal: tuple[Relaxation, ...] = ()
    saturated: tuple[str, ...] = ()  # viáveis com p90 infinito com a carga do instante (qos_fit no piso)
    power_delta_w: dict[str, float] = field(default_factory=dict)

    @property
    def feasible(self) -> tuple[str, ...]:
        return tuple(self.criteria)

    def matrix(self) -> pd.DataFrame:
        """Alternativas viáveis × 5 critérios, para a etapa 5."""
        return pd.DataFrame.from_dict(self.criteria, orient="index", columns=list(Criterion))

    def explanation(self) -> list[str]:
        lines = [f"{a}: inviável: {'; '.join(r)}" for a, r in self.eliminated.items()]
        lines += [f"{n.alt_id}: não gerada: {n.reason}" for n in self.alternatives.not_generated]
        if self.alternatives.error:
            lines.append(self.alternatives.error)
        lines += [f"{a}: saturada no instante (p90 previsto infinito com a carga atual; qos_fit = {QOS_FIT_FLOOR:g})"
                  for a in self.saturated]
        if self.choice:
            lines.append(f"escolha sem MCDM: {self.choice} ({self.choice_reason})")
        lines += [f"assumido: {a.field} ({a.source})" for a in self.assumed]
        return lines


def _evaluate(alts: AlternativeSet, twin: AnalyticTwin, deadline, settings) -> tuple[dict, dict, tuple]:
    eliminated, crit, saturated = {}, {}, []
    before_kpi = None
    for a in alts.alternatives:
        v = violations(a, deadline, cell_config=twin.cell)
        if v:
            eliminated[a.alt_id] = v
            continue
        if before_kpi is None:
            before_kpi = twin.predict(a.before.at(max(a.before.time, a.service_nest.time_window.start)))
        crit[a.alt_id], sat = _score(a, twin, before_kpi, settings)
        if sat:
            saturated.append(a.alt_id)
    return eliminated, crit, tuple(saturated)


def _feasible_ids(alts: AlternativeSet, deadline, cell_config=NOMINAL_CELL) -> tuple[str, ...]:
    return tuple(a.alt_id for a in alts.alternatives if not violations(a, deadline, first_only=True, cell_config=cell_config))


def _finish(kind, alts, twin, deadline, assumed, settings, relax: Callable[[], tuple[Relaxation, ...]]):
    eliminated, crit, saturated = _evaluate(alts, twin, deadline, settings)
    choice, reason, counter = None, "", ()
    if len(crit) == 1:
        choice = next(iter(crit))
        reason = "única alternativa viável"
    elif not crit and not alts.invalid_request:
        counter = relax()
    power = {
        a.alt_id: crit[a.alt_id][Criterion.RESOURCE_COST] * settings.energy_w_per_prb
        + (len(a.after.slices) - len(a.before.slices)) * settings.slice_instance_w
        for a in alts.alternatives if a.alt_id in crit
    }
    return Assessment(kind, alts, eliminated, crit, deadline, tuple(assumed), choice, reason, counter, saturated, power)


def assess_new(
    nest: NEST,
    state: TwinState,
    twin: AnalyticTwin,
    request_id: str | None = None,
    profile: float = 1.0,
    settings: Settings = SETTINGS,
    counterproposal: bool = True,
) -> Assessment:
    def build(n: NEST) -> AlternativeSet:
        return alt_mod.for_new_service(n, state, twin.transport, request_id, profile, settings, sizing_fn=twin.sizing)

    alts = build(nest)
    relax = (lambda: relax_new(nest, build, alts, twin.cell)) if counterproposal else (lambda: ())
    result = _finish(IntentKind.NEW, alts, twin, None, (), settings, relax)
    if (counterproposal and nest.time_window.start_required and not result.feasible
            and (not alts.invalid_request or alts.error == alt_mod.EXPIRED_START)):
        later = _relax_start(nest, state, settings, build, twin.cell)
        return replace(result, counterproposal=(*result.counterproposal, later))
    return result


def assess_modification(
    request: IntentRequest,
    state: TwinState,
    twin: AnalyticTwin,
    settings: Settings = SETTINGS,
    counterproposal: bool = True,
) -> Assessment:
    assumed = []
    if request.deadline is None:
        assumed.append(Assumption(field="deadline", source=DEADLINE_SOURCE))
    deadline = request.deadline or settings.default_deadline
    alts = alt_mod.for_modification(request, state, twin.transport, settings, sizing_fn=twin.sizing)
    relax = (lambda: relax_modification(request, state, twin, deadline, settings)) if counterproposal else (lambda: ())
    return _finish(IntentKind.MODIFY, alts, twin, deadline, assumed, settings, relax)


def assess(request: IntentRequest, state: TwinState, twin: AnalyticTwin, **kw) -> Assessment:
    if request.kind is IntentKind.NEW:
        return assess_new(request.nest, state, twin, **kw)
    return assess_modification(request, state, twin, **kw)


# --- contraproposta (decisão 7) ---------------------------------------------------------

def _bisect_max(ok: Callable[[float], bool], lo: float, hi: float, tol: float) -> float | None:
    """Maior x em [lo, hi] com ok(x), supondo ok monótona decrescente; None se nem lo serve."""
    if not ok(lo):
        return None
    if ok(hi):
        return hi
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo


def _bisect_min(ok: Callable[[float], bool], lo: float, hi: float, tol: float) -> float | None:
    """Menor x em [lo, hi] com ok(x), supondo ok monótona crescente; None se nem hi serve."""
    if not ok(hi):
        return None
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if ok(mid) else (mid, hi)
    return hi


def _with(nest: NEST, **fields) -> NEST:
    return NEST.model_validate({**dict(nest), **fields})


def _relax_start(nest, state, settings, build, cell_config):
    """First later start compatible with deployment, the known calendar and the unchanged end."""
    window = nest.time_window
    candidates = state.transitions() | {
        state.time + timedelta(minutes=m) for m in settings.deployment_min.values()
    }
    for start in sorted(candidates):
        if start <= window.start or (window.end is not None and start >= window.end):
            continue
        moved = _with(nest, time_window=window.model_copy(update={"start": start}))
        feasible = _feasible_ids(build(moved), None, cell_config)
        if feasible:
            return Relaxation(START_DIMENSION, window.start, start, feasible,
                              "sujeito à aceitação de um novo início; fim contratual preservado")
    return Relaxation(START_DIMENSION, window.start, None, (), "nenhum início posterior viável")


def _relax_rates(nest: NEST, feasible: Callable[[NEST], tuple[str, ...]], cell_config=NOMINAL_CELL) -> Relaxation:
    requested = (nest.dl_throughput_mbps, nest.ul_throughput_mbps)
    upper = (min(requested[0], cell_config.dl_capacity_mbps),
             min(requested[1], cell_config.ul_capacity_mbps))
    dimension = "débito por dispositivo (DL, UL) Mbps"

    def admitted(pair):
        return feasible(_with(nest, dl_throughput_mbps=pair[0], ul_throughput_mbps=pair[1]))

    def maximize(axis, pair, lower):
        def at(value):
            return (value, pair[1]) if axis == 0 else (pair[0], value)

        value = _bisect_max(lambda x: bool(admitted(at(x))), lower, upper[axis], 1e-3 * upper[axis])
        return at(value) if value is not None else None

    pair = upper
    if not admitted(pair):
        # Keep the other requested direction intact, including a zero-traffic direction.
        options = []
        for axis in (0, 1):
            other = 1 - axis
            if upper[axis] > 0 and upper[other] == requested[other]:
                option = maximize(axis, requested, min(1e-9, 1e-3 * upper[axis]))
                if option is not None:
                    options.append((option[axis] / requested[axis], option))
        if options:
            # Smallest fractional concession when either single-direction change works.
            pair = max(options, key=lambda entry: entry[0])[1]
        else:
            # Both directions must change. Start with a common feasible fraction of
            # their individual caps, then recover any unused headroom, DL followed by UL.
            def scaled(fraction):
                return upper[0] * fraction, upper[1] * fraction

            fraction = _bisect_max(lambda x: bool(admitted(scaled(x))), 1e-12, 1.0, 1e-3)
            if fraction is None:
                return Relaxation(dimension, requested, None, ())
            pair = scaled(fraction)
            for axis in (0, 1):
                pair = maximize(axis, pair, pair[axis])

    # Clean up floating-point noise only in changed rates. Admit the exact pair
    # that the caller receives, including when rounding would cross a boundary.
    rounded = tuple(v if v == original else min(original, float(f"{v:.12g}"))
                    for v, original in zip(pair, requested))
    ids = admitted(rounded)
    if ids:
        return Relaxation(dimension, requested, rounded, ids)
    return Relaxation(dimension, requested, pair, admitted(pair))


def relax_new(nest: NEST, build: Callable[[NEST], AlternativeSet], alts: AlternativeSet, cell_config=NOMINAL_CELL) -> tuple[Relaxation, ...]:
    """Relaxa uma dimensão de cada vez: débito, dispositivos, latência, área."""

    def feasible(n: NEST) -> tuple[str, ...]:
        return _feasible_ids(build(n), None, cell_config)

    out = [_relax_rates(nest, feasible, cell_config)]
    # n.º de dispositivos (inteiro)
    d = _bisect_max(lambda x: bool(feasible(_with(nest, max_devices=max(1, int(x))))), 1, nest.max_devices, 1.0)
    dev = None if d is None else max(1, int(d))
    out.append(Relaxation("n.º de dispositivos", nest.max_devices, dev,
                          () if dev is None else feasible(_with(nest, max_devices=dev))))
    # latência (sobe)
    lat = _bisect_min(lambda x: bool(feasible(_with(nest, latency_ms=x))),
                      nest.latency_ms, nest.latency_ms * LATENCY_RELAX_MAX, max(0.1, nest.latency_ms * 0.01))
    out.append(Relaxation("latência ms", nest.latency_ms, lat,
                          () if lat is None else feasible(_with(nest, latency_ms=lat)),
                          f"procura até {LATENCY_RELAX_MAX:g} × a pedida"))
    out.append(_relax_area(nest, build, alts, cell_config))
    return tuple(out)


def _relax_area(nest: NEST, build, alts: AlternativeSet, cell_config=NOMINAL_CELL) -> Relaxation:
    """Área: para cada alternativa, retira as células do pedido em que **ela** falha, até ficar viável.

    Revisão externa, ponto 1: antes juntavam-se as células que falhavam em
    qualquer alternativa, o que podia retirar células de que outra alternativa
    não precisava de abdicar. Os dispositivos reduzem-se na proporção da área
    (mesma densidade) e ficam inteiros. Devolve a maior área que torna alguma
    alternativa viável (empate: a primeira alternativa, pela ordem gerada).
    """
    cache: dict[tuple[int, ...], AlternativeSet] = {}

    def shrunk(kept: list[int]) -> NEST:
        return _with(nest, area=tuple(kept), max_devices=max(1, round(nest.max_devices * len(kept) / len(nest.area))))

    def built(kept: list[int]) -> AlternativeSet:
        key = tuple(kept)
        if key not in cache:
            cache[key] = build(shrunk(kept))
        return cache[key]

    best: tuple[int, list[int], tuple[str, ...]] | None = None
    for start in alts.alternatives:
        area, current = list(nest.area), start
        while True:
            bad = failing_cells(current, cell_config) & set(area)
            kept = [c for c in area if c not in bad]
            if not bad or not kept or (best is not None and len(kept) <= best[0]):
                break
            trial = built(kept)
            ids = _feasible_ids(trial, None, cell_config)
            if start.alt_id in ids:
                best = (len(kept), kept, ids)
                break
            current = next((a for a in trial.alternatives if a.alt_id == start.alt_id), None)
            if current is None:
                break
            area = kept
    if best is None:
        return Relaxation("área (células)", nest.area, None, (),
                          "retirar as células em que cada alternativa falha não chega")
    proposed = shrunk(best[1])
    return Relaxation("área (células)", nest.area, proposed.area, best[2],
                      f"sem {sorted(set(nest.area) - set(best[1]))}; {proposed.max_devices} dispositivos (mesma densidade)")


def _change_value(request: IntentRequest, current: float, t: float) -> float:
    """Valor da alteração a uma fração t do pedido (t = 1: o pedido; t = 0: sem alteração).

    Num valor absoluto de um campo inteiro (dispositivos), arredonda como
    ``alternatives.modified_nest``: o valor devolvido é o que foi avaliado.
    """
    if request.change_type is ChangeType.SET_ABSOLUTE:
        value = current + t * (request.value - current)
        return max(1, round(value)) if request.metric is Metric.MAX_DEVICES else value
    return request.value * t


def relax_modification(request: IntentRequest, state: TwinState, twin: AnalyticTwin, deadline: timedelta,
                       settings: Settings) -> tuple[Relaxation, ...]:
    """O maior valor da alteração que cabe, e o prazo mínimo."""
    host, tenant = state.locate_service(request.target_slice_id)
    target = tenant or host
    current = getattr(target.nest, request.metric.value)

    def feasible_at(t: float, dl=deadline) -> tuple[str, ...]:
        value = _change_value(request, current, t)
        if value <= 0:
            return ()
        try:
            r = request.model_copy(update={"value": value})
            alts = alt_mod.for_modification(r, state, twin.transport, settings, sizing_fn=twin.sizing)
        except ValueError:
            return ()
        return _feasible_ids(alts, dl, twin.cell)

    out = []
    upper = 1.0
    peak = {Metric.DL_THROUGHPUT_MBPS: twin.cell.dl_capacity_mbps,
            Metric.UL_THROUGHPUT_MBPS: twin.cell.ul_capacity_mbps}.get(request.metric)
    if peak is not None:
        if request.change_type is ChangeType.INCREASE_PERCENT and current > 0:
            upper = min(1.0, max(0.0, peak / current - 1) * 100 / request.value)
        elif request.change_type is ChangeType.SET_ABSOLUTE and request.value > current:
            upper = min(1.0, max(0.0, peak - current) / (request.value - current))
    t = (_bisect_max(lambda x: bool(feasible_at(x)), upper * 1e-3, upper, upper * 1e-3)
         if upper > 0 else None)
    value = None if t is None else _change_value(request, current, t)
    note = ""
    if value is not None and request.metric is Metric.MAX_DEVICES and request.change_type is not ChangeType.SET_ABSOLUTE:
        devices = alt_mod.modified_nest(target.nest, request.metric, request.change_type, value).max_devices
        note = f"{devices} dispositivos"
    out.append(Relaxation(f"valor da alteração ({request.change_type.value} {request.metric.value})",
                          request.value, value, () if t is None else feasible_at(t), note))
    no_deadline = alt_mod.for_modification(request, state, twin.transport, settings, sizing_fn=twin.sizing)
    times = {a.alt_id: a.deployment_min for a in no_deadline.alternatives if not violations(a, None, first_only=True, cell_config=twin.cell)}
    best = min(times.values(), default=None)
    out.append(Relaxation("prazo (min)", deadline.total_seconds() / 60, best,
                          tuple(a for a, m in times.items() if m == best)))
    return tuple(out)
