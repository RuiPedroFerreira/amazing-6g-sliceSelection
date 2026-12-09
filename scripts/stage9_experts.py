"""Generate blind cases first and score a completed external ballot separately."""

import argparse
import csv
import json
from pathlib import Path

from stage9_sequence import LAG, OUT, SETTINGS, Network, arrival, assess, rank, view

FIELDS = ["case", "choice", "reason"]


def generate(output):
    output.mkdir(parents=True, exist_ok=True)
    cases = []
    for seed in (17, 18, 19):
        net = Network(seed)
        for step in range(8):
            time, name, request = arrival(net.base, step, independent=True)
            state = net.snapshot(net.base, time, time - LAG)
            a = assess(net, state, request, name, SETTINGS)
            case = view(request, a, blind=True)
            case["case"] = f"E{seed}-{step + 1}"
            cases.append(case)
    (output / "cases.json").write_text(json.dumps(cases, indent=2, ensure_ascii=False))
    with (output / "blank.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({"case": c["case"]} for c in cases)


def score(output, ballot):
    with ballot.open(newline="") as stream:
        votes = list(csv.DictReader(stream))
    cases = json.loads((output / "cases.json").read_text())
    indexed = {v["case"]: v for v in votes}
    if len(cases) != len(votes) or {c["case"] for c in cases} != indexed.keys():
        raise ValueError("A completed ballot must contain each case exactly once")
    result = []
    for seed in (17, 18, 19):
        net = Network(seed)
        for step in range(8):
            time, name, req = arrival(net.base, step, independent=True)
            a = assess(
                net, net.snapshot(net.base, time, time - LAG), req, name, SETTINGS
            )
            case_id = f"E{seed}-{step + 1}"
            case = view(req, a, blind=True) | {"case": case_id}
            if case != next(c for c in cases if c["case"] == case_id):
                raise ValueError("Case differs from the frozen expert packet")
            vote = indexed[case_id]
            if (
                vote["choice"] not in (*a.feasible, "reject")
                or not vote["reason"].strip()
            ):
                raise ValueError(f"Invalid or incomplete label for {case_id}")
            r = rank(a, net.twin, req.priorities)
            firsts = r.reference["mavt"].firsts if r else (a.choice or "reject",)
            result.append(
                dict(
                    **vote,
                    viable=len(a.feasible),
                    mavt=min(firsts),
                    firsts=list(firsts),
                    exact=vote["choice"] == min(firsts),
                    in_firsts=vote["choice"] in firsts,
                )
            )
    (output / "agreement.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT / "experts")
    parser.add_argument(
        "--score",
        type=Path,
        help="Score this independently completed case,choice,reason CSV",
    )
    args = parser.parse_args()
    if args.score:
        score(args.output, args.score)
    else:
        generate(args.output)
