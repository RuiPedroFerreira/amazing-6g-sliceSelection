import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import stage7_record  # noqa: E402
from slicesel.intent import anthropic_translator as api, ollama_translator  # noqa: E402
from slicesel.intent.request import IntentRequest  # noqa: E402
from slicesel.intent.rules_parser import translate as rules  # noqa: E402

pytestmark = pytest.mark.skipif(
    not (Path(__file__).parents[1] / "data/processed/city_internet.csv").exists(), reason="sem data/processed")


def test_recording_is_not_written_when_the_api_falls_back_to_rules(tmp_path, monkeypatch):
    def unavailable(text, *, now, model, effort):  # o modo automático com a API em baixo
        return rules(text, now=now), "rules"

    monkeypatch.setattr(api, "translate_with_fallback", unavailable)
    output = tmp_path / "recording.json"
    with pytest.raises(RuntimeError, match="not claude-sonnet-5-5; nothing was written"):
        stage7_record.main(output)
    assert not output.exists()
    assert ollama_translator.TRANSCRIPT is None


def test_recording_is_written_from_model_responses(tmp_path, monkeypatch):
    recorded = json.loads(stage7_record.RECORDING.read_text())
    answers = {case["text"]: case for case in recorded["cases"]}

    def replay(text, *, now, model, effort):
        case = answers[text]
        ollama_translator.TRANSCRIPT.extend(case["responses"])
        return IntentRequest.model_validate(case["request"]), model

    monkeypatch.setattr(api, "translate_with_fallback", replay)
    output = tmp_path / "recording.json"
    stage7_record.main(output)
    assert json.loads(output.read_text()) == recorded
