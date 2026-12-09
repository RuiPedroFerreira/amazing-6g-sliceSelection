"""Re-evaluate archived Sonnet responses with the current translator, without API calls.

Usage (from scripts/): uv run python stage6_replay.py {test,admission} ARCHIVE OUTPUT
Each request receives its archived model responses in their original order. The run
fails if the current translator asks for a different sequence of model calls,
by call type (classification or extraction) and content.
"""

import json
import sys

from slicesel.intent import ollama_translator
from stage6_cases import cases
import stage6_report as report

MODEL = "claude-sonnet-5-5"


def main(split: str, archive: str, output: str) -> None:
    with open(archive, encoding="utf-8") as source:
        archived = {(r["source"], r["uid"]): r for r in map(json.loads, source)}
    queue: list[dict] = []

    def chat(text, instructions, schema, endpoint, timeout):
        if not queue:
            raise RuntimeError("the translator asked for more model calls than were archived")
        return queue.pop(0)["content"]

    def translate(turns, *, now):
        return ollama_translator.translate_with_fallback(turns, now=now, chat=chat, engine=MODEL)

    with open(output, "w", encoding="utf-8") as out:
        for case in cases(split, False):
            old = archived[(case.source, case.uid)]
            queue[:] = old["responses"]
            (row,) = report.evaluate(translate, [case])
            calls = [(r["schema"], r["content"]) for r in row["responses"]]
            if queue or calls != [(r["schema"], r["content"]) for r in old["responses"]]:
                raise RuntimeError(f"{case.source} {case.uid}: model call sequence differs from the archive")
            out.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:4])
