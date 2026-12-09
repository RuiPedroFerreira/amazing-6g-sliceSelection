"""Escalas de valor da etapa 5 (MAVT): critérios brutos → benefícios em [0, 1].

As âncoras dependem só do pedido (o NEST pedido; numa modificação, o NEST
resultante da alteração) e dos parâmetros do preditor, e fixam-se antes de
gerar alternativas: todos os candidatos do pedido usam as mesmas. Valores
(pressupostos PoC, CLAUDE.md, decisões da etapa 5):

- QoS: x = qos_fit, h = (L − max F dos sentidos ativos − T90) / L, a folga com
  fila nula. x ≤ 0 → (1 + x)/2; x > 0 → clip(0,5 + x/(2h)). O piso −1 vale 0,
  cumprir exatamente o SLA vale 0,5 e a folga sem fila vale 1. Com h ≤ 0 e
  x > 0, o modelo é inconsistente: erro antes do ranking.
- Recursos: B = pegada nominal do pedido em PRB equivalentes (DL + UL, nas
  suas células), no mínimo 1. Logical e dedicated aplicam o fator de
  dimensionamento. Em dedicated, cada sentido cobre também o pico por dispositivo.
  Valor clip((1 − ΔPRB/B)/2): libertar B vale 1, nada 0,5, consumir B vale 0.
- Risco: interpolação linear de (Δ índice, valor) (−1, 1), (−0,05, 0,9),
  (0, 0,5), (0,05, 0,1), (1, 0).
- Tempo: clip(1 − minutos/90).
- Isolamento: níveis 2…7 → [0, 0,10, 0,45, 0,55, 0,90, 1].

Sensibilidade às âncoras (``wide=True``): QoS (1 + x)/2, B = capacidade nominal
DL + UL da área do cenário em PRB equivalentes, risco (1 − Δ)/2. Espaçamento
do isolamento à parte (``ISOLATION_EVEN``).
"""

from dataclasses import dataclass, field

import numpy as np

from slicesel.intent.request import Criterion
from slicesel.nest.schema import NEST, IsolationLevel
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.inventory import NOMINAL_CELL, nominal_per_cell, traffic_directions

TIME_ANCHOR_MIN = 90.0  # meta 5G PPP para criar um serviço (pressuposto PoC)
RISK_POINTS = ((-1.0, 1.0), (-0.05, 0.9), (0.0, 0.5), (0.05, 0.1), (1.0, 0.0))
ISOLATION_VALUE = {2: 0.00, 3: 0.10, 4: 0.45, 5: 0.55, 6: 0.90, 7: 1.00}
ISOLATION_EVEN = {k: (k - 2) / 5 for k in range(2, 8)}
MIN_RESOURCE_ANCHOR = 1.0  # PRB equivalentes


def prb_equivalents(dl_mbps: float, ul_mbps: float, cell=NOMINAL_CELL) -> float:
    """Mbps → PRB equivalentes com as capacidades por sentido de ``constraints.occupied_prb``."""
    return dl_mbps / (cell.dl_capacity_mbps / cell.prb) + ul_mbps / (
        cell.ul_capacity_mbps / cell.prb)


@dataclass(frozen=True)
class Anchors:
    qos_headroom: float  # h
    resource_prb: float  # B
    wide: bool = False
    isolation: dict[int, float] = field(default_factory=lambda: dict(ISOLATION_VALUE))


def request_anchors(nest: NEST, twin: AnalyticTwin) -> Anchors:
    """Âncoras de referência, só a partir do NEST pedido e dos parâmetros do preditor."""
    dirs = traffic_directions(nest)
    t90 = twin.transport.predict(nest.slice_type, len(nest.area))[1]
    fixed = max(twin.radio_fixed_ms[nest.slice_type][i] for i in dirs)
    h = (nest.latency_ms - fixed - t90) / nest.latency_ms
    demand = list(nominal_per_cell(nest))
    if nest.isolation is not IsolationLevel.SHARED:
        factor = twin.sizing(nest).factor
        demand = [d * f for d, f in zip(demand, factor)]
    if nest.isolation is IsolationLevel.DEDICATED:
        demand = [max(demand[0], nest.dl_throughput_mbps), max(demand[1], nest.ul_throughput_mbps)]
    b = prb_equivalents(*demand, cell=twin.cell) * len(nest.area)
    return Anchors(qos_headroom=h, resource_prb=max(MIN_RESOURCE_ANCHOR, b))


def wide_anchors(n_cells: int, isolation: dict[int, float] | None = None, *, cell=NOMINAL_CELL) -> Anchors:
    """Âncoras largas do diagnóstico: B = capacidade DL + UL das ``n_cells`` da área do cenário."""
    return Anchors(qos_headroom=1.0, resource_prb=float(n_cells * 2 * cell.prb), wide=True,
                   isolation=dict(isolation or ISOLATION_VALUE))


def _clip(x: float) -> float:
    return float(min(1.0, max(0.0, x)))


def qos_value(x: float, a: Anchors) -> tuple[float, bool]:
    if a.wide:
        return _clip((1 + x) / 2), not -1 <= x <= 1
    if x <= 0:
        return _clip((1 + x) / 2), x < -1
    if a.qos_headroom <= 0:
        raise ValueError(f"qos_fit {x:g} > 0 sem folga positiva no modelo (h = {a.qos_headroom:g})")
    raw = 0.5 + x / (2 * a.qos_headroom)
    return _clip(raw), raw > 1


def resource_value(delta_prb: float, a: Anchors) -> tuple[float, bool]:
    raw = (1 - delta_prb / a.resource_prb) / 2
    return _clip(raw), not 0 <= raw <= 1


def risk_value(delta: float, a: Anchors) -> tuple[float, bool]:
    if a.wide:
        return _clip((1 - delta) / 2), not -1 <= delta <= 1
    xs, ys = zip(*RISK_POINTS)
    return float(np.interp(delta, xs, ys)), not -1 <= delta <= 1


def time_value(minutes: float, a: Anchors) -> tuple[float, bool]:
    return _clip(1 - minutes / TIME_ANCHOR_MIN), not 0 <= minutes <= TIME_ANCHOR_MIN


def isolation_value(score: float, a: Anchors) -> tuple[float, bool]:
    level = int(round(score))
    if abs(score - level) > 1e-9 or level not in a.isolation:
        raise ValueError(f"nível de isolamento fora da escala 2–7: {score:g}")
    return a.isolation[level], False


VALUE = {
    Criterion.QOS_FIT: qos_value,
    Criterion.RESOURCE_COST: resource_value,
    Criterion.SLA_RISK: risk_value,
    Criterion.DEPLOYMENT_TIME: time_value,
    Criterion.ISOLATION: isolation_value,
}


def values(raw: dict[Criterion, float], a: Anchors) -> tuple[dict[Criterion, float], tuple[Criterion, ...]]:
    """(benefícios em [0, 1] por critério, critérios fora das âncoras)."""
    out, outside = {}, []
    for c, x in raw.items():
        v, sat = VALUE[c](x, a)
        out[c] = v
        if sat:
            outside.append(c)
    return out, tuple(outside)
