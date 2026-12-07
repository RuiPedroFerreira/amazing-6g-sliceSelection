"""Observações para os relatórios 3.1 e 4. Executar com o código da revisão desejada.

Cada execução produz JSON para um nível Milan e uma seed de inventário.
O modo etapa3 só requer os módulos disponíveis na tag etapa-3.
"""

import argparse
import json
import math
from dataclasses import replace
from pathlib import Path

import numpy as np

from slicesel.datasets import data_dir
from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import complete_nest
from slicesel.twin import scenarios, zones
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel


def additive(kpi):
    return replace(kpi, latency_p90_ms=kpi.radio_p90_ms + kpi.transport_p90_ms)


class AdditiveTwin(AnalyticTwin):
    """Controlo emparelhado do ponto 4, com o mesmo risco e a mesma política de admissão."""

    def predict(self, state):
        return {key: additive(kpi) for key, kpi in super().predict(state).items()}


def observations(state, twin, seed):
    truth = TruthModel(HiddenParams.draw(state.cells, seed=99), twin.transport)
    predicted = twin.predict(state)
    rows = []
    for draw in range(10):
        observed = truth.observe(state, np.random.default_rng(1000 * seed + draw))
        for s in state.slices:
            p, o = predicted[s.slice_id], observed[s.slice_id]
            rows.append(dict(service=s.slice_id, type=s.nest.slice_type.value, draw=draw,
                             predicted=p.latency_p90_ms if math.isfinite(p.latency_p90_ms) else None,
                             observed=o.latency_p90_ms if math.isfinite(o.latency_p90_ms) else None,
                             pred_violation=p.violation, obs_violation=o.violation,
                             old_pred_violation=additive(p).violation, old_obs_violation=additive(o).violation,
                             risk=p.p_violation))
    return rows


def nominal(state):
    slices = []
    for host in state.slices:
        tenants = tuple(t.model_copy(update={"profile": 1.0}) for t in host.tenants)
        slices.append(host.model_copy(update={"profile": 1.0, "tenants": tenants}))
    return state.model_copy(update={"slices": tuple(slices)})


def requests(state, area, instant, twin, baseline):
    from slicesel import alternatives, constraints
    from slicesel.intent.request import Criterion

    rows = []
    for service_type in SliceType:
        for zone in zones.load_zones():
            nest = complete_nest(PartialNEST(slice_type=service_type, area=zone.cells, time_window={"start": instant}))
            profile = scenarios.profile(area, service_type, zone.cells, instant)
            alts = alternatives.for_new_service(nest, state, twin.transport, profile=profile)
            feasible = [a.alt_id for a in alts.alternatives if not constraints.violations(a)]
            row = dict(type=service_type.value, zone=zone.name, k=alts.k, feasible=feasible,
                       generated=[a.alt_id for a in alts.alternatives])
            if not baseline:
                result = constraints.assess_new(nest, state, twin, profile=profile)
                control = constraints.assess_new(nest, state, AdditiveTwin(twin.transport),
                                                 profile=profile, counterproposal=False)
                assert set(result.feasible) == set(control.feasible) == set(feasible)
                row.update(matrix=result.matrix().to_dict("index"), alternatives={},
                           proposed=any(r.feasible for r in result.counterproposal))
                for a in alts.alternatives:
                    if a.alt_id not in feasible:
                        continue
                    p = twin.predict(a.after)[a.service_id]
                    n = twin.predict(nominal(a.after))[a.service_id]
                    target = p.target_latency_ms
                    old_fit = max((target - additive(p).latency_p90_ms) / target, constraints.QOS_FIT_FLOOR)
                    row["alternatives"][a.alt_id] = dict(nominal=n.violation, instant=p.violation,
                        delta_fit=result.criteria[a.alt_id][Criterion.QOS_FIT] - old_fit)
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("etapa3", "viaveis", "atual"))
    parser.add_argument("level", choices=scenarios.LEVELS)
    parser.add_argument("seed", type=int)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    area, city = scenarios.load_processed()
    instant = scenarios.level_instants(city)[args.level]
    shape = TransportShape.load(data_dir() / "processed" / "udg_transport.csv.gz")
    state = scenarios.generate_scenario(area, args.level, args.seed, instant, shape)
    twin = AnalyticTwin(transport=shape)
    report = dict(level=args.level, seed=args.seed)
    if args.mode != "viaveis":
        report["services"] = observations(state, twin, args.seed)
    if args.mode != "etapa3":
        report["requests"] = requests(state, area, instant, twin, args.mode == "viaveis")
    args.output.write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
