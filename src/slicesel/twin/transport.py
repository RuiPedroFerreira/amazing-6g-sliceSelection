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
"""

import json
import math
from dataclasses import dataclass, replace
from functools import cached_property
from pathlib import Path

import numpy as np
import pandas as pd

from slicesel.nest.schema import SliceType
from slicesel.twin import config

HEALTHY_MAX_LOSS = 0.01


@dataclass(frozen=True)
class TransportShape:
    healthy: pd.DataFrame  # slice_type, p50n, p90n
    p_lost: dict[str, float]  # probabilidade de perda total, por tipo
    healthy_fraction: dict[str, float]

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
        )

    @cached_property
    def _by_type(self) -> dict[str, np.ndarray]:
        """Pares (p50n, p90n) por tipo, para sortear sem filtrar a tabela."""
        return {str(t): g[["p50n", "p90n"]].to_numpy() for t, g in self.healthy.groupby("slice_type")}

    def with_p_lost(self, p_lost: dict[str, float]) -> "TransportShape":
        return replace(self, p_lost={**self.p_lost, **p_lost})

    def _scale(self, slice_type: SliceType) -> float:
        return config.TRANSPORT_MEDIAN_FRACTION * config.TRANSPORT_BUDGET_MS[slice_type].value

    def predict(self, slice_type: SliceType) -> tuple[float, float]:
        """(p50, p90) em ms: as medianas da forma, escaladas."""
        ratios = self.ratios
        if str(slice_type) not in ratios:
            raise KeyError(f"sem forma de transporte para {slice_type}")
        r50, r90 = ratios[str(slice_type)]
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
        meta = {"p_lost": self.p_lost, "healthy_fraction": self.healthy_fraction}
        Path(f"{path}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "TransportShape":
        meta = json.loads(Path(f"{path}.json").read_text(encoding="utf-8"))
        return cls(pd.read_csv(path, dtype={"slice_type": str}), meta["p_lost"], meta["healthy_fraction"])
