"""CAIF: intents de modificação, em 1 a 5 turnos, com o intent esperado.

O intent esperado é normalizado para os nomes dos campos do ``IntentRequest``.
Um valor que não se conheça é um erro, em vez de ser adivinhado.
"""

import json
import re
from datetime import timedelta
from pathlib import Path

import pandas as pd

from slicesel.datasets import raw_dir
from slicesel.intent.request import ChangeType, Metric

_METRICS = {"dlThroughput": Metric.DL_THROUGHPUT_MBPS}
_CONDITIONS = {"IncreasePercent": ChangeType.INCREASE_PERCENT}
_FILE = re.compile(r"_(\d+)Shot\.json$")


def _match(pattern: str, text: str) -> re.Match:
    if match := re.fullmatch(pattern, text):
        return match
    raise ValueError(f"CAIF: valor inesperado: {text!r}")


def _lookup(table: dict, key: str):
    if key in table:
        return table[key]
    raise ValueError(f"CAIF: valor inesperado: {key!r}")


def _row(shots: int, case: dict) -> dict:
    expected = case["expected_intent"]["characteristics"]
    cell, slice_id = _match(r"Cell_(\d+)_Slice_(\d+)", expected["TargetScope"]).groups()
    minutes = _match(r"(\d+) minutes", expected["Period"]).group(1)
    return {
        "uid": f"{shots}shot/{case['id']}",
        "shots": shots,
        "conversation": tuple(case["conversation"]),
        "target_slice_id": slice_id,
        "target_cell_id": int(cell),
        "metric": _lookup(_METRICS, expected["ServiceExperience"]),
        "change_type": _lookup(_CONDITIONS, expected["TargetCondition"]),
        "value": float(_match(r"(\d+(?:\.\d+)?)%", expected["TargetValue"]).group(1)),
        "deadline": timedelta(minutes=int(minutes)),
    }


def load_caif(directory: Path | None = None) -> pd.DataFrame:
    directory = directory or raw_dir("caif")
    files = sorted((int(m.group(1)), p) for p in directory.glob("*.json") if (m := _FILE.search(p.name)))
    if not files:
        raise FileNotFoundError(f"sem ficheiros CAIF em {directory}")
    rows = [
        _row(shots, case)
        for shots, path in files
        for case in json.loads(path.read_text(encoding="utf-8"))
    ]
    # dtype=object: o pandas converteria os prazos em Timedelta próprios
    df = pd.DataFrame(rows)
    df["deadline"] = pd.Series([r["deadline"] for r in rows], dtype=object)
    return df
