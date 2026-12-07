"""Distribuições de atraso e agregação das células de um slice.

O KPI de um slice é o percentil da mistura das distribuições das suas células,
ponderada pelo tráfego do slice em cada uma (nunca o máximo das células). Uma
componente ``None`` é atraso infinito (célula saturada ou fluxo perdido).
"""

import math
from collections.abc import Sequence
from functools import lru_cache

import numpy as np
from scipy import optimize, special, stats

Component = tuple[float, object | None]  # (peso, distribuição scipy congelada ou None)

_Z90 = stats.norm.ppf(0.9)
_MIN_SIGMA = 1e-9


@lru_cache(maxsize=512)
def lognormal_from_percentiles(p50: float, p90: float):
    """Lognormal que passa pelos p50 e p90 medidos (pressuposto entre percentis)."""
    sigma = max(math.log(p90 / p50) / _Z90, _MIN_SIGMA)
    return stats.lognorm(s=sigma, scale=p50)


def _key(d) -> tuple | None:
    if d is None:
        return None
    return (d.dist.name, d.args, tuple(sorted(d.kwds.items())))


def mixture_quantile(components: Sequence[Component], q: float) -> float:
    # junta componentes iguais (p. ex. o transporte previsto, igual em todas as células)
    merged: dict = {}
    for w, d in components:
        key = _key(d)
        weight, dist = merged.get(key, (0.0, d))
        merged[key] = (weight + w, dist)
    components = [(w, d) for w, d in merged.values() if w > 0]
    total = sum(w for w, _ in components)
    # massa infinita comparada com os pesos brutos, sem normalizar (revisão externa, ponto 1):
    # 18 células finitas e 2 saturadas com pesos iguais dão exatamente 10 % de massa infinita,
    # e a soma normalizada dos pesos finitos (0,9000000000000002) escondia-o
    raw_finite = sum(w for w, d in components if d is not None)
    if raw_finite <= q * total:
        return math.inf
    finite = [(w / total, d) for w, d in components if d is not None]
    finite_weight = raw_finite / total
    if len(finite) == 1 and finite_weight == 1:
        return float(finite[0][1].ppf(q))

    # As células de um sentido partilham a família. Avaliar a CDF e
    # os limites em bloco evita uma chamada scipy por célula a cada iteração.
    distributions = [d for _, d in finite]
    weights = np.array([w for w, _ in finite])
    family = distributions[0].dist.name
    upper_q = min(q / finite_weight, 1 - 1e-12)
    if family in {"expon", "gamma", "lognorm"} and all(d.dist.name == family for d in distributions):
        # No modelo, forma (se existir) vem antes de loc e scale, como em scipy.stats.
        shape_names = distributions[0].dist.shapes.split(", ") if distributions[0].dist.shapes else []
        names = [*shape_names, "loc", "scale"]
        params = [{"loc": 0.0, "scale": 1.0, **dict(zip(names, d.args)), **d.kwds} for d in distributions]
        loc, scale = (np.array([p[name] for p in params]) for name in ("loc", "scale"))
        shapes = tuple(np.array([p[name] for p in params]) for name in shape_names)
        dist = distributions[0].dist
        low = np.min(dist.ppf(q, *shapes, loc=loc, scale=scale))
        high = np.max(dist.ppf(upper_q, *shapes, loc=loc, scale=scale))

        def gap(x):
            return float(np.dot(weights, dist.cdf(x, *shapes, loc=loc, scale=scale))) - q
    else:
        def gap(x):
            return sum(w * d.cdf(x) for w, d in finite) - q

        low = min(d.ppf(q) for _, d in finite)
        high = max(d.ppf(upper_q) for _, d in finite)
    if gap(low) >= 0 or high <= low:
        return float(low)
    if gap(high) <= 0:  # arredondamento quando as componentes coincidem
        return float(high)
    return float(optimize.brentq(gap, low, high, xtol=1e-12, rtol=1e-10))


@lru_cache(maxsize=4)
def _quadrature(order: int):
    nodes, weights = special.roots_legendre(order)
    # A mudança u = BetaCDF(3,3)(v) concentra nós junto a ambas as caudas,
    # incluindo a transição estreita que ocorre com filas quase nulas.
    v = (nodes + 1) / 2
    density_weights = weights * 15 * v**2 * (1 - v)**2
    return special.betainc(3, 3, v), density_weights / np.sum(density_weights)


def end_to_end_p90(radio: Sequence[Component], transport: Sequence[Component], order: int = 96) -> float:
    """P90 de R + T. Cada par partilha uma célula e é independente dentro dela.

    Para cada x, integrar a CDF da fila sobre os quantis do transporte que
    cabem em x − F. Isso conserva a massa mesmo com uma fila quase nula.
    Uma célula perdida ou saturada contribui zero para qualquer CDF finita.
    """
    pairs = [(w, r, t) for (w, r), (_, t) in zip(radio, transport, strict=True) if w > 0]
    total = math.fsum(w for w, _, _ in pairs)
    finite = [(w, r, t) for w, r, t in pairs if r is not None and t is not None]
    lost_mass = math.fsum(w for w, r, t in pairs if r is None or t is None)
    if not finite or 10 * lost_mass >= total or math.isclose(10 * lost_mass, total, rel_tol=1e-15):
        return math.inf

    weights = np.array([w / total for w, _, _ in finite])
    fixed = np.array([r.kwds["loc"] for _, r, _ in finite])
    scale = np.array([r.kwds["scale"] for _, r, _ in finite])[:, None]
    shape = None
    if finite[0][1].dist.name == "gamma":
        shape = np.array([r.args[0] for _, r, _ in finite])[:, None]
    median = np.array([t.kwds["scale"] for _, _, t in finite])
    sigma = np.array([t.kwds["s"] for _, _, t in finite])
    nodes, quadrature_weights = _quadrature(order)

    def gap(x):
        remaining = np.maximum(x - fixed, 0)
        with np.errstate(divide="ignore"):
            prob = special.ndtr(np.log(remaining / median) / sigma)
        delays = median[:, None] * np.exp(sigma[:, None] * special.ndtri(prob[:, None] * nodes))
        budget = np.maximum(remaining[:, None] - delays, 0) / scale
        cdf = -np.expm1(-budget) if shape is None else special.gammainc(shape, budget)
        return float(np.sum(weights * prob * np.sum(cdf * quadrature_weights, axis=1))) - 0.9

    high = float(np.max(fixed + median + scale[:, 0]))
    while gap(high) < 0:
        high *= 2
    return float(optimize.brentq(gap, 0, high, xtol=1e-10))
