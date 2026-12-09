"""Milan Telecom Italia (ODbL): atividade por quadrícula em intervalos de 10 min.

Ficheiros separados por tabulações, sem cabeçalho: célula, instante (ms UTC),
indicativo do país, SMS in/out, chamadas in/out, internet. Somam-se os países.
Um campo vazio significa que não houve registo e conta como 0. Os valores estão
numa escala alterada pela anonimização: não são bytes nem contagens.
"""

import json
from collections.abc import Iterable
from pathlib import Path

import pandas as pd

from slicesel.datasets import raw_dir

ACTIVITY = ["sms_in", "sms_out", "call_in", "call_out", "internet"]
_COLUMNS = ["cell_id", "time", "country", *ACTIVITY]
_KEY = ["cell_id", "time"]


def _read_file(path: Path, wanted: set[int] | None, chunksize: int) -> list[pd.DataFrame]:
    parts = []
    chunks = pd.read_csv(
        path,
        sep="\t",
        header=None,
        names=_COLUMNS,
        usecols=[*_KEY, *ACTIVITY],
        chunksize=chunksize,
    )
    for chunk in chunks:
        if wanted is not None:
            chunk = chunk[chunk.cell_id.isin(wanted)]
        parts.append(chunk.groupby(_KEY, as_index=False)[ACTIVITY].sum())
    return parts


def load_milan(
    directory: Path | None = None,
    cells: Iterable[int] | None = None,
    chunksize: int = 1_000_000,
    workers: int = 1,
) -> pd.DataFrame:
    """Uma linha por (célula, instante). Com ``cells`` poupa muita memória.

    Com ``workers`` > 1 lê os ficheiros diários em processos separados; os blocos
    juntam-se pela mesma ordem, por isso o resultado é igual ao da leitura em série.
    """
    directory = directory or raw_dir("milan")
    files = sorted(directory.glob("sms-call-internet-mi-*.txt"))
    if not files:
        raise FileNotFoundError(f"sem ficheiros diários do Milan em {directory}")
    wanted = None if cells is None else set(cells)
    if workers > 1:
        from concurrent.futures import ProcessPoolExecutor
        from itertools import repeat

        with ProcessPoolExecutor(min(workers, len(files))) as pool:
            per_file = list(pool.map(_read_file, files, repeat(wanted), repeat(chunksize)))
    else:
        per_file = [_read_file(path, wanted, chunksize) for path in files]
    parts = [part for file_parts in per_file for part in file_parts]
    # um (célula, instante) pode ficar dividido entre blocos ou ficheiros
    df = pd.concat(parts, ignore_index=True).groupby(_KEY, as_index=False)[ACTIVITY].sum()
    df["time"] = pd.to_datetime(df.time, unit="ms", utc=True)
    return df


def load_grid(path: Path | None = None) -> pd.DataFrame:
    """Grelha de Milão: uma linha por célula, com centroide e polígono (lon, lat)."""
    path = path or raw_dir("milan") / "milano-grid.geojson"
    rows = []
    for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
        polygon = tuple(map(tuple, feature["geometry"]["coordinates"][0]))
        corners = polygon[:-1]  # o anel repete o primeiro vértice
        rows.append(
            {
                "cell_id": feature["properties"]["cellId"],
                "lon": sum(p[0] for p in corners) / len(corners),
                "lat": sum(p[1] for p in corners) / len(corners),
                "polygon": polygon,
            }
        )
    return pd.DataFrame(rows).sort_values("cell_id", ignore_index=True)
