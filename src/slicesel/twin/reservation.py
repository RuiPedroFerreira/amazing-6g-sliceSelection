"""Reserva dimensionada pelo orçamento de latência (decisão 9 da etapa 3).

Para cada slice, com a latência do seu NEST, ρ_max é a maior ocupação em que
o p90 rádio previsto (M/M/1, uso nominal) mais o p90 previsto do transporte
(mistura das suas células, decisão 10b) cabem na latência:

    ln(10) × base / (1 − ρ_max) + p90 transporte = latência do NEST

Reserva de logical/dedicated = procura nominal / ρ_max, nunca abaixo de
MIN_RESERVATION_FACTOR × nominal. O mesmo ρ_max serve ao controlo de admissão
do gerador (decisão 10a). Usa só parâmetros do preditor: é uma escolha do
operador, registada no snapshot (ActiveSlice.sizing).
"""

from slicesel.nest.schema import NEST
from slicesel.twin import config
from slicesel.twin.analytic import mm1_percentile
from slicesel.twin.inventory import ReservationSizing
from slicesel.twin.transport import TransportShape


def rho_max(latency_ms: float, transport_p90_ms: float, radio_base_ms: float = config.RADIO_BASE_MS) -> float:
    budget = latency_ms - transport_p90_ms
    p90_idle = mm1_percentile(radio_base_ms, 0.9)
    if budget <= p90_idle:
        raise ValueError(f"orçamento rádio {budget:.2f} ms não chega ao p90 sem carga ({p90_idle:.2f} ms)")
    return 1 - p90_idle / budget


def sizing(nest: NEST, transport: TransportShape) -> ReservationSizing:
    t90 = transport.predict(nest.slice_type, len(nest.area))[1]
    rho = rho_max(nest.latency_ms, t90)
    return ReservationSizing(rho_max=rho, factor=max(1 / rho, config.MIN_RESERVATION_FACTOR))
