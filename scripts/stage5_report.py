"""Relatório da etapa 5: rankings em carga média, cenário original e cobertura alargada.

Uso: python scripts/stage5_report.py pedidos.csv
Uma linha por pedido e cenário (99 + 99): contagens, não dominadas, primeiros
de cada método (referência, entropia 50/50, sensibilidade às âncoras),
compromisso VIKOR, saturações e amplitudes dos valores. Imprime o resumo.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import coverage_experiment as ce  # noqa: E402

from slicesel import constraints  # noqa: E402
from slicesel.datasets import data_dir  # noqa: E402
from slicesel.mcdm.rank import METHODS, rank  # noqa: E402
from slicesel.nest.schema import PartialNEST, SliceType  # noqa: E402
from slicesel.nest.templates import complete_nest  # noqa: E402
from slicesel.twin import scenarios, zones  # noqa: E402
from slicesel.twin.analytic import AnalyticTwin  # noqa: E402
from slicesel.twin.transport import TransportShape  # noqa: E402

LEVEL = "medium"
SEEDS = (1, 2, 3)


def rows():
    milan, city = scenarios.load_processed()
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    twin = AnalyticTwin(shape)
    zone_list = zones.load_zones()
    areas = ce.expanded_areas(zone_list)
    instant = scenarios.level_instants(city)[LEVEL]
    for seed in SEEDS:
        reference = scenarios.generate_scenario(milan, LEVEL, seed, instant, shape)
        for variant, state in (("original", reference), ("alargada", ce.expand(reference, areas, shape))):
            for typ in SliceType:
                for zone in zone_list:
                    nest = complete_nest(PartialNEST(slice_type=typ, area=zone.cells, time_window={"start": instant}))
                    a = constraints.assess_new(nest, state, twin, profile=scenarios.profile(milan, typ, zone.cells, instant),
                                               counterproposal=False)
                    row = dict(variant=variant, seed=seed, zone=zone.name, type=typ.value, viable=len(a.feasible),
                               feasible=json.dumps(list(a.feasible)))
                    r = rank(a, twin)
                    if r is not None:
                        row.update(nondominated=json.dumps(list(r.nondominated)), n_nondominated=len(r.nondominated),
                                   active=json.dumps([c.value for c in r.active]),
                                   outside=json.dumps({k: [c.value for c in v] for k, v in r.outside.items()}),
                                   matrix=r.raw.to_json(orient="index", double_precision=15),
                                   values=r.values.to_json(orient="index", double_precision=15),
                                   anchor_h=r.anchors.qos_headroom, anchor_b=r.anchors.resource_prb,
                                   vikor_compromise=json.dumps(list(r.reference["vikor"].compromise)),
                                   vikor_reason=r.reference["vikor"].reason,
                                   entropy_ok=r.entropy is not None)
                        for m in METHODS:
                            row[f"ref_{m}"] = json.dumps(list(r.reference[m].firsts))
                            if r.entropy is not None:
                                row[f"ent_{m}"] = json.dumps(list(r.entropy[m].firsts))
                        if r.entropy is not None:
                            row["ent_vikor_compromise"] = json.dumps(list(r.entropy["vikor"].compromise))
                        for name, res in r.anchors_sensitivity.items():
                            row[f"sens_{name}"] = json.dumps(list(res.firsts))
                        for c in r.values.columns:
                            row[f"span_{c.value}"] = float(r.values[c].max() - r.values[c].min())
                    yield row


def relation(a, b) -> str:
    a, b = set(json.loads(a)), set(json.loads(b))
    return "idênticos" if a == b else "sobrepostos" if a & b else "disjuntos"


def summary(d: pd.DataFrame) -> None:
    pairs = {
        "escala: MAVT fixo vs relativa": ("ref_mavt", "ref_relativa"),
        "agregador: relativa vs TOPSIS": ("ref_relativa", "ref_topsis"),
        "agregador: relativa vs VIKOR (Q mín.)": ("ref_relativa", "ref_vikor"),
        "agregador: TOPSIS vs VIKOR (Q mín.)": ("ref_topsis", "ref_vikor"),
        "conjunto: MAVT fixo vs TOPSIS": ("ref_mavt", "ref_topsis"),
        "conjunto: MAVT fixo vs VIKOR (Q mín.)": ("ref_mavt", "ref_vikor"),
        "ponderação: MAVT fixo, intent vs 50/50 entropia": ("ref_mavt", "ent_mavt"),
        "ponderação: relativa": ("ref_relativa", "ent_relativa"),
        "ponderação: TOPSIS": ("ref_topsis", "ent_topsis"),
        "ponderação: VIKOR (Q mín.)": ("ref_vikor", "ent_vikor"),
        "âncoras: MAVT fixo vs âncoras largas": ("ref_mavt", "sens_âncoras largas"),
        "âncoras: MAVT fixo vs isolamento equidistante": ("ref_mavt", "sens_isolamento equidistante"),
    }
    for variant, g in d.groupby("variant", sort=False):
        many = g[g.viable >= 2]
        nd = many[many.n_nondominated >= 2]
        print(f"\n=== {variant}: pedidos {len(g)}, sem viável {int((g.viable == 0).sum())}, "
              f"uma viável {int((g.viable == 1).sum())}, ≥2 viáveis {len(many)}, ≥2 não dominadas {len(nd)}")
        for label, (x, y) in pairs.items():
            for name, sub in (("≥2 viáveis", many), ("≥2 n.d.", nd)):
                sub = sub[sub[y].notna()]
                rel = sub.apply(lambda r: relation(r[x], r[y]), axis=1).value_counts().to_dict()
                print(f"  {label} [{name}, n={len(sub)}]: {rel}")
        for m in METHODS:
            ties = many[f"ref_{m}"].map(lambda s: len(json.loads(s)) > 1).sum()
            dominated = many.apply(lambda r: bool(set(json.loads(r[f"ref_{m}"])) - set(json.loads(r.nondominated))),
                                   axis=1).sum()
            print(f"  {m}: empates no primeiro {ties}, primeiro dominado {dominated}")
        multi = many.vikor_compromise.map(lambda s: len(json.loads(s)) > 1)
        reasons = many[multi].vikor_reason.map(lambda s: s.split(" (")[0]).value_counts().to_dict()
        print(f"  VIKOR compromisso múltiplo: {int(multi.sum())}; motivos {reasons}")
        print(f"  entropia sem informação: {int((~many.entropy_ok.astype(bool)).sum())}")
        kinds = many.ref_mavt.map(lambda s: "+".join(sorted({a.split(':')[0] for a in json.loads(s)}))).value_counts()
        print(f"  tipo do primeiro MAVT: {kinds.to_dict()}")
        sat = {}
        for s in many.outside:
            for alt, cs in json.loads(s).items():
                for c in cs:
                    sat[c] = sat.get(c, 0) + 1
        print(f"  alternativas fora das âncoras por critério: {sat}")
        spans = {c[5:]: (round(float(many[c].median()), 4), round(float(many[c].max()), 4))
                 for c in many.columns if c.startswith("span_")}
        print(f"  amplitude dos valores (mediana, máx.): {spans}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = pd.DataFrame(rows())
    data.to_csv(args.output, index=False)
    summary(data)
