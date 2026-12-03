"""Forma do atraso de transporte, tirada do UdG/UPC (Zenodo 10610616, CC BY 4.0).

Decisões da etapa 3:
- sem curva de carga: o dataset foi gerado com controlo de admissão e nenhuma
  medida de ocupação explica o atraso;
- só o regime saudável (perda ≤ 1 %) dá a forma e é reamostrado: cerca de 76 %
  dos fluxos do UdG/UPC têm mais perda, e 10–15 % estão em colapso;
- as perdas totais não se apagam: entram como evento à parte, com a sua
  probabilidade empírica por tipo, e dão atraso infinito (violação).

Forma: p50 e p90 de cada fluxo saudável divididos pela mediana do p50 do seu
tipo; a mediana corresponde a TRANSPORT_MEDIAN_FRACTION × orçamento do tipo.

Preditor (decisão 10b): o p50 e o p90 da **mistura** de fluxos saudáveis de um
slice com n células (um fluxo por célula, pesos iguais, lognormal entre p50 e
p90 de cada fluxo), calculados antecipadamente por Monte Carlo para
MIXTURE_SIZES células; a previsão é a mediana das réplicas. A mediana das razões
de um só fluxo ignorava a cauda, que domina o p90 de um slice com várias células.
É uma estatística dos dados, não o código do gerador (twin/truth.py).
"""

import json
import math
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import special, stats

from slicesel.nest.schema import SliceType
from slicesel.twin import config

HEALTHY_MAX_LOSS = 0.01
MIXTURE_SIZES = (9, 25)  # células das zonas com nome (3×3 e 5×5)
MIXTURE_REPLICATES = 4000
MIXTURE_SEED = 0
_Z90 = float(stats.norm.ppf(0.9))

Mixture = dict[str, dict[int, tuple[float, float]]]  # tipo → n.º de células → (p50n, p90n)


def mixture_quantiles(p50: np.ndarray, p90: np.ndarray, q: float) -> np.ndarray:
    """Quantil q da mistura de lognormais com pesos iguais, por linha (réplicas × células).

    Mesmo pressuposto de delay.lognormal_from_percentiles, vetorizado: bisseção em log.
    """
    mu = np.log(p50)
    sigma = np.maximum((np.log(p90) - mu) / _Z90, 1e-9)
    lo = np.log(p50.min(axis=1)) + sigma.max() * -10
    hi = np.log(p90.max(axis=1)) + sigma.max() * 10
    for _ in range(80):
        mid = (lo + hi) / 2
        cdf = special.ndtr((mid[:, None] - mu) / sigma).mean(axis=1)
        below = cdf < q
        lo = np.where(below, mid, lo)
        hi = np.where(below, hi, mid)
    return np.exp((lo + hi) / 2)


def _mixture_table(pairs: dict[str, np.ndarray], sizes, replicates: int, seed: int) -> Mixture:
    rng = np.random.default_rng(seed)
    table: Mixture = {}
    for t in sorted(pairs):
        rows = pairs[t]
        table[t] = {}
        for n in sizes:
            draw = rows[rng.integers(len(rows), size=(replicates, n))]
            p50 = np.median(mixture_quantiles(draw[..., 0], draw[..., 1], 0.5))
            p90 = np.median(mixture_quantiles(draw[..., 0], draw[..., 1], 0.9))
            table[t][int(n)] = (float(p50), float(p90))
    return table


