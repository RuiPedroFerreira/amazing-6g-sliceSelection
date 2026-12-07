"""Distribuições de atraso e agregação das células de um slice.

O KPI de um slice é o percentil da mistura das distribuições das suas células,
ponderada pelo tráfego do slice em cada uma (nunca o máximo das células). Uma
componente ``None`` é atraso infinito (célula saturada ou fluxo perdido).
"""

import math
from collections.abc import Sequence

from scipy import optimize, stats

Component = tuple[float, object | None]  # (peso, distribuição scipy congelada ou None)

_Z90 = stats.norm.ppf(0.9)
_MIN_SIGMA = 1e-9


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

    def gap(x: float) -> float:
        return sum(w * d.cdf(x) for w, d in finite) - q

    low = min(d.ppf(q) for _, d in finite)
    high = max(d.ppf(min(q / finite_weight, 1 - 1e-12)) for _, d in finite)
    if gap(low) >= 0 or high <= low:
        return float(low)
    if gap(high) <= 0:  # arredondamento quando as componentes coincidem
        return float(high)
    return float(optimize.brentq(gap, low, high, xtol=1e-12, rtol=1e-10))
