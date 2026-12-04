"""Twin analítico (preditor): capacidade por célula + fila M/M/1 para o atraso rádio.

Atraso rádio por slice e célula: exponencial de média base / (1 − ρ)
(p90 ≈ 2,3×, p95 ≈ 3,0×, p99 ≈ 4,6× a média; p95/p99 são pressuposto não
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
from slicesel.twin.inventory import Service, SliceKPI, TwinState, service_demand, service_weights, utilizations
from slicesel.twin.transport import TransportShape

QUANTILES = (50, 90, 95, 99)


def mm1_percentile(mean: float, q: float) -> float:
    """Percentil q do tempo de permanência de uma M/M/1 (exponencial)."""
    return -math.log(1 - q) * mean


@dataclass(frozen=True)
class AnalyticTwin:
    transport: TransportShape
    cell: CellConfig = field(default_factory=CellConfig)
    radio_base_ms: float = config.RADIO_BASE_MS

    def predict(self, state: TwinState) -> dict[str, SliceKPI]:
        rho = {c: utilizations(state, c, self.cell) for c in state.cells}
        result = {}
        for s in state.slices:
            for sv in s.services:
                result[sv.service_id] = self._service(sv, {c: rho[c][s.slice_id] for c in sv.nest.area})
        return result

    def _service(self, sv: Service, per_cell: dict[int, float]) -> SliceKPI:
        nest = sv.nest
        weights = service_weights(nest, service_demand(nest, sv.profile))
        radio = [
            (weights[c], stats.expon(scale=self.radio_base_ms / (1 - r)) if r < 1 else None)
            for c, r in per_cell.items()
        ]
        t50, t90 = self.transport.predict(nest.slice_type, len(nest.area))
        transport = [(weights[c], lognormal_from_percentiles(t50, t90)) for c in nest.area]
        r = {q: mixture_quantile(radio, q / 100) for q in QUANTILES}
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
        )
