"""Publish the frozen simulated decisions, Sonnet replay and blinded expert packet."""

import argparse
import json
import shutil
from pathlib import Path

from stage9_sequence import EXPERTS_PACKET, OUT, POLICIES, ROOT, SEEDS, STEPS


def publish(source, destination):
    destination.mkdir(parents=True, exist_ok=True)
    records = []
    for seed in SEEDS:
        for policy in (*POLICIES, "entropy"):
            timings = (15, 4.4, 9, 10, 90) if policy == "mavt" else (15,)
            for minutes in timings:
                path = source / f"{seed}-{policy}-{minutes:g}.json"
                run = json.loads(path.read_text())
                if [r["step"] for r in run] != list(range(1, STEPS + 1)) or any(
                    (r["policy"], r["seed"], r["a3_min"]) != (policy, seed, minutes)
                    for r in run
                ):
                    raise ValueError(f"Incomplete or inconsistent trajectory in {path}")
                records.extend(run)
    # One line per observation for reviewable diffs.
    lines = [json.dumps(r, ensure_ascii=False, allow_nan=False) for r in records]
    (destination / "etapa9-sequence.json").write_text(
        "[\n" + ",\n".join(lines) + "\n]\n"
    )
    packet = destination / EXPERTS_PACKET
    packet.mkdir(exist_ok=True)
    for name in ("cases.json", "blank.csv", "ai-ballot.csv", "agreement.json", "agreement-summary.json"):
        shutil.copyfile(source / "experts" / name, packet / name)
    archive_path = destination / "etapa9-sonnet.json"
    archived = ROOT / "reports" / archive_path.name
    calls = json.loads(archived.read_text()) if archived.exists() else {}
    for path in sorted((source / "sonnet").glob("*.json")):
        calls[path.stem] = json.loads(path.read_text())
    if not calls:
        raise ValueError("Missing Sonnet decisions")
    archive_path.write_text(
        json.dumps(calls, ensure_ascii=False, sort_keys=True, indent=1) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=OUT)
    parser.add_argument("--destination", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    publish(args.source, args.destination)
