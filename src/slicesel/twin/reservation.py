"""Reserva dimensionada pelo orçamento de latência, por sentido (etapa 3 ponto 9, etapa 3.1).

Para cada slice e sentido (DL, UL), com a latência do seu NEST, ρ_max é a maior
ocupação em que o p90 rádio previsto (uso nominal) mais o p90 previsto do
transporte (mistura das suas células, decisão 10b) cabem na latência:

    F(tipo, sentido) + ln(10) × base × ρ/(1 − ρ) + p90 transporte = latência
    ⇒ ρ_max = q / (q + ln(10) × base),  q = latência − p90 transporte − F

Reserva de logical/dedicated em cada sentido = procura nominal desse sentido /
ρ_max desse sentido, nunca abaixo de MIN_RESERVATION_FACTOR × nominal. O mesmo
ρ_max serve ao controlo de admissão (twin/admission.py). Usa só parâmetros do
preditor: é uma escolha do operador, registada no snapshot (ActiveSlice.sizing).

Só os sentidos com tráfego se dimensionam (revisão externa, ponto 1): num
sentido sem tráfego, ρ_max = 1 e o fator é o mínimo (a reserva é 0 na mesma).
"""

from slicesel.nest.schema import NEST
from slicesel.twin import config
from slicesel.twin.analytic import mm1_percentile
from slicesel.twin.inventory import ReservationSizing, traffic_directions
from slicesel.twin.transport import TransportShape


def rho_max(
    latency_ms: float,
    transport_p90_ms: float,
    fixed_ms: float,
    radio_base_ms: float = config.RADIO_BASE_MS,
) -> float:
    q = latency_ms - transport_p90_ms - fixed_ms
    if q <= 0:
        raise ValueError(
            f"orçamento rádio {latency_ms - transport_p90_ms:.2f} ms não chega à parte fixa ({fixed_ms:.2f} ms)"
        )
    return q / (q + mm1_percentile(radio_base_ms, 0.9))


def sizing(nest: NEST, transport: TransportShape, *, radio_base_ms=config.RADIO_BASE_MS,
           radio_fixed_ms=None) -> ReservationSizing:
    t90 = transport.predict(nest.slice_type, len(nest.area))[1]
    dirs = traffic_directions(nest)
    fixed = (config.RADIO_FIXED_MS if radio_fixed_ms is None else radio_fixed_ms)[nest.slice_type]
    rho = tuple(rho_max(nest.latency_ms, t90, f, radio_base_ms) if i in dirs else 1.0
                for i, f in enumerate(fixed))
    return ReservationSizing(rho_max=rho, factor=tuple(max(1 / r, config.MIN_RESERVATION_FACTOR) for r in rho))
