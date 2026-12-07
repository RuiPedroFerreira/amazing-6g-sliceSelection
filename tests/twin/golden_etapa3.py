"""Snapshots de referência da etapa 3 (dados sintéticos dos testes, sem dados reais).

Gerados por ``python tests/twin/golden_etapa3.py``; o teste test_tenants compara o
código atual com eles. Primeira versão: código da tag etapa-3 (antes dos
inquilinos), igual bit a bit ao código com inquilinos e tenants=(). Regenerados
na etapa 3.1 (parte fixa do rádio e ρ por sentido mudam o modelo de propósito) e
nas correções da revisão externa (cada regeneração diz o motivo no commit).
Não regenerar sem motivo.
"""

import dataclasses
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from slicesel.twin import scenarios, zones
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel

GOLDEN = Path(__file__).parent / "golden" / "etapa3_snapshots.json"
T0 = pd.Timestamp("2013-11-04T00:00:00Z")
SHAPE = TransportShape.from_flows(pd.DataFrame(
    [{"slice_type": t, "delay_p50_s": d, "delay_p90_s": r * d, "pkts_gen": 1, "pkts_drop": 0}
     for t in ("eMBB", "URLLC", "mMTC") for d in (1.0, 1.2, 2.0) for r in (1.3, 4.0)]
))
CASES = [(level, seed) for level in ("low", "medium", "high") for seed in (1, 2)]


def milan() -> pd.DataFrame:
    rng = np.random.default_rng(0)
    rows = []
    for k in range(6):
        for c in zones.scenario_area():
            rows.append({"cell_id": c, "time": T0 + pd.Timedelta(minutes=10 * k),
                         "internet": float(rng.uniform(1, 50)), "calls": float(rng.uniform(1, 5)),
                         "sms": float(rng.uniform(1, 5))})
    return pd.DataFrame(rows)


def _kpis(kpis: dict) -> dict:
    return {k: dataclasses.asdict(v) for k, v in sorted(kpis.items())}


def build() -> dict:
    data = milan()
    instants = {"low": T0, "medium": T0 + pd.Timedelta(minutes=20), "high": T0 + pd.Timedelta(minutes=40)}
    twin = AnalyticTwin(transport=SHAPE)
    truth = TruthModel(HiddenParams.draw(zones.scenario_area(), seed=5), SHAPE)
    out = {}
    for level, seed in CASES:
        state = scenarios.generate_scenario(data, level, seed=seed, instant=instants[level], transport=SHAPE)
        out[f"{level}-{seed}"] = {
            "state": json.loads(state.model_dump_json()),
            "predicted": _kpis(twin.predict(state)),
            "observed": _kpis(truth.observe(state, np.random.default_rng(seed))),
        }
    return json.loads(json.dumps(out))  # tuplos → listas, como no ficheiro


if __name__ == "__main__":
    GOLDEN.write_text(json.dumps(build(), indent=1, sort_keys=True), encoding="utf-8")
    print(GOLDEN, file=sys.stderr)
