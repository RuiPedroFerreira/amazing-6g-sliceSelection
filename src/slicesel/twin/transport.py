"""Forma do atraso de transporte, tirada do UdG/UPC (Zenodo 10610616, CC BY 4.0).

Decisões da etapa 3:
- sem curva de carga: o dataset foi gerado com controlo de admissão e nenhuma
  medida de ocupação explica o atraso;
- só o regime saudável (perda ≤ 1 %) dá a forma e é reamostrado: cerca de 76 %
  dos fluxos do UdG/UPC têm mais perda, e 10–15 % estão em colapso;
- as perdas totais não se apagam: entram como evento à parte, com a sua
  probabilidade empírica por tipo, e dão atraso infinito (violação).

Forma: p50 e p90 de cada fluxo saudável divididos pela mediana do p50 do seu
tipo. Escala (decisão 15): por tipo, min(TRANSPORT_MEDIAN_FRACTION × orçamento /
mediana; orçamento / p90 previsto da mistura de SCALE_REFERENCE_CELLS células),
para que o transporte previsto caiba no seu orçamento. É a mesma no gerador
(``sample``) e no preditor (``predict``), por isso não cria viés.

Preditor (decisão 10b): o p50 e o p90 da **mistura** de fluxos saudáveis de um
slice com n células (um fluxo por célula, pesos iguais, lognormal entre p50 e
p90 de cada fluxo), por Monte Carlo para o número **real** de células (revisão
externa, ponto 1): MIXTURE_SIZES calculam-se antecipadamente e os outros
tamanhos na primeira vez que são pedidos, com seed fixa por (tipo, n), e ficam
em cache; a previsão é a mediana das réplicas. A mediana das razões
de um só fluxo ignorava a cauda, que domina o p90 de um slice com várias células.
É uma estatística dos dados, não o código do gerador (twin/truth.py).

Decisão 13: guarda-se também o p90 de cada réplica, para o risco
``p_exceed`` (fração das réplicas acima de um limiar). Nunca se usa um
percentil mais alto das réplicas como estimativa pontual.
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
SCALE_REFERENCE_CELLS = 9  # zona 3×3 (decisão 15)
_Z90 = float(stats.norm.ppf(0.9))

# tipo → n.º de células → (p50n, p90n, p90n de cada réplica, ordenados)
Mixture = dict[str, dict[int, tuple[float, float, tuple[float, ...]]]]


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


def _mixture_entry(rows: np.ndarray, n: int, replicates: int, rng: np.random.Generator):
    draw = rows[rng.integers(len(rows), size=(replicates, n))]
    p50 = np.median(mixture_quantiles(draw[..., 0], draw[..., 1], 0.5))
    p90s = np.sort(mixture_quantiles(draw[..., 0], draw[..., 1], 0.9))
    return float(p50), float(np.median(p90s)), tuple(float(x) for x in p90s)


def _mixture_table(pairs: dict[str, np.ndarray], sizes, replicates: int, seed: int) -> Mixture:
    rng = np.random.default_rng(seed)
    return {t: {int(n): _mixture_entry(pairs[t], int(n), replicates, rng) for n in sizes} for t in sorted(pairs)}


def _extra_seed(seed: int, slice_type: str, n: int) -> list[int]:
    """Seed de um tamanho fora de MIXTURE_SIZES: fixa por (tipo, n), não depende da ordem dos pedidos."""
    return [seed, n, *slice_type.encode()]


@dataclass(frozen=True)
class TransportShape:
    healthy: pd.DataFrame  # slice_type, p50n, p90n
    p_lost: dict[str, float]  # probabilidade de perda total, por tipo
    healthy_fraction: dict[str, float]
    mixture: Mixture | None = None  # preditor (decisão 10b); ver with_mixture()
    replicates: int = MIXTURE_REPLICATES
    seed: int = MIXTURE_SEED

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
        return replace(self, mixture=_mixture_table(self._by_type, sizes, replicates, seed),
                       replicates=replicates, seed=seed)

    def with_p_lost(self, p_lost: dict[str, float]) -> "TransportShape":
        return replace(self, p_lost={**self.p_lost, **p_lost})

    def _scale(self, slice_type: SliceType) -> float:
        return self.scale_rule(slice_type)[0]

    def scale_rule(self, slice_type: SliceType) -> tuple[float, str]:
        """(escala em ms por unidade da forma, regra ativa: "mediana" ou "p90"), decisão 15.

        Na forma, a mediana do p50 do tipo vale 1; o p90 é o da mistura de
        SCALE_REFERENCE_CELLS células (mediana das réplicas).
        """
        budget = config.TRANSPORT_BUDGET_MS[slice_type].value
        by_median = config.TRANSPORT_MEDIAN_FRACTION * budget
        by_p90 = budget / self._mixture_entry(slice_type, SCALE_REFERENCE_CELLS)[1]
        return (by_median, "mediana") if by_median <= by_p90 else (by_p90, "p90")

    def predict(self, slice_type: SliceType, n_cells: int) -> tuple[float, float]:
        """(p50, p90) em ms da mistura de ``n_cells`` fluxos saudáveis, escalados."""
        r50, r90, _ = self._mixture_entry(slice_type, n_cells)
        return r50 * self._scale(slice_type), r90 * self._scale(slice_type)

    def p_exceed(self, slice_type: SliceType, n_cells: int, threshold_ms: float) -> float:
        """Fração das réplicas Monte Carlo cujo p90 da mistura passa ``threshold_ms`` (decisão 13)."""
        replicates = np.asarray(self._mixture_entry(slice_type, n_cells)[2]) * self._scale(slice_type)
        if not threshold_ms > 0:
            return 1.0
        return float(np.mean(replicates > threshold_ms))

    def risk_index(self, slice_type: SliceType, n_cells: int, threshold_ms: float) -> float:
        """Índice aditivo no regime saudável, combinado com perda total em qualquer célula."""
        healthy_risk = self.p_exceed(slice_type, n_cells, threshold_ms)
        loss = self.p_lost.get(str(slice_type), 0.0)
        if loss == 1:
            return 1.0
        any_loss = -math.expm1(n_cells * math.log1p(-loss))
        return healthy_risk + (1 - healthy_risk) * any_loss

    def _mixture_entry(self, slice_type: SliceType, n_cells: int):
        if self.mixture is None:
            raise ValueError("sem tabela de mistura: usar with_mixture()")
        t = str(slice_type)
        sizes = self.mixture.get(t)
        if not sizes:
            raise KeyError(f"sem forma de transporte para {slice_type}")
        n = int(n_cells)
        if n < 1:
            raise ValueError("n_cells tem de ser ≥ 1")
        if n not in sizes:  # cache: a tabela é deste objeto (with_mixture/load criam uma nova)
            rng = np.random.default_rng(_extra_seed(self.seed, t, n))
            sizes[n] = _mixture_entry(self._by_type[t], n, self.replicates, rng)
        return sizes[n]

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
        if mixture is None or any(len(v) != 3 for d in mixture.values() for v in d.values()):
            return shape.with_mixture()  # ficheiro anterior às decisões 10b/13
        return replace(
            shape,
            mixture={t: {int(n): (v[0], v[1], tuple(v[2])) for n, v in d.items()} for t, d in mixture.items()},
        )
