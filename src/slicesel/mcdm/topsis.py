"""TOPSIS sobre uma matriz de benefícios já normalizada (min–max por pedido).

Distância euclidiana aos ideais observados depois da ponderação; maior é
melhor. É a convenção de ``pymcdm.methods.TOPSIS`` (normalização min–max) com
a matriz já normalizada.
"""

import numpy as np


def topsis_scores(matrix: np.ndarray, weights: np.ndarray) -> np.ndarray:
    weighted = np.asarray(matrix, dtype=float) * np.asarray(weights, dtype=float)
    best, worst = weighted.max(axis=0), weighted.min(axis=0)
    d_best = np.sqrt(((weighted - best) ** 2).sum(axis=1))
    d_worst = np.sqrt(((weighted - worst) ** 2).sum(axis=1))
    total = d_best + d_worst
    return np.divide(d_worst, total, out=np.full(len(total), 0.5), where=total > 0)
