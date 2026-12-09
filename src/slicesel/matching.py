"""Matching (etapa 4): que slices ativos podem servir um pedido.

Decisão 2 da etapa 4: a compatibilidade de um slice k vê-se pelos requisitos e
não pelo rótulo do tipo:
- latência de k ≤ latência pedida;
- ``availability_pct`` de k ≥ a pedida;
- isolamento de k ≥ o pedido;
- a janela de k cobre a do pedido.
A1 (reutilizar) exige ainda área do pedido ⊆ área de k; A2 (ajustar) pode
alargá-la. A área de k é a do seu NEST mais a dos seus inquilinos
(``ActiveSlice.footprint``).

Só compara requisitos: a capacidade vê-se nas restrições (constraints.py).
"""

from dataclasses import dataclass

from slicesel.nest.schema import NEST, TimeWindow
from slicesel.twin.inventory import ActiveSlice, TwinState


@dataclass(frozen=True)
class Candidate:
    slice_id: str
    incompatible: tuple[str, ...]  # motivos; vazio = compatível
    missing_cells: tuple[int, ...]  # células do pedido fora da área de k

    @property
    def compatible(self) -> bool:
        return not self.incompatible

    @property
    def covers_area(self) -> bool:
        return not self.missing_cells


def covers(outer: TimeWindow, inner: TimeWindow) -> bool:
    """A janela ``outer`` cobre a ``inner`` (sem fim = para sempre)."""
    if outer.start > inner.start:
        return False
    if outer.end is None:
        return True
    return inner.end is not None and inner.end <= outer.end


def requirement_gaps(offered: NEST, requested: NEST) -> tuple[str, ...]:
    """Requisitos do pedido que um slice com o NEST ``offered`` não cumpre."""
    gaps = []
    if offered.latency_ms > requested.latency_ms:
        gaps.append(f"latência {offered.latency_ms:g} ms > {requested.latency_ms:g} ms pedidos")
    if offered.availability_pct < requested.availability_pct:
        gaps.append(f"disponibilidade {offered.availability_pct:g} % < {requested.availability_pct:g} % pedidos")
    if offered.isolation < requested.isolation:
        gaps.append(f"isolamento {offered.isolation.value} < {requested.isolation.value} pedido")
    if not covers(offered.time_window, requested.time_window):
        gaps.append("a janela não cobre a pedida")
    return tuple(gaps)


def candidate(request: NEST, k: ActiveSlice) -> Candidate:
    window = request.time_window
    # A1 needs existing coverage throughout the booking, including after a tenant expires.
    times = {window.start}
    for tenant in k.tenants:
        for t in (tenant.nest.time_window.start, tenant.nest.time_window.end):
            if t and t > window.start and (window.end is None or t < window.end):
                times.add(t)
    area = set(k.footprint)
    for instant in times:
        covered = set(k.nest.area)
        for tenant in k.tenants:
            tw = tenant.nest.time_window
            if tw.start <= instant and (tw.end is None or instant < tw.end):
                covered.update(tenant.nest.area)
        area.intersection_update(covered)
    return Candidate(
        slice_id=k.slice_id,
        incompatible=requirement_gaps(k.nest, request),
        missing_cells=tuple(c for c in request.area if c not in area),
    )


def match(request: NEST, state: TwinState, exclude: tuple[str, ...] = ()) -> list[Candidate]:
    """Um ``Candidate`` por slice ativo (exceto ``exclude``), pela ordem do estado."""
    return [candidate(request, k) for k in state.slices if k.slice_id not in exclude]
