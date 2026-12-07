"""VIKOR (Opricovic e Tzeng, 2004) e o conjunto de compromisso.

Perdas relativas aos melhores valores observados de uma matriz de benefícios:
S = Σ wⱼ (f*ⱼ − fᵢⱼ)/(f*ⱼ − f⁻ⱼ), R = maxⱼ do mesmo termo,
Q = v (S − S*)/(S⁻ − S*) + (1 − v)(R − R*)/(R⁻ − R*), v = 0,5. Menor é melhor.
Um critério ou um termo S/R com amplitude zero contribui zero (o pymcdm 1.4.1
recusa critérios constantes e divide por zero em S/R).

Compromisso (decisões da etapa 5): vantagem aceitável Q(a₂) − Q(a₁) ≥ DQ,
DQ = 1/(m − 1), e estabilidade (a₁ também o melhor em S ou em R). Se falhar a
vantagem: todos com Q − Q_min < DQ. Se falhar só a estabilidade: a₁ e os
segundos. Empate no Q mínimo: inclui todos os primeiros. Igualdades com a
tolerância dada.
"""

from dataclasses import dataclass

import numpy as np

V = 0.5


@dataclass(frozen=True)
class VikorResult:
    s: np.ndarray
    r: np.ndarray
    q: np.ndarray
    compromise: tuple[int, ...]  # índices das linhas
    reason: str


def _scaled(x: np.ndarray) -> np.ndarray:
    span = x.max() - x.min()
    return (x - x.min()) / span if span > 0 else np.zeros_like(x)


def vikor(matrix: np.ndarray, weights: np.ndarray, v: float = V, tol: float = 1e-9) -> VikorResult:
    f = np.asarray(matrix, dtype=float)
    w = np.asarray(weights, dtype=float)
    best, worst = f.max(axis=0), f.min(axis=0)
    span = best - worst
    loss = np.divide(best - f, span, out=np.zeros_like(f), where=span > 0) * w
    s, r = loss.sum(axis=1), loss.max(axis=1)
    q = v * _scaled(s) + (1 - v) * _scaled(r)
    compromise, reason = compromise_set(s, r, q, tol)
    return VikorResult(s, r, q, compromise, reason)


def _near(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def compromise_set(s, r, q, tol: float = 1e-9) -> tuple[tuple[int, ...], str]:
    m = len(q)
    if m == 1:
        return (0,), "uma só alternativa"
    dq = 1 / (m - 1)
    order = sorted(range(m), key=lambda i: q[i])
    q_min = q[order[0]]
    firsts = [i for i in order if _near(q[i], q_min, tol)]
    a1, a2 = order[0], order[1]
    gap = q[a2] - q_min
    advantage = gap >= dq or _near(gap, dq, tol)
    stable = any(_near(s[i], s.min(), tol) or _near(r[i], r.min(), tol) for i in firsts)
    if len(firsts) > 1:
        within = [i for i in order if q[i] - q_min < dq and not _near(q[i] - q_min, dq, tol)]
        return tuple(sorted(set(firsts) | set(within))), "empate no Q mínimo"
    if not advantage:
        within = [i for i in order if q[i] - q_min < dq and not _near(q[i] - q_min, dq, tol)]
        return tuple(sorted(within)), f"sem vantagem aceitável (Q(a2) − Q(a1) = {gap:.4g} < DQ = {dq:.4g})"
    if not stable:
        q2 = q[a2]
        seconds = [i for i in order if _near(q[i], q2, tol)]
        return tuple(sorted({a1, *seconds})), "sem estabilidade (a1 não é o melhor em S nem em R)"
    return (a1,), "vantagem aceitável e estável"
