"""Generate held-out decisions with conflicting objectives and paired simulated outcomes."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from stage9_sequence import (LAG, SETTINGS, ROOT, TRADEOFFS_PACKET, Network, TruthModel, HiddenParams, arrival, assess,
                             delay_value, rank, view)
from datetime import timedelta
from slicesel.intent.request import Criterion


def conflict(options):
    """Select by opposing physical criteria, before looking at MAVT or simulated outcomes."""
    for i, a in enumerate(options):
        for b in options[i + 1:]:
            delta_qos = a[Criterion.QOS_FIT] - b[Criterion.QOS_FIT]
            delta_cost = a[Criterion.RESOURCE_COST] - b[Criterion.RESOURCE_COST]
            delta_iso = a[Criterion.ISOLATION] - b[Criterion.ISOLATION]
            delta_time = a[Criterion.DEPLOYMENT_TIME] - b[Criterion.DEPLOYMENT_TIME]
            if delta_qos * delta_cost > 1e-8 or delta_iso * delta_time > 1e-8:
                return True
    return False


def generate(folder):
    folder.mkdir(parents=True, exist_ok=True)
    cases, outcomes = [], []
    for seed in (20, 21, 22):
        net = Network(seed)
        truth = TruthModel(HiddenParams.draw(net.base.cells, seed), net.shape)
        for step in range(12):
            time, name, req = arrival(net.base, step, independent=True)
            before = net.snapshot(net.base, time, time - LAG)
            a = assess(net, before, req, name, SETTINGS)
            if not conflict(list(a.criteria.values())):
                continue
            case_id = f"T{seed}-{step + 1}"
            cases.append(dict(case=case_id, **view(req, a, blind=True)))
            ranking = rank(a, net.twin, req.priorities)
            branches = {"reject": before}
            branches.update({alt.alt_id: alt.after for alt in a.alternatives.alternatives if alt.alt_id in a.feasible})
            later = time + timedelta(hours=2)
            records = {}
            target = req.target_slice_id or name
            for action, state in branches.items():
                measured = truth.observe(net.snapshot(state, later, later), np.random.default_rng(0),
                                         paired_key=(seed, step))
                services = {sid.split("/")[-1]: kpi for sid, kpi in measured.items()}
                target_kpi = services.get(target)
                records[action] = dict(target_p90=delay_value(target_kpi) if target_kpi else None,
                                       target_violation=bool(target_kpi.violation) if target_kpi else None,
                                       other_violations=sum(k.violation for sid, k in services.items() if sid != target),
                                       other_services=sum(sid != target for sid in services))
            outcomes.append(dict(case=case_id, mavt_firsts=list(ranking.reference["mavt"].firsts), paired=records))
    for filename, rows in (("cases.json", cases), ("outcomes.json", outcomes)):
        (folder / filename).write_text(json.dumps(rows, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    with (folder / "blank.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, ("case", "choice", "reason"), lineterminator="\n")
        writer.writeheader()
        writer.writerows({"case": case["case"]} for case in cases)


def score(folder, ballot):
    with ballot.open(newline="") as stream:
        votes = list(csv.DictReader(stream))
    reference = {row["case"]: row for row in json.loads((folder / "outcomes.json").read_text())}
    if len(votes) != len(reference) or {v["case"] for v in votes} != reference.keys():
        raise ValueError("É necessário um voto por cenário.")
    results = []
    for vote in votes:
        r = reference[vote["case"]]
        action = vote["choice"]
        if action not in r["paired"] or not vote["reason"].strip():
            raise ValueError(f"Escolha ou justificação em falta em {vote['case']}")
        reference_fields = {k: v for k, v in r.items() if k != "case"}
        results.append(dict(**vote, agreement=action in r["mavt_firsts"], **reference_fields))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "reports" / TRADEOFFS_PACKET)
    parser.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.score:
        print(json.dumps(score(args.output, args.score), ensure_ascii=False, indent=2))
    else:
        generate(args.output)
