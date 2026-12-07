"""Pesos da etapa 5: AHP sobre melhorias completas, multiplicadores do intent e entropia.

AHP (decisões da etapa 5): o operador compara o valor de melhorias completas
0 → 1 nas escalas de ``mcdm/scales.py``. A matriz de referência da PoC tem
todas as entradas iguais a 1: cinco pesos de 0,20 e CR = 0 ("referência PoC
com pesos iguais"). Os multiplicadores do intent (normal 1,0, high 1,25,
critical 1,5) aplicam-se depois, seguidos de renormalização. O LLM só devolve
rótulos; os números estão aqui.

Entropia (só sensibilidade): por pedido, sobre os benefícios fixos em [0, 1],
antes de qualquer min–max. Proporções pela soma, 0 log 0 = 0, entropia
normalizada por log(m) e informação 1 − E. Uma coluna constante (incluindo
toda zero) tem informação zero. Difere de ``pymcdm.weights.entropy_weights``
1.4.1, que dá entropia 0 a uma coluna com algum zero.
"""

import math
from collections.abc import Mapping, Sequence

import numpy as np

from slicesel.intent.request import Criterion, Priorities, PriorityLabel

CRITERIA: tuple[Criterion, ...] = tuple(Criterion)

MULTIPLIER: dict[PriorityLabel, float] = {
    PriorityLabel.NORMAL: 1.0,
    PriorityLabel.HIGH: 1.25,
    PriorityLabel.CRITICAL: 1.5,
}

# índice aleatório de consistência (Tummala e Ling, 1998), o mesmo do pymcdm 1.4.1
RANDOM_INDEX = (0, 0, 0.5799, 0.8921, 1.1159, 1.2358, 1.3322, 1.3952, 1.4537, 1.4882)

REFERENCE_AHP = np.ones((len(CRITERIA), len(CRITERIA)))  # referência PoC: pesos iguais, CR = 0


def ahp_weights(matrix) -> tuple[np.ndarray, float]:
    """(pesos pelo vetor próprio principal, razão de consistência CR) de uma matriz recíproca."""
    a = np.asarray(matrix, dtype=float)
    n = a.shape[0]
    if a.shape != (n, n) or n < 1:
        raise ValueError("a matriz AHP tem de ser quadrada")
    if np.any(a <= 0) or not np.allclose(a * a.T, 1.0) or not np.allclose(np.diag(a), 1.0):
        raise ValueError("a matriz AHP tem de ser positiva e recíproca, com diagonal 1")
    eigenvalues, vectors = np.linalg.eig(a)
    k = int(np.argmax(eigenvalues.real))
    w = np.abs(vectors[:, k].real)
    w = w / w.sum()
    if n < 3:
        return w, 0.0
    ci = (eigenvalues[k].real - n) / (n - 1)
    return w, float(max(ci, 0.0) / RANDOM_INDEX[n - 1])


def intent_weights(base: Mapping[Criterion, float], priorities: Priorities) -> dict[Criterion, float]:
    """Pesos base × multiplicador do rótulo de cada critério, renormalizados."""
    raw = {c: base[c] * MULTIPLIER[PriorityLabel(getattr(priorities, c.value))] for c in CRITERIA}
    total = sum(raw.values())
    return {c: v / total for c, v in raw.items()}


def reference_weights(priorities: Priorities = Priorities(), ahp=REFERENCE_AHP) -> dict[Criterion, float]:
    w, _ = ahp_weights(ahp)
    return intent_weights(dict(zip(CRITERIA, w)), priorities)


def entropy_information(column: Sequence[float], tol: float) -> float:
    """Informação 1 − E de uma coluna de benefícios ≥ 0; 0 se a coluna for constante (|amplitude| ≤ tol)."""
    x = np.asarray(column, dtype=float)
    m = len(x)
    if m < 2 or x.max() - x.min() <= tol:
        return 0.0
    if np.any(x < 0):
        raise ValueError("a entropia exige valores ≥ 0")
    p = x / x.sum()
    nz = p[p > 0]
    entropy = -float(np.sum(nz * np.log(nz))) / math.log(m)
    return 1.0 - entropy


def entropy_weights(values: np.ndarray, tols: Sequence[float]) -> np.ndarray | None:
    """Pesos de entropia (informação normalizada); None se nenhuma coluna tiver informação."""
    info = np.array([entropy_information(values[:, j], tols[j]) for j in range(values.shape[1])])
    total = info.sum()
    return None if total <= 0 else info / total
