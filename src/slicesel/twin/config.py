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


ACTIVITY_FACTOR: dict[SliceType, float] = {
    # pressuposto PoC: fração dos dispositivos ativa em simultâneo
    SliceType.EMBB: 0.2,
    SliceType.URLLC: 1.0,  # GBR
    SliceType.MMTC: 0.001,
}

_PDB_NOTE = "TS 23.501 V20.3.0 Tab. 5.7.4-1"
TRANSPORT_BUDGET_MS: dict[SliceType, Sourced] = {
    SliceType.URLLC: Sourced(value=1.0, source=f"{_PDB_NOTE} NOTE 4: CN PDB 1 ms (5QI 82)"),
    SliceType.EMBB: Sourced(
        value=5.0, source="pressuposto PoC: UPF local/MEC (os 20 ms da NOTE 13 não cabem nos 20 ms)"
    ),
    SliceType.MMTC: Sourced(value=20.0, source=f"{_PDB_NOTE} NOTE 13: CN PDB 20 ms (5QI não críticos)"),
}

# mediana do transporte à carga típica = 0,5 × orçamento (pressuposto PoC)
TRANSPORT_MEDIAN_FRACTION = 0.5

# base de escalonamento: slot de 0,5 ms (SCS 30 kHz) + HARQ/processamento (pressuposto PoC)
RADIO_BASE_MS = 1.0

# reserva de um slice logical/dedicated = procura nominal × folga, para a fila não
# saturar quando o uso chega ao nominal (pressuposto PoC: ρ ≤ 0,8 na reserva)
RESERVATION_HEADROOM = 1.25

# a célula mais carregada da área chega a 80 % dos PRB no seu pico semanal
BACKGROUND_PEAK = 0.8

_mmtc = load_template(SliceType.MMTC).max_devices
assert isinstance(_mmtc, DeviceDensity)
MMTC_DEVICES_PER_CELL: int = _mmtc.devices(1)


def radio_budget_ms(slice_type: SliceType, latency_ms: float) -> float:
    return latency_ms - TRANSPORT_BUDGET_MS[slice_type].value
