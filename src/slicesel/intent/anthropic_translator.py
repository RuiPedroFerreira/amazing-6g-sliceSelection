"""Tradutor pela API da Anthropic: os mesmos prompts, esquema e encaminhamento do tradutor Ollama.

Só muda a chamada ao modelo. Os modelos atuais recusam parâmetros de amostragem
(temperature), por isso a API corre com ``effort`` fixo e sem garantia de saídas
idênticas; as respostas guardam-se na avaliação (``ollama_translator.TRANSCRIPT``).
Pressuposto declarado: com a API, os intents saem da infraestrutura do operador.

A chave nunca vem de ``ANTHROPIC_API_KEY`` (o Claude Code também a lê): primeiro
``SLICESEL_ANTHROPIC_API_KEY``, depois ``~/.config/slicesel/anthropic_api_key`` (permissões 600,
verificadas). O endereço é ``https://api.anthropic.com``, salvo ``SLICESEL_ANTHROPIC_BASE_URL``; o
``ANTHROPIC_BASE_URL`` do Claude Code é ignorado. O modelo é fixo: a resposta de outro modelo
fica registada e conta como API indisponível.
"""
import os
from functools import lru_cache
from pathlib import Path

import anthropic

from slicesel.intent import ollama_translator

MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
MAX_TOKENS = 16000
KEY_ENV = "SLICESEL_ANTHROPIC_API_KEY"
KEY_FILE = Path.home() / ".config" / "slicesel" / "anthropic_api_key"
# The SDK would otherwise read ANTHROPIC_BASE_URL, which Claude Code may point at a proxy.
BASE_URL_ENV = "SLICESEL_ANTHROPIC_BASE_URL"
DEFAULT_BASE_URL = "https://api.anthropic.com"

# Subconjunto de JSON Schema aceite pela saída estruturada da API.
KEEP = {"type", "properties", "required", "items", "enum", "const", "anyOf", "allOf", "description"}
FORMATS = {"date-time", "time", "date", "duration", "email", "hostname", "uri", "ipv4", "ipv6", "uuid"}


class ModelUnavailable(ConnectionError):
    """A API não pode ser usada: falta a chave, ou a API respondeu com erro (rede, limites, 4xx ou 5xx,
    depois das repetições do SDK)."""


def api_key():
    if key := os.environ.get(KEY_ENV, "").strip():
        return key
    if KEY_FILE.is_file():
        if KEY_FILE.stat().st_mode & 0o077:
            raise RuntimeError(f"{KEY_FILE} must be readable only by its owner: chmod 600 {KEY_FILE}")
        if key := KEY_FILE.read_text(encoding="utf-8").strip():
            return key
    raise RuntimeError(f"Define {KEY_ENV} or write the API key to {KEY_FILE}")


@lru_cache(maxsize=1)
def client():
    # An explicit key stops the SDK from reading ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN.
    return anthropic.Anthropic(api_key=api_key(), base_url=os.environ.get(BASE_URL_ENV) or DEFAULT_BASE_URL)


def inline_refs(node, defs=None):
    """Substitui cada ``$ref`` local pela definição (os esquemas do pydantic não são recursivos)."""
    if defs is None and isinstance(node, dict):
        defs = node.get("$defs", {})
    if isinstance(node, list):
        return [inline_refs(item, defs) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        target = inline_refs(defs[node["$ref"].split("/")[-1]], defs)
        return {**target, **{k: v for k, v in node.items() if k != "$ref"}}
    return {k: inline_refs(v, defs) for k, v in node.items() if k != "$defs"}


def api_schema(node):
    """Esquema aceite pela API: referências expandidas, sem restrições não suportadas (validadas
    depois pelo pydantic) e com todos os objetos fechados."""
    return _supported(inline_refs(node))


def _supported(node):
    if isinstance(node, list):
        return [_supported(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key == "properties":
            out[key] = {name: _supported(sub) for name, sub in value.items()}
        elif key == "format":
            if value in FORMATS:
                out[key] = value
        elif key in KEEP:
            out[key] = _supported(value)
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    return out


def make_chat(model=MODEL, effort=EFFORT):
    def chat(text, instructions, schema, endpoint, timeout):
        try:
            api = client()
        except RuntimeError as exc:  # missing key: the API cannot be used
            raise ModelUnavailable(str(exc)) from exc
        try:
            response = api.beta.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                system=instructions,
                messages=[{"role": "user", "content": text}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": api_schema(schema)}},
            )
        except anthropic.APIError as exc:  # network, limits, 4xx/5xx and malformed responses
            raise ModelUnavailable(str(exc)) from exc
        if response.stop_reason in ("refusal", "max_tokens"):
            if ollama_translator.TRANSCRIPT is not None:
                ollama_translator.TRANSCRIPT.append({"schema": "stop", "content": response.stop_reason})
            raise ValueError(f"Clarify the request: the model stopped with {response.stop_reason}.")
        if response.model != model:  # the model is fixed by ID: another model's answer is not used
            if ollama_translator.TRANSCRIPT is not None:
                ollama_translator.TRANSCRIPT.append({"schema": "fallback", "content": response.model})
            raise ModelUnavailable(f"The API answered with {response.model} instead of {model}.")
        text = next((block.text for block in response.content if block.type == "text"), None)
        if text is None:
            raise ValueError("The model returned no text block.")
        return text
    return chat


def translate(text, *, now, model=MODEL, effort=EFFORT):
    return ollama_translator.translate(text, now=now, chat=make_chat(model, effort), engine=model)


def translate_with_fallback(text, *, now, model=MODEL, effort=EFFORT):
    """Modo automático: a API, e as regras só quando a API falha."""
    return ollama_translator.translate_with_fallback(text, now=now, chat=make_chat(model, effort), engine=model)
