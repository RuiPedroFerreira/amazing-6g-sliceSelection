"""Motor da API da Anthropic sem rede: esquema aceite, chave e encaminhamento partilhado."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from slicesel.intent import anthropic_translator as at
from slicesel.intent import ollama_translator
from slicesel.intent.ollama_translator import Route, response_schema

NOW = datetime(2013, 12, 4, tzinfo=timezone.utc)


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


@pytest.mark.parametrize("schema", [response_schema(), Route.model_json_schema()])
def test_api_schema_drops_unsupported_constraints_and_closes_objects(schema):
    api = at.api_schema(schema)
    for node in _walk(api):
        assert not {"minimum", "maximum", "exclusiveMinimum", "minItems", "default", "title", "$ref", "$defs"} & node.keys()
        if node.get("type") == "object" or "properties" in node:
            assert node["additionalProperties"] is False


def test_api_draft_fits_the_optional_property_budget():
    nodes = list(_walk(at.api_schema(response_schema())))
    assert all("start_required" not in node.get("properties", {}) for node in nodes)
    assert sum(len(set(node.get("properties", {})) - set(node.get("required", []))) for node in nodes) <= 24


def test_key_comes_from_project_variable_or_file_never_anthropic_api_key(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "wrong")
    monkeypatch.delenv(at.KEY_ENV, raising=False)
    monkeypatch.setattr(at, "KEY_FILE", tmp_path / "missing")
    with pytest.raises(RuntimeError, match=at.KEY_ENV):
        at.api_key()
    (tmp_path / "key").write_text("from-file\n")
    monkeypatch.setattr(at, "KEY_FILE", tmp_path / "key")
    assert at.api_key() == "from-file"
    monkeypatch.setenv(at.KEY_ENV, "from-env")
    assert at.api_key() == "from-env"


class FakeMessages:
    def __init__(self, replies, model):
        self.replies, self.model, self.calls = list(replies), model, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(stop_reason="end_turn", model=self.model,
                               content=[SimpleNamespace(type="text", text=self.replies.pop(0))])


def _fake(monkeypatch, replies, served_by=at.MODEL):
    messages = FakeMessages(replies, served_by)
    monkeypatch.setattr(at, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=messages)))
    return messages


def test_api_engine_uses_shared_routing_and_records_responses(monkeypatch):
    messages = _fake(monkeypatch, ['{"kind":"new"}', json.dumps({"kind": "new", "nest": {
        "slice_type": "eMBB", "max_devices": 16, "ul_throughput_mbps": 12}})])
    monkeypatch.setattr(ollama_translator, "TRANSCRIPT", [])
    request, engine = at.translate_with_fallback("16 eMBB cameras in cells 601 and 602, 12 Mbps uplink.", now=NOW)
    assert engine == at.MODEL and list(request.nest.area) == [601, 602] and request.nest.max_devices == 16
    assert [c["model"] for c in messages.calls] == [at.MODEL, at.MODEL]
    for call in messages.calls:
        assert "temperature" not in call and call["output_config"]["effort"] == at.EFFORT
        assert call["fallbacks"] == "default" and call["output_config"]["format"]["type"] == "json_schema"
    assert [t["schema"] for t in ollama_translator.TRANSCRIPT] == ["Route", "draft"]


def test_fallback_model_is_recorded(monkeypatch):
    _fake(monkeypatch, ['{"kind":"new"}', '{"kind":"new","nest":{"slice_type":"mMTC"}}'], served_by="other-model")
    monkeypatch.setattr(ollama_translator, "TRANSCRIPT", [])
    at.translate("mMTC meters downtown", now=NOW)
    assert {"schema": "fallback", "content": "other-model"} in ollama_translator.TRANSCRIPT


def test_unavailable_api_falls_back_to_rules_in_auto_mode(monkeypatch):
    def unavailable(model=at.MODEL, effort=at.EFFORT):
        def chat(*args):
            raise at.ModelUnavailable("down")
        return chat
    monkeypatch.setattr(at, "make_chat", unavailable)
    request, engine = at.translate_with_fallback("Create an eMBB service downtown for 20 devices.", now=NOW)
    assert engine == "rules" and request.kind == "new"
    with pytest.raises(at.ModelUnavailable):
        at.translate("Create an eMBB service downtown for 20 devices.", now=NOW)


def test_stop_reason_is_recorded_before_rejecting(monkeypatch):
    messages = _fake(monkeypatch, ['{"kind":"new"}', "{}"])
    original = messages.create

    def create(**kwargs):
        response = original(**kwargs)
        if len(messages.calls) == 2:
            response.stop_reason = "max_tokens"
        return response

    monkeypatch.setattr(messages, "create", create)
    monkeypatch.setattr(ollama_translator, "TRANSCRIPT", [])
    with pytest.raises(ValueError, match="max_tokens"):
        at.translate("mMTC meters downtown", now=NOW)
    assert {"schema": "stop", "content": "max_tokens"} in ollama_translator.TRANSCRIPT


def _raising_client(monkeypatch, exc):
    def create(**kwargs):
        raise exc
    monkeypatch.setattr(at, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))))


def _status_error(cls, status):
    import httpx2 as httpx
    request = httpx.Request("POST", "https://api.invalid/v1/messages")
    return cls("rejected", response=httpx.Response(status, request=request), body=None)


@pytest.mark.parametrize("error", ["bad_request", "auth", "missing_key"])
def test_any_api_failure_falls_back_to_rules_in_auto_mode(monkeypatch, error):
    import anthropic
    if error == "missing_key":
        def no_key():
            raise RuntimeError(f"Define {at.KEY_ENV}")
        monkeypatch.setattr(at, "client", no_key)
    else:
        cls = anthropic.BadRequestError if error == "bad_request" else anthropic.AuthenticationError
        _raising_client(monkeypatch, _status_error(cls, 400 if error == "bad_request" else 401))
    request, engine = at.translate_with_fallback("Create an eMBB service downtown for 20 devices.", now=NOW)
    assert engine == "rules" and request.kind == "new"
    with pytest.raises(at.ModelUnavailable):
        at.translate("Create an eMBB service downtown for 20 devices.", now=NOW)


def test_response_without_text_is_an_extraction_failure(monkeypatch):
    monkeypatch.setattr(at, "client", lambda: SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(stop_reason="end_turn", model=at.MODEL, content=[])))))
    request, engine = at.translate_with_fallback("Create an eMBB service downtown for 20 devices.", now=NOW)
    assert engine == "rules"
