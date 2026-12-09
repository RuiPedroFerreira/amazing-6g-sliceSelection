"""Record the stage 7 translations with live API calls (uses the project API key).

Usage: uv run python scripts/stage7_record.py [OUTPUT]
Translates the five English requests of notebooks/stage7-translations.json again at
the current medium-load instant and writes the same format. The notebook replays it.
The file is written only if all five come from the recorded model (no rules fallback).
"""

import json
import sys
from pathlib import Path

from slicesel.intent import anthropic_translator as api, ollama_translator
from slicesel.twin import scenarios

ROOT = Path(__file__).resolve().parents[1]
RECORDING = ROOT / "notebooks" / "stage7-translations.json"
FIELDS = ("id", "seed", "coverage", "text")


def main(output: Path) -> None:
    previous = json.loads(RECORDING.read_text(encoding="utf-8"))
    _, city = scenarios.load_processed()
    instant = scenarios.level_instants(city)[previous["level"]]
    cases = []
    for case in previous["cases"]:
        ollama_translator.TRANSCRIPT = []
        try:
            request, engine = api.translate_with_fallback(case["text"], now=instant.to_pydatetime(),
                                                          model=previous["model"], effort=previous["effort"])
            responses = ollama_translator.TRANSCRIPT
        finally:
            ollama_translator.TRANSCRIPT = None
        if engine != previous["model"] or not any(r["schema"] == "Route" for r in responses):
            # The operator's automatic mode may use the rules; this recording must come from the model.
            raise RuntimeError(f"{case['id']}: translated by {engine}, not {previous['model']}; nothing was written")
        cases.append({**{k: case[k] for k in FIELDS}, "used_engine": engine, "responses": responses,
                      "request": request.model_dump(mode="json")})
    recording = {"model": previous["model"], "effort": previous["effort"], "level": previous["level"],
                 "instant": instant.isoformat(), "cases": cases}
    output.write_text(json.dumps(recording, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RECORDING)
