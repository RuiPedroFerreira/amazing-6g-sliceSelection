"""Parâmetros do digital twin (decisões da etapa 3 no CLAUDE.md).

Cada valor que não vem de uma norma está marcado como pressuposto PoC.
"""

from pydantic import BaseModel, ConfigDict, Field

from slicesel.nest.schema import SliceType
from slicesel.nest.templates import DeviceDensity, load_template


class Sourced(BaseModel):
    model_config = ConfigDict(frozen=True)
    value: float
    source: str


class CellConfig(BaseModel):
    """Um setor 5G NR por quadrícula de Milan."""

    model_config = ConfigDict(frozen=True)

    bandwidth_mhz: float = 100.0  # n78, TS 38.101-1
    prb: int = 273  # 100 MHz, SCS 30 kHz, TS 38.101-1
    dl_fraction: float = 0.74  # DDDSU, pressuposto PoC
    ul_fraction: float = 0.23  # DDDSU, pressuposto PoC
    se_dl: float = 7.8  # bit/s/Hz, ITU-R M.2410 dense urban
    se_ul: float = 5.4  # bit/s/Hz, ITU-R M.2410 dense urban
    overhead: float = 0.14  # pressuposto PoC
    se_factor: float = Field(default=1.0, gt=0)  # só o estado verdadeiro o altera

    def _capacity(self, se: float, fraction: float) -> float:
        return self.bandwidth_mhz * se * self.se_factor * fraction * (1 - self.overhead)

    @property
    def dl_capacity_mbps(self) -> float:
        return self._capacity(self.se_dl, self.dl_fraction)

    @property
    def ul_capacity_mbps(self) -> float:
        return self._capacity(self.se_ul, self.ul_fraction)

    @property
    def dl_mbps_per_prb(self) -> float:
        return self.dl_capacity_mbps / self.prb


ACTIVITY_FACTOR: dict[SliceType, tuple[float, float]] = {
    # pressuposto PoC: fração do débito do NEST usada em média, (DL, UL)
    # eMBB: UL = 0,2 × (100/50) / 9 ≈ 0,044, para a procura média UL ser 1/9 da DL (90:10);
    # o NEST mantém 100 / 50 Mbps, que é o que o slice tem de conseguir entregar
    SliceType.EMBB: (0.2, 0.4 / 9),
    SliceType.URLLC: (1.0, 1.0),  # GBR, simétrico
    SliceType.MMTC: (0.001, 0.001),
}

_PDB_NOTE = "TS 23.501 V20.3.0 Tab. 5.7.4-1"
TRANSPORT_BUDGET_MS: dict[SliceType, Sourced] = {
    SliceType.URLLC: Sourced(value=1.0, source=f"{_PDB_NOTE} NOTE 4: CN PDB 1 ms (5QI 82)"),
    SliceType.EMBB: Sourced(
        value=5.0, source="pressuposto PoC: UPF local/MEC (os 20 ms da NOTE 13 não cabem nos 20 ms)"
    ),
    SliceType.MMTC: Sourced(value=20.0, source=f"{_PDB_NOTE} NOTE 13: CN PDB 20 ms (5QI não críticos)"),
}

# mediana do transporte = 0,5 × orçamento (pressuposto PoC), salvo se o p90 previsto
# da mistura de 9 células passar o orçamento: aí escala-se pelo p90 (decisão 15)
TRANSPORT_MEDIAN_FRACTION = 0.5

# base da fila rádio (etapa 3.1): p90 rádio = F + ln(10) × base × ρ/(1 − ρ) (pressuposto PoC)
RADIO_BASE_MS = 1.0

# parte fixa F do atraso rádio por tipo e sentido (DL, UL), em ms (decisão 2 da etapa 3.1;
# pressuposto PoC): espera pelo slot TDD, processamento no UE e no gNB, concessão no UL.
# URLLC: UL pré-atribuído (configured grant), prioridade do 5QI 82; eMBB: concessão dinâmica,
# TDD comercial; mMTC: concessão dinâmica em modo ligado (sem DRX, declarado).
RADIO_FIXED_SOURCE = (
    "pressuposto PoC: testbed 5G SA 100 MHz/30 kHz, 5–10 ms DL e 8–20 ms UL num sentido "
    "(Univ. Padova, WCNC 2025); Rischke et al. 2–8 ms e processamento UE 1–3 ms / gNB "
    "0,5–1,66 ms (ChronoRAN, arXiv 2511.21277)"
)
RADIO_FIXED_MS: dict[SliceType, tuple[float, float]] = {
    SliceType.URLLC: (3.0, 4.0),
    SliceType.EMBB: (6.0, 10.0),
    SliceType.MMTC: (10.0, 20.0),
}

# reserva de um slice logical/dedicated = procura nominal / ρ_max do tipo, com este
# mínimo (decisão 9 da etapa 3; ρ_max vem do orçamento de latência, twin/reservation.py)
MIN_RESERVATION_FACTOR = 1.1

# a célula mais carregada da área chega a 80 % dos PRB DL no seu pico semanal
BACKGROUND_PEAK = 0.8

# fundo UL em Mbps = fundo DL × 10/90: tráfego móvel ≈ 90:10 DL:UL
# (Ericsson Mobility Report, nov. 2026; pressuposto PoC)
BACKGROUND_UL_PER_DL = 10 / 90

_mmtc = load_template(SliceType.MMTC).max_devices
assert isinstance(_mmtc, DeviceDensity)
MMTC_DEVICES_PER_CELL: int = _mmtc.devices(1)


def radio_budget_ms(slice_type: SliceType, latency_ms: float) -> float:
    return latency_ms - TRANSPORT_BUDGET_MS[slice_type].value