@dataclass(frozen=True)
class TransportShape:
    healthy: pd.DataFrame  # slice_type, p50n, p90n
    p_lost: dict[str, float]  # probabilidade de perda total, por tipo
    healthy_fraction: dict[str, float]
    mixture: Mixture | None = None  # preditor (decisão 10b); ver with_mixture()

    @property
    def ratios(self) -> dict[str, tuple[float, float]]:
        return {
            str(t): (float(g.p50n.median()), float(g.p90n.median()))
            for t, g in self.healthy.groupby("slice_type")
        }

    @classmethod
    def from_flows(cls, flows: pd.DataFrame) -> "TransportShape":
        """``flows``: colunas do carregador UdG (slice_type, delay_*, pkts_gen, pkts_drop)."""
        flows = flows.reset_index(drop=True)
        types = flows.slice_type.astype(str)
        lost = flows.delay_p50_s.isna()
        healthy = ~lost & (flows.pkts_drop <= HEALTHY_MAX_LOSS * flows.pkts_gen)
        median = flows[healthy].groupby(types[healthy]).delay_p50_s.median()
        scale = types[healthy].map(median)
        table = pd.DataFrame(
            {
                "slice_type": types[healthy],
                "p50n": flows.delay_p50_s[healthy] / scale,
                "p90n": flows.delay_p90_s[healthy] / scale,
            }
        ).reset_index(drop=True)
        count = types.value_counts()
        return cls(
            healthy=table,
            p_lost={t: float(lost[types == t].sum() / n) for t, n in count.items()},
            healthy_fraction={t: float(healthy[types == t].sum() / n) for t, n in count.items()},
        ).with_mixture()

    @cached_property
    def _by_type(self) -> dict[str, np.ndarray]:
        """Pares (p50n, p90n) por tipo, para sortear sem filtrar a tabela."""
        return {str(t): g[["p50n", "p90n"]].to_numpy() for t, g in self.healthy.groupby("slice_type")}

    def with_mixture(
        self, sizes=MIXTURE_SIZES, replicates: int = MIXTURE_REPLICATES, seed: int = MIXTURE_SEED
    ) -> "TransportShape":
        """Calcula o p50/p90 previsto da mistura de fluxos saudáveis (Monte Carlo, seed fixa)."""
        return replace(self, mixture=_mixture_table(self._by_type, sizes, replicates, seed))

    def with_p_lost(self, p_lost: dict[str, float]) -> "TransportShape":
        return replace(self, p_lost={**self.p_lost, **p_lost})

    def _scale(self, slice_type: SliceType) -> float:
        return config.TRANSPORT_MEDIAN_FRACTION * config.TRANSPORT_BUDGET_MS[slice_type].value

    def predict(self, slice_type: SliceType, n_cells: int) -> tuple[float, float]:
        """(p50, p90) em ms da mistura de ``n_cells`` fluxos saudáveis, escalados.

        Usa o tamanho calculado mais próximo de ``n_cells`` (MIXTURE_SIZES).
        """
        if self.mixture is None:
            raise ValueError("sem tabela de mistura: usar with_mixture()")
        sizes = self.mixture.get(str(slice_type))
        if not sizes:
            raise KeyError(f"sem forma de transporte para {slice_type}")
        n = min(sizes, key=lambda k: (abs(k - n_cells), k))
        r50, r90 = sizes[n]
        return r50 * self._scale(slice_type), r90 * self._scale(slice_type)

    def sample(self, slice_type: SliceType, rng: np.random.Generator) -> tuple[float, float]:
        """(p50, p90) em ms de um fluxo saudável sorteado; infinito se houver perda total."""
        rows = self._by_type.get(str(slice_type))
        if rows is None:
            raise KeyError(f"sem fluxos de transporte para {slice_type}")
        if rng.random() < self.p_lost.get(str(slice_type), 0.0):
            return math.inf, math.inf
        p50n, p90n = rows[int(rng.integers(len(rows)))]
        return float(p50n) * self._scale(slice_type), float(p90n) * self._scale(slice_type)

    def save(self, path: Path) -> None:
        self.healthy.to_csv(path, index=False)
        meta = {"p_lost": self.p_lost, "healthy_fraction": self.healthy_fraction, "mixture": self.mixture}
        Path(f"{path}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "TransportShape":
        meta = json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))
        shape = cls(pd.read_csv(path, dtype={"slice_type": str}), meta["p_lost"], meta["healthy_fraction"])
        mixture = meta.get("mixture")
        if mixture is None:  # ficheiro anterior à decisão 10b
            return shape.with_mixture()
        return replace(shape, mixture={t: {int(n): tuple(v) for n, v in d.items()} for t, d in mixture.items()})
