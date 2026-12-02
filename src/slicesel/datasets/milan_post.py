"""Milan pós-processado (Zenodo 14012612, CC BY 4.0).

Resultado de uma simulação de admissão de slices sobre carga de Milan. As
colunas mantêm os nomes originais (load*, sched*, drop*, bsCap, rejectRate).
"""

from pathlib import Path

import pandas as pd

from slicesel.datasets import raw_dir

_REQUIRED = {"bsId", "episode", "step", "loadInt", "schedInt", "bsCap", "rejectRate"}


def load_milan_post(path: Path | None = None) -> pd.DataFrame:
    if path is None:
        files = sorted(raw_dir("milan_post").glob("*.csv"))
        if not files:
            raise FileNotFoundError(f"sem CSV em {raw_dir('milan_post')}")
        path = files[0]
    df = pd.read_csv(path)
    if missing := _REQUIRED - set(df.columns):
        raise ValueError(f"{path.name}: faltam colunas: {', '.join(sorted(missing))}")
    return df
