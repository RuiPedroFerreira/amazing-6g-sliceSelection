"""Estado "verdadeiro" (gerador). Nenhum preditor importa este módulo.

Difere do twin analítico em (CLAUDE.md, decisão 8 da etapa 3):
(a) parâmetros escondidos centrados no preditor, sem viés sistemático:
    eficiência espetral por célula × U(0,8; 1,2) e base de escalonamento
    × U(0,8; 1,2). BIASED_RADIO_BASE = U(1,1; 1,5) torna o preditor otimista
    por construção: fica só para a sensibilidade da etapa 9. O fundo em Mbps
    é nominal. A sua contribuição para a ocupação DL de uma célula partilhada
    sem outras reservas é u/eficiência. Para U(0,8; 1,2), E[1/eficiência] ≈ 1,01366;
(b) atraso rádio: parte fixa F de cada célula = F × U(0,8; 1,2) (etapa 3.1,
    centrada, sem viés), mais a fila com cauda mais pesada que a exponencial
    (gama, forma 0,5, de média base × ρ/(1 − ρ)), por sentido;
(c) atividade sorteada em torno do fator (lognormal de média 1), sem passar o
    máximo do NEST;
(d) transporte: fluxos saudáveis reais do UdG/UPC reamostrados, um por célula
    (cada célula tem o seu backhaul), mais o evento de perda total.
KPI do slice: percentis da mistura das células, ponderada pelo tráfego.
Um KPI por serviço, como no preditor (inquilinos da etapa 4); a atividade e o
transporte sorteiam-se por serviço, pela ordem do estado.
"""

import hashlib
import math
from dataclasses import dataclass

import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from scipy import stats

from slicesel.twin import config
from slicesel.twin.config import CellConfig
from slicesel.twin.delay import end_to_end_p90, lognormal_from_percentiles, mixture_quantile
from slicesel.twin.inventory import (
    NOMINAL_CELL,
    SliceKPI,
    TwinState,
    service_demand,
    service_weights,
    slice_demand,
    traffic_directions,
    utilizations,
)
from slicesel.twin.transport import TransportShape


UNBIASED_RADIO_BASE = (0.8, 1.2)
BIASED_RADIO_BASE = (1.1, 1.5)  # só para a sensibilidade (etapa 9)


HIDDEN_STREAM = 1  # separates the hidden truth from the inventory draws of the same seed


class HiddenParams(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    se_factor: dict[int, float]
    radio_base_ms: float = Field(gt=0)
    activity_sigma: float = Field(default=0.2, ge=0)
    radio_gamma_shape: float = Field(default=0.5, gt=0, lt=1)  # < 1: cauda mais pesada que a exponencial
    fixed_factor: dict[int, float] = Field(default_factory=dict)  # F da célula = F × fator (1 se faltar)

    @classmethod
    def draw(cls, cells, seed: int, radio_base_range: tuple[float, float] = UNBIASED_RADIO_BASE) -> "HiddenParams":
        # Own stream: scenarios.generate_scenario draws the inventory from default_rng(seed).
        rng = np.random.default_rng([seed, HIDDEN_STREAM])
        cells = sorted(cells)
        factors = rng.uniform(0.8, 1.2, size=len(cells))
        base = float(config.RADIO_BASE_MS * rng.uniform(*radio_base_range))
        fixed = rng.uniform(0.8, 1.2, size=len(cells))
        return cls(
            se_factor={c: float(f) for c, f in zip(cells, factors)},
            radio_base_ms=base,
            fixed_factor={c: float(f) for c, f in zip(cells, fixed)},
        )


@dataclass(frozen=True)
class TruthModel:
    hidden: HiddenParams
    transport: TransportShape

    def _radio(self, fixed_ms: float, rho: float):
        """F da célula + fila gama de média base × ρ/(1 − ρ); None se saturada."""
        if rho >= 1:
            return None
        a = self.hidden.radio_gamma_shape
        mean = max(self.hidden.radio_base_ms * rho / (1 - rho), 1e-9)
        return stats.gamma(a, loc=fixed_ms, scale=mean / a)

    def observe(self, state: TwinState, rng: np.random.Generator, *, paired_key: tuple[int, ...] | None = None,
                overhead: float = 0.14, wide_embb: bool = False) -> dict[str, SliceKPI]:
        """Optional independent streams keep shared services paired after admission or migration."""
        state = state.at(state.time)

        def stream(service_id, cell=0):
            if paired_key is None:
                return rng
            name = service_id.rsplit("/", 1)[-1].encode()
            key = int.from_bytes(hashlib.blake2b(name, digest_size=8).digest(), "little")
            return np.random.default_rng([*paired_key, key, cell])

        sigma = self.hidden.activity_sigma
        activity = {
            sv.service_id: float(np.exp(stream(sv.service_id).normal(-sigma**2 / 2, sigma))) if sigma > 0 else 1.0
            for s in state.slices
            for sv in s.services
        }
        demands = {s.slice_id: slice_demand(s, activity) for s in state.slices}
        rho = {
            c: utilizations(state, c, CellConfig(se_factor=self.hidden.se_factor.get(c, 1.0), overhead=overhead), demands,
                            background_cell=NOMINAL_CELL)
            for c in state.cells
        }
        result = {}
        for s in state.slices:
            for sv in s.services:
                nest = sv.nest
                weights = service_weights(nest, service_demand(nest, sv.profile, activity[sv.service_id]))
                dirs = traffic_directions(nest)
                fixed = config.RADIO_FIXED_MS[nest.slice_type]
                per_cell_rho = {c: rho[c][s.slice_id] for c in nest.area}
                per_cell = {c: max(r[i] for i in dirs) for c, r in per_cell_rho.items()}
                def fixed_delay(cell, direction):
                    factor = self.hidden.fixed_factor.get(cell, 1.0)
                    if wide_embb and nest.slice_type.value == "eMBB":
                        low, high = ((5., 10.), (8., 20.))[direction]
                        return low + (factor - 0.8) / 0.4 * (high - low)
                    return fixed[direction] * factor

                radio = {
                    i: [(weights[c], self._radio(fixed_delay(c, i), r[i]))
                        for c, r in per_cell_rho.items()]
                    for i in dirs
                }
                transport, lost = [], False
                for c in nest.area:  # um backhaul por célula
                    t50, t90 = self.transport.sample(nest.slice_type, stream(sv.service_id, c))
                    lost |= math.isinf(t90)
                    transport.append((weights[c], None if math.isinf(t90) else lognormal_from_percentiles(t50, t90)))
                r = {q: max(mixture_quantile(radio[i], q / 100) for i in dirs) for q in (50, 90, 95, 99)}
                t = {q: mixture_quantile(transport, q / 100) for q in (50, 90)}
                result[sv.service_id] = SliceKPI(
                    slice_id=sv.service_id,
                    utilization=max(per_cell.values()),
                    radio_p50_ms=r[50],
                    radio_p90_ms=r[90],
                    radio_p95_ms=r[95],
                    radio_p99_ms=r[99],
                    transport_p50_ms=t[50],
                    transport_p90_ms=t[90],
                    latency_p90_ms=max(end_to_end_p90(radio[i], transport) for i in dirs),
                    target_latency_ms=nest.latency_ms,
                    lost=lost,
                    per_cell_utilization=per_cell,
                    per_cell_rho=per_cell_rho,
                )
        return result
