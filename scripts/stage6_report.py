"""Evaluate English intent translation against labelled fields. Emit one JSON result per request."""
import argparse
from collections import Counter
import csv
import json
import sys

from slicesel.intent import ollama_translator
from stage6_cases import NOW, cases, labelled


def evaluate(translate, examples):
    for case in examples:
        error = None
        try:
            actual = labelled(translate(case.turns, now=NOW))
        except (ValueError, KeyError) as exc:
            actual, error = {}, type(exc).__name__
        hits = {key: key in actual and actual[key] == expected for key, expected in case.expected.items()}
        yield dict(source=case.source, uid=case.uid, family=case.family, exact=all(hits.values()),
                   error=error, fields=hits)


def summary(records, output):
    totals, correct = Counter(), Counter()
    for row in records:
        checks = {"valid": row["error"] is None, "exact": row["exact"], **row["fields"]}
        for field, hit in checks.items():
            key = row["source"], field
            totals[key] += 1
            correct[key] += hit
    writer = csv.writer(output)
    writer.writerow(("source", "measure", "correct", "total"))
    for source, field in sorted(totals):
        writer.writerow((source, field, correct[source, field], totals[source, field]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("rules", "ollama", "summary"))
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--split", choices=("test", "dev"), default="test")
    args = parser.parse_args()
    if args.engine == "summary":
        summary((json.loads(line) for line in sys.stdin), sys.stdout)
        sys.exit(0)
    if args.engine == "rules":
        from slicesel.intent.rules_parser import translate
    else:
        translate = ollama_translator.translate
    for result in evaluate(translate, cases(args.split, args.full)):
        print(json.dumps(result), flush=True)
