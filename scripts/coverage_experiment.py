"""Compara a cobertura original com três células adicionais da zona vizinha.

Uso: python scripts/coverage_experiment.py pedidos.csv
Cada linha corresponde a um pedido e a uma variante do mesmo inventário.
Nos inventários inadmissíveis, as colunas de resultados ficam vazias.
"""

import argparse
from pathlib import Path

import pandas as pd

from slicesel import constraints
from slicesel.alternatives import Kind
from slicesel.datasets import data_dir
from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import complete_nest
from slicesel.twin import reservation, scenarios, zones
from slicesel.twin.admission import admission_failures
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.inventory import TwinState
from slicesel.twin.transport import TransportShape


def distance_squared(a, b):
    ar, ac = divmod(a - 1, zones.GRID_SIDE)
    br, bc = divmod(b - 1, zones.GRID_SIDE)
    return (ar - br) ** 2 + (ac - bc) ** 2


def expanded_areas(zone_list):
    areas = {}
    for origin in zone_list:
        def proximity(cell):
            return distance_squared(origin.center_cell, cell), cell

        neighbor = min((z for z in zone_list if z != origin), key=lambda z: proximity(z.center_cell))
        extra = sorted(neighbor.cells, key=proximity)[:3]
        areas[origin.name] = (*origin.cells, *extra)
    return areas


def expand(state, areas, transport):
    """Preserva dispositivos, débitos, perfil, fundo e instante de um inventário de referência."""
    hosts = []
    for host in state.slices:
        nest = host.nest.model_copy(update={"area": areas[host.zone]})
        hosts.append(host.model_copy(update={"nest": nest, "sizing": reservation.sizing(nest, transport)}))
    return TwinState.model_validate({**dict(state), "slices": tuple(hosts)})


def funnel(result):
    alts = result.alternatives
    compatible = [c for c in alts.candidates if c.compatible]
    count = len(alts.request_nest.area)
    feasible = set(result.feasible)
    counts = dict(compatible=len(compatible), cover=sum(c.covers_area for c in compatible),
                  intersect=sum(len(c.missing_cells) < count for c in compatible))
    for kind in Kind:
        ids = {a.alt_id for a in alts.alternatives if a.kind == kind}
        counts[f"{kind.value}_generated"] = len(ids)
        counts[f"{kind.value}_viable"] = len(ids & feasible)
    return dict(**counts, viable=len(feasible), relaxed=any(r.feasible for r in result.counterproposal))


def run():
    milan, city = scenarios.load_processed()
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    twin = AnalyticTwin(shape)
    zone_list = zones.load_zones()
    areas = expanded_areas(zone_list)
    for level, instant in scenarios.level_instants(city).items():
        requests = []
        for typ in SliceType:
            for zone in zone_list:
                nest = complete_nest(PartialNEST(slice_type=typ, area=zone.cells, time_window={"start": instant}))
                requests.append((zone.name, nest, scenarios.profile(milan, typ, zone.cells, instant)))
        for seed in range(1, 4):
            reference = scenarios.generate_scenario(milan, level, seed, instant, shape)
            expanded = expand(reference, areas, shape)
            for variant, state in (("original", reference), ("alargada", expanded)):
                failures = admission_failures(state, state.cells)
                reason = " | ".join(map(str, failures))
                for zone, nest, profile in requests:
                    row = dict(level=level, seed=seed, zone=zone, type=nest.slice_type.value, variant=variant,
                               inventory_failures=reason)
                    if not failures:
                        result = constraints.assess_new(nest, state, twin, profile=profile)
                        row.update(funnel(result))
                    yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pd.DataFrame(run()).to_csv(args.output, index=False)
