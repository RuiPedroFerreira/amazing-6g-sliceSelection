"""Twin analítico (preditor): capacidade por célula + fila M/M/1 para o atraso rádio.

Atraso rádio por slice, célula e sentido (etapa 3.1): parte fixa F(tipo, sentido)
(slot TDD, processamento, concessão no UL) mais a espera em fila, exponencial
de média base × ρ/(1 − ρ) (nula sem carga): p90 = F + ln(10) × base × ρ/(1 − ρ).
O p90 rádio do serviço é o pior dos sentidos em que tem tráfego, cada um como
percentil da mistura das células (p95/p99 da fila exponencial: pressuposto não
validado, o UdG/UPC só mede até p90). Transporte: medianas da forma UdG/UPC,
com uma lognormal entre p50 e p90. KPI do slice: percentis da mistura das suas
células, ponderada pelo tráfego. p_violation: risco de o transporte passar o que
sobra da latência depois do p90 rádio previsto (decisão 13; usa-se na etapa 4).
O rádio não tem incerteza: limitação declarada (decisão 14).

Um KPI por serviço (decisão 1 da etapa 4): o do slice (chave ``slice_id``) e o de
cada inquilino (``slice_id/tenant_id``), com o ρ do slice nas células do
serviço, o transporte do tipo do serviço e a latência do seu NEST.
"""

import math
from dataclasses import dataclass, field

from scipy import stats

from slicesel.twin import config
from slicesel.twin.config import CellConfig
from slicesel.twin.delay import lognormal_from_percentiles, mixture_quantile
from slicesel.nest.schema import SliceType
from slicesel.twin.inventory import (
    Service,
    SliceKPI,
    TwinState,
    nominal_per_cell,
    service_demand,
    service_weights,
    utilizations,
)
from slicesel.twin.transport import TransportShape

QUANTILES = (50, 90, 95, 99)
_MIN_SCALE = 1e-9  # fila nula (ρ = 0): só a parte fixa


def traffic_directions(nest) -> tuple[int, ...]:
    """Sentidos (0 = DL, 1 = UL) em que o serviço tem tráfego; DL se não tiver nenhum."""
    nominal = nominal_per_cell(nest)
    return tuple(i for i in (0, 1) if nominal[i] > 0) or (0,)


def mm1_percentile(mean: float, q: float) -> float:
    """Percentil q do tempo de permanência de uma M/M/1 (exponencial)."""
    return -math.log(1 - q) * mean


@dataclass(frozen=True)
class AnalyticTwin:
    transport: TransportShape
    cell: CellConfig = field(default_factory=CellConfig)
    radio_base_ms: float = config.RADIO_BASE_MS
    radio_fixed_ms: dict[SliceType, tuple[float, float]] = field(
        default_factory=lambda: dict(config.RADIO_FIXED_MS)
    )

    def radio_delay(self, fixed_ms: float, rho: float):
        """Distribuição do atraso rádio numa célula: F + exponencial de média base × ρ/(1 − ρ)."""
        if rho >= 1:
            return None
        return stats.expon(loc=fixed_ms, scale=max(self.radio_base_ms * rho / (1 - rho), _MIN_SCALE))

    def predict(self, state: TwinState) -> dict[str, SliceKPI]:
        rho = {c: utilizations(state, c, self.cell) for c in state.cells}
        result = {}
        for s in state.slices:
            for sv in s.services:
                result[sv.service_id] = self._service(sv, {c: rho[c][s.slice_id] for c in sv.nest.area})
        return result

    def _service(self, sv: Service, per_cell_rho: dict[int, tuple[float, float]]) -> SliceKPI:
        nest = sv.nest
        weights = service_weights(nest, service_demand(nest, sv.profile))
        dirs = traffic_directions(nest)
        fixed = self.radio_fixed_ms[nest.slice_type]
        per_cell = {c: max(rho[i] for i in dirs) for c, rho in per_cell_rho.items()}
        radio = {i: [(weights[c], self.radio_delay(fixed[i], rho[i])) for c, rho in per_cell_rho.items()]
                 for i in dirs}
        t50, t90 = self.transport.predict(nest.slice_type, len(nest.area))
        transport = [(weights[c], lognormal_from_percentiles(t50, t90)) for c in nest.area]
        r = {q: max(mixture_quantile(radio[i], q / 100) for i in dirs) for q in QUANTILES}
        t = {q: mixture_quantile(transport, q / 100) for q in (50, 90)}
        return SliceKPI(
            slice_id=sv.service_id,
            utilization=max(per_cell.values()),
            radio_p50_ms=r[50],
            radio_p90_ms=r[90],
            radio_p95_ms=r[95],
            radio_p99_ms=r[99],
            transport_p50_ms=t[50],
            transport_p90_ms=t[90],
            latency_p90_ms=r[90] + t[90],
            target_latency_ms=nest.latency_ms,
            p_violation=self.transport.p_exceed(nest.slice_type, len(nest.area), nest.latency_ms - r[90]),
            per_cell_utilization=per_cell,
            per_cell_rho=per_cell_rho,
        )
