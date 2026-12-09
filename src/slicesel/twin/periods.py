"""Papéis das semanas do Milan (1 nov 2013 – 1 jan 2014), em hora de Milão.

Semanas completas de segunda a domingo, com papéis cronológicos fixos: nada do
que calibra ou treina vem de um período posterior ao que se avalia.

- 1–3 nov: fora (semana incompleta; 1 nov é feriado);
- calibração e treino, 4–24 nov (S1–S3): escala do fundo, média dos perfis,
  percentis dos cenários, tercis de carga, treino do twin aprendido;
- validação, 25 nov – 1 dez (S4): escolha de hiperparâmetros;
- teste, 2–15 dez (S5–S6): avaliação em regime normal;
- stress, 16 dez – 1 jan: Natal e Ano Novo, só avaliados à parte.

Os intervalos são fechados à esquerda e abertos à direita.
"""

from dataclasses import dataclass

import pandas as pd

ZONE = "Europe/Rome"


@dataclass(frozen=True)
class Period:
    name: str
    start: pd.Timestamp
    end: pd.Timestamp

    def mask(self, times) -> "pd.Series | pd.Index":
        """Instantes de ``times`` (com fuso) dentro do período."""
        return (times >= self.start) & (times < self.end)

    def hours(self, freq: str = "h") -> pd.DatetimeIndex:
        return pd.date_range(self.start, self.end, freq=freq, inclusive="left")


def _day(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz=ZONE)


CALIBRATION = Period("calibration", _day("2013-11-04"), _day("2013-11-25"))
VALIDATION = Period("validation", _day("2013-11-25"), _day("2013-12-02"))
TEST = Period("test", _day("2013-12-02"), _day("2013-12-16"))
STRESS = Period("stress", _day("2013-12-16"), _day("2014-01-02"))
PERIODS = (CALIBRATION, VALIDATION, TEST, STRESS)


def calibration_rows(milan: pd.DataFrame) -> pd.DataFrame:
    """Linhas do Milan no período de calibração; erro se não houver nenhuma."""
    rows = milan[CALIBRATION.mask(milan.time)]
    if rows.empty:
        raise ValueError("sem dados do Milan no período de calibração (4–24 nov 2013, hora de Milão)")
    return rows
