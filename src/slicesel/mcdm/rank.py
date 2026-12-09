"""Ranking da etapa 5 sobre as alternativas viáveis de uma avaliação da etapa 4.

Referência: MAVT sobre os valores fixos (âncoras do pedido) com os pesos do
intent. Controlos (decisões da etapa 5):
- efeito da escala: a mesma soma ponderada depois de min–max por coluna dentro
  do pedido ("relativa");
- efeito do agregador: relativa, TOPSIS e VIKOR sobre a mesma matriz relativa e
  os mesmos pesos; as colunas constantes saem dos três e os pesos ativos
  renormalizam-se; sem coluna que discrimine, empate geral;
- ponderação: cada método repetido com a média 50/50 dos pesos do intent e dos
  pesos de entropia (calculados sobre os valores fixos);
- âncoras: MAVT com as âncoras largas e, à parte, com o isolamento equidistante.

Com zero ou uma alternativa viável aplicam-se as regras da etapa 4 (sem
ranking). Empates preservam-se: cada método devolve o conjunto dos primeiros.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from slicesel.twin.inventory import NOMINAL_CELL
from slicesel.constraints import BENEFIT, Assessment
from slicesel.intent.request import Criterion, Priorities
from slicesel.mcdm import scales
from slicesel.mcdm.mavt import mavt_scores, minmax
from slicesel.mcdm.topsis import topsis_scores
from slicesel.mcdm.vikor import vikor
from slicesel.mcdm.weights import CRITERIA, REFERENCE_AHP, entropy_weights, reference_weights

TOL = 1e-9
METHODS = ("mavt", "relativa", "topsis", "vikor")


def column_tols(x: np.ndarray) -> np.ndarray:
    """Tolerância por coluna: 1e−9 × max(1, maior valor absoluto)."""
    return TOL * np.maximum(1.0, np.abs(x).max(axis=0))


def best_set(scores: np.ndarray, maximize: bool = True) -> tuple[int, ...]:
    best = scores.max() if maximize else scores.min()
    tol = TOL * max(1.0, abs(best))
    return tuple(int(i) for i in np.flatnonzero(np.abs(scores - best) <= tol))


def nondominated(raw: np.ndarray) -> tuple[int, ...]:
    """Índices não dominados na matriz física (benefício e custo pelo sentido de cada critério)."""
    sign = np.array([1.0 if BENEFIT[c] else -1.0 for c in CRITERIA])
    x = raw * sign
    tol = column_tols(raw)
    keep = []
    for i in range(len(x)):
        dominated = any(np.all(x[j] >= x[i] - tol) and np.any(x[j] > x[i] + tol)
                        for j in range(len(x)) if j != i)
        if not dominated:
            keep.append(i)
    return tuple(keep)


@dataclass(frozen=True)
class MethodResult:
    scores: np.ndarray  # maior é melhor, exceto no VIKOR (Q, menor é melhor)
    firsts: tuple[str, ...]
    compromise: tuple[str, ...] = ()  # só VIKOR
    reason: str = ""


@dataclass(frozen=True)
class Ranking:
    ids: tuple[str, ...]
    raw: pd.DataFrame  # critérios brutos da etapa 4
    anchors: scales.Anchors
    values: pd.DataFrame  # benefícios fixos em [0, 1]
    outside: dict[str, tuple[Criterion, ...]]  # alternativa → critérios fora das âncoras
    weights: dict[Criterion, float]  # pesos finais (AHP × intent, renormalizados)
    nondominated: tuple[str, ...]
    active: tuple[Criterion, ...]  # colunas que discriminam na matriz relativa
    reference: dict[str, MethodResult]  # pesos do intent
    entropy: dict[str, MethodResult] | None  # pesos 50/50 intent + entropia; None se sem informação
    entropy_weights: dict[Criterion, float] | None
    anchors_sensitivity: dict[str, MethodResult] = field(default_factory=dict)


def _methods(values: np.ndarray, w: np.ndarray, ids) -> dict[str, MethodResult]:
    names = lambda idx: tuple(ids[i] for i in idx)  # noqa: E731
    out = {"mavt": MethodResult(s := mavt_scores(values, w), names(best_set(s)))}
    rel, active = minmax(values, column_tols(values))
    if not active.any():
        tie = tuple(ids)
        flat = np.zeros(len(ids))
        for m in ("relativa", "topsis"):
            out[m] = MethodResult(flat, tie, reason="empate geral: nenhuma coluna discrimina")
        out["vikor"] = MethodResult(flat, tie, tie, "empate geral: nenhuma coluna discrimina")
        return out
    wa = w[active] / w[active].sum()
    ra = rel[:, active]
    out["relativa"] = MethodResult(s := mavt_scores(ra, wa), names(best_set(s)))
    out["topsis"] = MethodResult(s := topsis_scores(ra, wa), names(best_set(s)))
    v = vikor(ra, wa, tol=TOL)
    out["vikor"] = MethodResult(v.q, names(best_set(v.q, maximize=False)), names(v.compromise), v.reason)
    return out


def rank_matrix(raw: pd.DataFrame, anchors: scales.Anchors, weights: dict[Criterion, float],
                n_scenario_cells: int, cell=NOMINAL_CELL) -> Ranking:
    ids = tuple(raw.index)
    raw = raw[list(CRITERIA)]
    rows, outside = [], {}
    for alt in ids:
        v, out = scales.values(raw.loc[alt].to_dict(), anchors)
        rows.append([v[c] for c in CRITERIA])
        if out:
            outside[alt] = out
    values = np.array(rows)
    w = np.array([weights[c] for c in CRITERIA])
    reference = _methods(values, w, ids)
    ent = entropy_weights(values, column_tols(values))
    entropy = None if ent is None else _methods(values, 0.5 * w + 0.5 * ent, ids)
    _, active = minmax(values, column_tols(values))

    sens = {}
    for name, a in (("âncoras largas", scales.wide_anchors(n_scenario_cells, cell=cell)),
                    ("isolamento equidistante", scales.Anchors(anchors.qos_headroom, anchors.resource_prb,
                                                               isolation=dict(scales.ISOLATION_EVEN)))):
        vv = np.array([[scales.values(raw.loc[alt].to_dict(), a)[0][c] for c in CRITERIA] for alt in ids])
        s = mavt_scores(vv, w)
        sens[name] = MethodResult(s, tuple(ids[i] for i in best_set(s)))

    return Ranking(
        ids=ids, raw=raw, anchors=anchors,
        values=pd.DataFrame(values, index=list(ids), columns=list(CRITERIA)),
        outside=outside, weights=weights,
        nondominated=tuple(ids[i] for i in nondominated(raw.to_numpy(float))),
        active=tuple(c for c, a in zip(CRITERIA, active) if a),
        reference=reference, entropy=entropy,
        entropy_weights=None if ent is None else dict(zip(CRITERIA, ent)),
        anchors_sensitivity=sens,
    )


def rank(assessment: Assessment, twin, priorities: Priorities = Priorities(), ahp=REFERENCE_AHP) -> Ranking | None:
    """Ranking das alternativas viáveis; None com zero ou uma viável (regras da etapa 4)."""
    if len(assessment.feasible) < 2:
        return None
    nest = assessment.alternatives.request_nest
    anchors = scales.request_anchors(nest, twin)
    n_cells = len(assessment.alternatives.alternatives[0].before.cells)
    return rank_matrix(assessment.matrix(), anchors, reference_weights(priorities, ahp), n_cells, twin.cell)
