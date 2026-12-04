"""Regra de admissão dos slices ativos (decisão 10a da etapa 3; ponto 3 da etapa 4).

Partilhada pelo gerador de cenários e pelas restrições rígidas da etapa 4. Com
procura **nominal** (perfil 1) de todos os serviços e o fundo do instante, em
cada célula pedida:
- as reservas cabem na capacidade (DL e UL);
- os dispositivos mMTC ligados não passam MMTC_DEVICES_PER_CELL;
- o ρ de cada slice, em cada sentido, fica ≤ o menor ρ_max desse sentido dos
  seus serviços na célula (``inventory.rho_limit``; sem inquilinos, o do slice).

Usa só a física partilhada (inventory); não importa o preditor nem o estado verdadeiro.
"""

from dataclasses import dataclass

from slicesel.twin import config
from slicesel.twin.inventory import TwinState, cell_usage, rho_limit, slice_nominal, utilizations

# tolerância numérica: um slice logical com uso nominal fica exatamente em ρ_max
RHO_TOL = 1e-9


@dataclass(frozen=True)
class AdmissionFailure:
    cell: int
    rule: str  # "reserva DL", "reserva UL", "dispositivos mMTC", "ρ DL > ρ_max", "ρ UL > ρ_max"
    value: float
    limit: float
    slice_id: str | None = None

    def __str__(self) -> str:
        who = f"{self.slice_id}: " if self.slice_id else ""
        return f"{who}célula {self.cell}: {self.rule} {self.value:.4g} > {self.limit:.4g}"


def admission_failures(state: TwinState, cells, first_only: bool = False) -> list[AdmissionFailure]:
    """Todas as falhas da regra de admissão nas ``cells`` (ou só a primeira)."""
    nominal = {s.slice_id: slice_nominal(s) for s in state.slices}
    failures: list[AdmissionFailure] = []
    for c in cells:
        u = cell_usage(state, c)
        checks = [
            ("reserva DL", u.reserved_dl, u.capacity_dl),
            ("reserva UL", u.reserved_ul, u.capacity_ul),
            ("dispositivos mMTC", u.mmtc_devices, config.MMTC_DEVICES_PER_CELL),
        ]
        for rule, value, limit in checks:
            if value > limit:
                failures.append(AdmissionFailure(c, rule, value, limit))
                if first_only:
                    return failures
        limit = {s.slice_id: rho_limit(s, c) for s in state.slices_in(c)}
        for k, rho in utilizations(state, c, demands=nominal).items():
            for i, direction in enumerate(("DL", "UL")):
                if rho[i] > limit[k][i] + RHO_TOL:
                    failures.append(AdmissionFailure(c, f"ρ {direction} > ρ_max", rho[i], limit[k][i], k))
                    if first_only:
                        return failures
    return failures


def admissible(state: TwinState, cells) -> bool:
    """Reservas e dispositivos mMTC cabem, e com uso nominal todos os ρ ≤ ρ_max."""
    return not admission_failures(state, cells, first_only=True)
