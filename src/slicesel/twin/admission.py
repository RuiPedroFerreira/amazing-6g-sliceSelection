"""Regra de admissão dos slices ativos (decisão 10a da etapa 3; ponto 3 da etapa 4).

Partilhada pelo gerador de cenários e pelas restrições rígidas da etapa 4. Com
procura **nominal** (perfil 1) de todos os serviços e o fundo do instante, em
cada célula pedida:
- as reservas cabem na capacidade (DL e UL);
- conservação (revisão externa, ponto 3): fundo + Σ max(reserva, procura
  nominal) ≤ capacidade em cada sentido (``free ≥ 0`` em ``cell_usage``). O
  fundo representa utilizadores sem slice e não é expulso para dar lugar a
  reservas;
- os dispositivos mMTC ligados não passam MMTC_DEVICES_PER_CELL;
- o ρ de cada slice, em cada sentido, fica ≤ o menor ρ_max desse sentido dos
  seus serviços na célula (``inventory.rho_limit``; sem inquilinos, o do slice).

Usa só a física partilhada (inventory); não importa o preditor nem o estado verdadeiro.
"""

from dataclasses import dataclass

from slicesel.twin import config
from slicesel.nest.schema import IsolationLevel
from slicesel.twin.inventory import (
    NOMINAL_CELL, TwinState, cell_usage, exceeds, reservation_per_cell, rho_limit, slice_nominal, utilizations,
)


@dataclass(frozen=True)
class AdmissionFailure:
    cell: int
    rule: str  # "reserva DL/UL", "ocupação DL/UL (fundo + slices)", "dispositivos mMTC", "ρ DL/UL > ρ_max"
    value: float
    limit: float
    slice_id: str | None = None

    # Stable metadata for checking the requested service's own hard limits.
    rho_direction: int | None = None
    service_id: str | None = None

    def __str__(self) -> str:
        who = f"{self.slice_id}: " if self.slice_id else ""
        return f"{who}célula {self.cell}: {self.rule} {self.value:.4g} > {self.limit:.4g}"


def admission_failures(state: TwinState, cells, first_only: bool = False, *, cell_config=NOMINAL_CELL) -> list[AdmissionFailure]:
    """Todas as falhas da regra de admissão nas ``cells`` (ou só a primeira)."""
    state = state.at(state.time)
    nominal = {s.slice_id: slice_nominal(s) for s in state.slices}
    failures: list[AdmissionFailure] = []
    for c in cells:
        u = cell_usage(state, c, cell_config, demands=nominal)
        hosts = state.slices_in(c)
        dedicated = {h.slice_id: reservation_per_cell(h, c) for h in hosts if h.nest.isolation is IsolationLevel.DEDICATED}
        common = tuple(cap - sum(res[i] for res in dedicated.values())
                       for i, cap in enumerate((u.capacity_dl, u.capacity_ul)))
        for host in hosts:
            partition = dedicated.get(host.slice_id, common)
            for service in host.services:
                if c not in service.nest.area:
                    continue
                rates = (service.nest.dl_throughput_mbps, service.nest.ul_throughput_mbps)
                for direction, rate, capacity in zip(("DL", "UL"), rates, partition):
                    if exceeds(rate, capacity):
                        failures.append(AdmissionFailure(c, f"débito {direction} por dispositivo ({service.service_id})",
                                                         rate, capacity, host.slice_id, service_id=service.service_id))
                        if first_only:
                            return failures
        checks = [
            ("reserva DL", u.reserved_dl, u.capacity_dl),
            ("reserva UL", u.reserved_ul, u.capacity_ul),
            ("ocupação DL (fundo + slices)", u.capacity_dl - u.free_dl, u.capacity_dl),
            ("ocupação UL (fundo + slices)", u.capacity_ul - u.free_ul, u.capacity_ul),
            ("dispositivos mMTC", u.mmtc_devices, config.MMTC_DEVICES_PER_CELL),
        ]
        for rule, value, limit in checks:
            if exceeds(value, limit):
                failures.append(AdmissionFailure(c, rule, value, limit))
                if first_only:
                    return failures
        limit = {s.slice_id: rho_limit(s, c) for s in state.slices_in(c)}
        for k, rho in utilizations(state, c, cell_config, demands=nominal).items():
            for i, direction in enumerate(("DL", "UL")):
                if exceeds(rho[i], limit[k][i]):
                    failures.append(AdmissionFailure(c, f"ρ {direction} > ρ_max", rho[i], limit[k][i], k, rho_direction=i))
                    if first_only:
                        return failures
    return failures


def admissible(state: TwinState, cells) -> bool:
    """Reservas e dispositivos mMTC cabem, e com uso nominal todos os ρ ≤ ρ_max."""
    return not admission_failures(state, cells, first_only=True)
