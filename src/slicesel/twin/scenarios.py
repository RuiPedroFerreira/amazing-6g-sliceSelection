"""Gerador de cenários: instantes reais do Milan, carga de fundo e slices ativos.

Pressupostos (CLAUDE.md, decisões da etapa 3):
- período de referência: as três semanas de calibração (twin/periods.py,
  4–24 nov 2013); os dados das outras semanas só se leem no instante pedido;
- fundo: só a internet ocupa PRB; a célula mais carregada da área do cenário
  chega a BACKGROUND_PEAK dos PRB DL no seu pico do período de calibração; UL = DL × 10/90 em
  Mbps; o fator de escala e a célula de calibração ficam no snapshot;
- reserva dos slices logical/dedicated: nominal / ρ_max do slice
  (twin/reservation.py), registada no snapshot (ActiveSlice.sizing);
- controlo de admissão (decisão 10a, twin/admission.py, partilhado com as
  restrições da etapa 4): um slice só entra se, com procura
  nominal (perfil 1) de todos os slices e o fundo do instante, o ρ previsto de
  cada slice nas células da sua área ficar ≤ o seu ρ_max (incluindo os shared,
  e os slices já admitidos que partilham essas células);
- perfil de um slice: atividade Milan do seu tipo (internet → eMBB,
  chamadas → URLLC, SMS → mMTC) somada sobre as células da sua área, a dividir
  pela média dessa soma no período de calibração;
- carga baixa/média/alta: instantes nos percentis 10/50/90 da internet total
  da cidade no período de calibração.
"""

import pandas as pd
import numpy as np

from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import complete_nest
from slicesel.twin import config, periods, reservation, zones
from slicesel.twin.admission import admissible
from slicesel.twin.inventory import (
    ActiveSlice,
    BackgroundCalibration,
    TwinState,
)
from slicesel.twin.transport import TransportShape

LEVELS = {"low": 0.10, "medium": 0.50, "high": 0.90}
ACTIVITY_COLUMN = {SliceType.EMBB: "internet", SliceType.URLLC: "calls", SliceType.MMTC: "sms"}
# fração dos dispositivos de referência de cada slice gerado (pressuposto PoC)
DEVICE_FACTOR = (0.25, 1.0)
N_SLICES = (6, 12)


def prepare_milan(raw: pd.DataFrame) -> pd.DataFrame:
    """Do carregador do Milan para: cell_id, time, internet, calls, sms."""
    return pd.DataFrame(
        {
            "cell_id": raw.cell_id,
            "time": raw.time,
            "internet": raw.internet,
            "calls": raw.call_in + raw.call_out,
            "sms": raw.sms_in + raw.sms_out,
        }
    )


def complete_grid(area: pd.DataFrame, times: pd.Index) -> pd.DataFrame:
    """Uma linha por (célula, instante): um par sem registos no Milan vale atividade 0.

    No mês completo faltam 89 pares em 4 células, quase todos de noite; a semana
    original não tinha falhas. É a mesma regra do carregador para campos vazios.
    """
    index = pd.MultiIndex.from_product([sorted(area.cell_id.unique()), times], names=["cell_id", "time"])
    full = area.set_index(["cell_id", "time"]).reindex(index, fill_value=0.0).reset_index()
    return full[area.columns]


def level_instants(city_internet: pd.Series) -> dict[str, pd.Timestamp]:
    """Instante da calibração cuja internet total da cidade está mais perto de cada percentil."""
    city_internet = city_internet[periods.CALIBRATION.mask(city_internet.index)]
    if city_internet.empty:
        raise ValueError("sem internet da cidade no período de calibração")
    out = {}
    for level, q in LEVELS.items():
        target = city_internet.quantile(q)
        out[level] = (city_internet - target).abs().sort_index().idxmin()
    return out


def calibration(milan: pd.DataFrame) -> BackgroundCalibration:
    """Escala da internet Milan para fração dos PRB DL, calibrada nas células de ``milan``."""
    reference = periods.calibration_rows(milan)
    peak = reference.loc[reference.internet.idxmax()]
    return BackgroundCalibration(scale=float(config.BACKGROUND_PEAK / peak.internet), cell=int(peak.cell_id))


def background(milan: pd.DataFrame, instant: pd.Timestamp) -> dict[int, float]:
    scale = calibration(milan).scale
    now = milan[milan.time == instant].set_index("cell_id").internet
    return {int(c): float(scale * v) for c, v in now.items()}


def profile(milan: pd.DataFrame, slice_type: SliceType, cells, instant: pd.Timestamp) -> float:
    column = ACTIVITY_COLUMN[slice_type]
    total = milan[milan.cell_id.isin(set(cells))].groupby("time")[column].sum()
    reference = total[periods.CALIBRATION.mask(total.index)]
    if reference.empty:
        raise ValueError("sem atividade da área no período de calibração")
    mean = reference.mean()
    return float(total.get(instant, 0.0) / mean) if mean > 0 else 0.0


def generate_scenario(
    milan: pd.DataFrame,
    level: str,
    seed: int,
    instant: pd.Timestamp,
    transport: TransportShape,
    max_attempts: int = 1000,
) -> TwinState:
    """Cenário reprodutível: mesma seed e dados → mesmo snapshot JSON.

    ``transport`` (forma prevista do UdG/UPC) dimensiona ρ_max e a reserva de cada slice.
    """
    if level not in LEVELS:
        raise ValueError(f"nível de carga desconhecido: {level}")
    rng = np.random.default_rng(seed)
    cells = zones.scenario_area()
    bg = background(milan, instant)
    state = TwinState(
        time=instant.to_pydatetime(),
        cells=cells,
        background={c: bg.get(c, 0.0) for c in cells},
        load_level=level,
        seed=seed,
        calibration=calibration(milan),
    )
    all_zones = zones.load_zones()
    types = list(SliceType)
    target = int(rng.integers(N_SLICES[0], N_SLICES[1] + 1))
    for _ in range(max_attempts):
        slice_type = types[int(rng.integers(len(types)))]
        zone = all_zones[int(rng.integers(len(all_zones)))]
        reference = complete_nest(
            PartialNEST(slice_type=slice_type, area=zone.cells, time_window={"start": instant})
        ).max_devices
        devices = max(1, round(reference * rng.uniform(*DEVICE_FACTOR)))
        nest = complete_nest(
            PartialNEST(
                slice_type=slice_type,
                max_devices=devices,
                area=zone.cells,
                time_window={"start": instant.to_pydatetime()},
            )
        )
        candidate = state.with_slice(
            ActiveSlice(
                slice_id=f"s{len(state.slices) + 1:02d}",
                nest=nest,
                sizing=reservation.sizing(nest, transport),
                profile=profile(milan, slice_type, zone.cells, instant),
                zone=zone.name,
            )
        )
        if admissible(candidate, zone.cells):
            state = candidate
            if len(state.slices) == target:
                return state
    raise RuntimeError(f"não foi possível colocar {target} slices em {max_attempts} tentativas")


def load_processed(directory=None) -> tuple[pd.DataFrame, pd.Series]:
    """(milan_area, city_internet) de data/processed/ (scripts/build_processed.py)."""
    from slicesel.datasets import data_dir

    directory = directory or data_dir() / "processed"
    area = pd.read_csv(directory / "milan_area.csv.gz", parse_dates=["time"])
    city = pd.read_csv(directory / "city_internet.csv", parse_dates=["time"], index_col="time").internet
    return area, city
