"""Revisão por IA (Claude Opus 5.5 pela API) dos casos de compromisso da etapa 9.

Uso: uv run python scripts/stage9_tradeoff_review.py CASOS.json SAIDA/

Cada caso é enviado numa chamada própria, sem histórico: o revisor recebe só o caso do
boletim do operador (pedido, prioridades e opções viáveis com os critérios brutos). Não
recebe a escolha do sistema, votos anteriores nem resultados simulados. Escreve
``ai-ballot.csv`` (case,choice,reason,missing_preference) e ``responses.json`` com o pedido
e a resposta de cada chamada. O modelo é fixo: uma resposta de outro modelo é um erro.
"""

import csv
import json
import sys
from pathlib import Path

from slicesel.intent.anthropic_translator import client

MODEL = "claude-opus-5-5"
EFFORT = "high"

SYSTEM = """És um revisor técnico de redes móveis 5G com experiência em network slicing.
Um operador tem de decidir o que fazer com um pedido de serviço. Recebes um caso do boletim
do operador e recomendas uma ação.

Conteúdo do caso:
- `request`: o pedido. `kind` é `new` (serviço novo) ou `modify` (alterar um serviço
  existente). O serviço pedido tem tipo de slice (eMBB, URLLC, mMTC), débito DL/UL por
  dispositivo em Mbps, latência alvo em ms, disponibilidade, n.º máximo de dispositivos,
  área (IDs de células), janela temporal, isolamento (shared < logical < dedicated) e
  prioridade 1–5. `priorities` dá, por critério de decisão, a importância que o cliente
  lhe atribui: normal, high ou critical.
- `options`: as ações viáveis (todas cumprem as restrições rígidas), com os critérios brutos:
  - `qos_fit` (benefício): (latência alvo − p90 previsto do atraso) / latência alvo. Mais
    alto = mais folga de latência. Piso −1.
  - `resource_cost` (custo): PRB adicionais ocupados ou reservados, DL+UL, somados pelas células.
  - `isolation` (benefício): escala ordinal 2–7: shared como inquilino 2, shared próprio 3,
    logical como inquilino 4, logical próprio 5, dedicated como inquilino 6, dedicated próprio 7.
  - `sla_risk` (custo): maior aumento de um índice de risco de violação do SLA dos outros
    serviços afetados (negativo = reduz o risco deles).
  - `deployment_time` (custo): minutos até a ação estar implementada.
  Tipos de ação: A1 = reutilizar um slice existente (anfitrião) tal como está; A2 = ajustar
  ou escalar um slice existente; A3 = criar um slice novo; numa modificação, `ajustar` =
  ajustar o alvo no próprio slice, `migrar-…` = migrar o serviço para outro slice,
  `criar` = recriá-lo num slice novo. `reject` (recusar o pedido) é sempre possível.

Escolhe a ação que recomendarias, pesando os critérios como um operador cuidadoso e tendo em
conta as prioridades do pedido. Explica numa ou duas frases, em português, que compromisso
pesou mais na decisão. Se a escolha depender de uma preferência do operador que o caso não
indica (por exemplo, quanto vale um PRB face a um minuto de implementação), indica-a em
`missing_preference`; se não faltar nenhuma, deixa esse campo vazio."""


def schema(case):
    ids = [option["id"] for option in case["options"]] + ["reject"]
    return {
        "type": "object",
        "properties": {
            "choice": {"type": "string", "enum": ids},
            "reason": {"type": "string"},
            "missing_preference": {"type": "string"},
        },
        "required": ["choice", "reason", "missing_preference"],
        "additionalProperties": False,
    }


def review(api, case):
    payload = json.dumps(case, sort_keys=True, ensure_ascii=False, allow_nan=False)
    msg = api.messages.create(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM,
        messages=[{"role": "user", "content": payload}],
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema(case)}},
    )
    if msg.model != MODEL or msg.stop_reason != "end_turn":
        raise RuntimeError(f"{case['case']}: resposta incompleta ({msg.model}, {msg.stop_reason})")
    raw = next(block.text for block in msg.content if block.type == "text")
    answer = json.loads(raw)
    if answer["choice"] not in schema(case)["properties"]["choice"]["enum"] or not answer["reason"].strip():
        raise RuntimeError(f"{case['case']}: escolha inválida ou sem justificação")
    return answer, dict(case=case["case"], model=msg.model, effort=EFFORT, response_id=msg.id,
                        payload=payload, response=raw)


def main(cases_path, output):
    cases = json.loads(Path(cases_path).read_text())
    output.mkdir(parents=True, exist_ok=True)
    api = client()
    votes, records = [], []
    for case in cases:
        answer, record = review(api, case)
        votes.append(dict(case=case["case"], **answer))
        records.append(record)
        print(case["case"], answer["choice"], flush=True)
    with (output / "ai-ballot.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, ("case", "choice", "reason", "missing_preference"), lineterminator="\n")
        writer.writeheader()
        writer.writerows(votes)
    (output / "responses.json").write_text(
        json.dumps(dict(model=MODEL, effort=EFFORT, system=SYSTEM, calls=records), ensure_ascii=False, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
