"""MAVT aditivo: score = Σ wⱼ vⱼ, com vⱼ benefícios em [0, 1] (maior é melhor)."""

import numpy as np


def mavt_scores(values: np.ndarray, weights: np.ndarray) -> np.ndarray:
    return np.asarray(values, dtype=float) @ np.asarray(weights, dtype=float)


def minmax(values: np.ndarray, tols) -> tuple[np.ndarray, np.ndarray]:
    """(matriz min–max por coluna, máscara das colunas ativas); colunas constantes ficam a 0 e inativas."""
    v = np.asarray(values, dtype=float)
    lo, hi = v.min(axis=0), v.max(axis=0)
    active = (hi - lo) > np.asarray(tols)
    out = np.zeros_like(v)
    out[:, active] = (v[:, active] - lo[active]) / (hi - lo)[active]
    return out, active
