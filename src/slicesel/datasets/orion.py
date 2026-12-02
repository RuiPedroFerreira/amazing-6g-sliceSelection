"""ORION: intents de criação em linguagem natural (sem licença: não redistribuir).

O rótulo é o tipo de slice; serve para avaliar a tradução, nunca a decisão MCDM.
"""

from pathlib import Path

import pandas as pd

from slicesel.datasets import raw_dir
from slicesel.nest.schema import SliceType

_LABELS = {"eMBB": SliceType.EMBB, "uRRLC": SliceType.URLLC, "mMTC": SliceType.MMTC}


def load_orion(path: Path | None = None) -> pd.DataFrame:
    path = path or raw_dir("orion") / "intent_dataset.csv"
    raw = pd.read_csv(path, sep=";", encoding="utf-8-sig")
    if unknown := set(raw.slice_type) - set(_LABELS):
        raise ValueError(f"ORION: rótulos desconhecidos: {', '.join(sorted(map(str, unknown)))}")
    return pd.DataFrame(
        {
            "intent_id": raw.intent_id,
            "slice_type": raw.slice_type.map(_LABELS),
            "raw_label": raw.slice_type,
            "text": raw.intent,
        }
    )
