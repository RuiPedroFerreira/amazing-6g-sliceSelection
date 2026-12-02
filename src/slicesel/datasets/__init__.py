"""Carregadores dos datasets descarregados por ``scripts/download_data.sh``.

A raiz dos dados é ``data/`` no repositório, ou ``SLICESEL_DATA_DIR``.
"""

import os
from pathlib import Path


def data_dir() -> Path:
    if env := os.environ.get("SLICESEL_DATA_DIR"):
        return Path(env)
    return Path(__file__).parents[3] / "data"


def raw_dir(name: str) -> Path:
    return data_dir() / "raw" / name
