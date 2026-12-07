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


def field_counts(records):
    totals, correct = Counter(), Counter()
    for row in records:
        checks = {"valid": row["error"] is None, "exact": row["exact"], **row["fields"]}
        for field, hit in checks.items():
            key = row["source"], field
            totals[key] += 1
            correct[key] += hit
    for key in sorted(totals):
        yield (*key, correct[key], totals[key])


def field_table(paths, output):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(("scope", "engine", "source", "field_or_measure", "correct", "total"))
    runs = (("paired", "rules"), ("paired", "ollama"), ("public-census", "rules"))
    for (scope, engine), path in zip(runs, paths, strict=True):
        with open(path, encoding="utf-8") as source:
            records = (json.loads(line) for line in source)
            for name, field, hits, total in field_counts(records):
                if scope == "paired" or name in {"ORION", "CAIF"}:
                    writer.writerow((scope, engine, name, field, hits, total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("rules", "ollama", "table"))
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--split", choices=("test", "dev"), default="test")
    parser.add_argument("files", nargs="*", help="table inputs: paired rules, paired Ollama, census rules JSONL")
    args = parser.parse_args()
    if args.engine == "table":
        if len(args.files) != 3:
            parser.error("table requires all three result files")
        field_table(args.files, sys.stdout)
        sys.exit(0)
    if args.files:
        parser.error("only table accepts result files")
    if args.engine == "rules":
        from slicesel.intent.rules_parser import translate
    else:
        translate = ollama_translator.translate
    for result in evaluate(translate, cases(args.split, args.full)):
        print(json.dumps(result), flush=True)
