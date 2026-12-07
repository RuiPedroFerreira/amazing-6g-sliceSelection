"""Evaluate English intent translation against labelled fields. Emit one JSON result per request."""
import argparse
from collections import Counter
import csv
import json
import sys
import time

from slicesel.intent import ollama_translator
from stage6_cases import NOW, cases, labelled


def evaluate(translate, examples):
    for case in examples:
        error = None
        metadata = {}
        ollama_translator.TRANSCRIPT = []
        start = time.monotonic()
        try:
            request = translate(case.turns, now=NOW)
            if isinstance(request, tuple):
                request, metadata["used_engine"] = request
            actual = labelled(request)
        except (ValueError, KeyError) as exc:
            actual, error = {}, type(exc).__name__
        hits = {key: key in actual and actual[key] == expected for key, expected in case.expected.items()}
        # Returned values and raw model responses, so that runs can be compared beyond correctness.
        yield dict(source=case.source, uid=case.uid, family=case.family, exact=all(hits.values()),
                   error=error, fields=hits, actual={k: actual.get(k) for k in case.expected},
                   responses=ollama_translator.TRANSCRIPT, seconds=round(time.monotonic() - start, 2), **metadata)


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
    if len(paths) == 4:
        runs += (("paired", "auto"),)
    for (scope, engine), path in zip(runs, paths, strict=True):
        with open(path, encoding="utf-8") as source:
            records = (json.loads(line) for line in source)
            for name, field, hits, total in field_counts(records):
                if scope == "paired" or name in {"ORION", "CAIF"}:
                    writer.writerow((scope, engine, name, field, hits, total))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", choices=("rules", "ollama", "auto", "api", "api-auto", "table"))
    parser.add_argument("--model", default=None, help="model ID for the api engines")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--split", choices=("test", "dev", "admission"), default="test")
    parser.add_argument("files", nargs="*", help="table inputs: paired rules, paired Ollama, census rules and optional paired auto JSONL")
    args = parser.parse_args()
    if args.engine == "table":
        if len(args.files) not in (3, 4):
            parser.error("table requires three result files and accepts a fourth for auto")
        field_table(args.files, sys.stdout)
        sys.exit(0)
    if args.files:
        parser.error("only table accepts result files")
    if args.engine == "rules":
        from slicesel.intent.rules_parser import translate
    elif args.engine == "auto":
        translate = ollama_translator.translate_with_fallback
    elif args.engine in ("api", "api-auto"):
        from functools import partial

        from slicesel.intent import anthropic_translator as api
        model = args.model or api.MODEL
        translate = partial(api.translate_with_fallback if args.engine == "api-auto" else api.translate, model=model)
    else:
        translate = ollama_translator.translate
    for result in evaluate(translate, cases(args.split, args.full)):
        print(json.dumps(result), flush=True)
