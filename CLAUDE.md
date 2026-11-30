# AMAZING-6G · Intent → Slice Selection (PoC)

Briefing para qualquer sessão do Claude Code que trabalhe neste repositório. Resume as decisões tomadas com o Rui na fase de desenho (30 nov 2026). **Ler na íntegra antes de escrever código.**

Documento completo (estado da arte, arquitetura, dados): https://claude.ai/artifact/7njP36rCdwE4RX8bfm6tVB
Whiteboard da arquitetura: https://claude.ai/artifact/LvuUvajWGMfvahoHLMK6ft

## Regras de trabalho (pedido explícito do Rui)

- **Não avançar em silêncio sem certezas.** Perante uma decisão que não está neste ficheiro e que muda o código (formato, modelo, critério, dataset), parar e perguntar. Decisões pequenas e reversíveis: tomar, e dizer no fim qual se tomou.
- **Uma etapa de cada vez.** No fim de cada etapa da ordem de trabalho (abaixo), mostrar o resultado (testes a passar, exemplo de saída) e esperar confirmação antes de passar à seguinte.
- **Dados fora do Git.** `data/` está no `.gitignore`. Nunca fazer commit de datasets: o Milan é ODbL (partilha igual), o ORION não tem licença, o BINS tem licença dos dados por confirmar. Os dados chegam por `scripts/download_data.sh`.
- Commits pequenos, em português ou inglês, um por etapa ou sub-etapa.

## Objetivo e âmbito

A arquitetura recebe um intent e decide, com MCDM, se **reutiliza** um slice existente (A1), se **ajusta/escala** um slice existente (A2) ou se **cria** um slice novo (A3). É uma **prova de conceito**: demonstra a ideia e a lógica de decisão com dados públicos e open-source, **sem testbed**. A atuação numa rede real (OpenSlice → OAI/Open5GS) é trabalho futuro.

Princípio: **o LLM interpreta, o digital twin prevê, o MCDM decide.** O LLM nunca escolhe a alternativa.

## Arquitetura (8 etapas em ciclo)

1. **Intent** — linguagem natural ou pedido no formato CAMARA Network Slice Booking.
2. **Tradução** — LLM (Ollama local) + RAG → NEST (subconjunto GSMA NG.116 v10) **+ prioridades do intent** (ex.: "crítico para a segurança" → mais peso ao isolamento).
3. **Digital twin leve** — estado sintético dos slices ativos: NEST de cada slice, carga temporal, KPIs, capacidade livre.
4. **Matching** — NEST pedido vs slices ativos: gap de QoS e capacidade → gera as alternativas candidatas: A1 e A2 para cada slice compatível *k*, mais A3. Logo, há 2K+1 alternativas.
5. **What-if + restrições rígidas** — o digital twin prevê os KPIs de cada alternativa; isolamento exigido, capacidade, área e janela eliminam as inviáveis. **Se nenhuma sobrar → contraproposta ao utilizador** (volta à etapa 1).
6. **Decisão MCDM** — pesos AHP do operador ajustados pelas prioridades do intent, combinados com entropia (objetiva); ranking TOPSIS e VIKOR.
7. **Atuação** — PoC: pedido TMF921 / CAMARA simulado (mock). Futuro: OpenSlice.
8. **Garantia** — KPIs por slice; violação de SLA atualiza o digital twin (etapa 3) e dispara nova decisão.

Cada etapa deve ser um módulo com interface clara, para poder correr mais tarde como agente com ferramentas expostas por MCP.

## Decisões tomadas

| Tema | Decisão |
| --- | --- |
| Onde corre | Na máquina do Rui (terminal/VS Code), não no Mac nem na cloud |
| LLM (etapa 2) | **Ollama local**, via `http://localhost:11434`. Modelo: **por confirmar** (`ollama list`). Interface plugável; um tradutor por regras serve de fallback e de baseline |
| Dados | Descarregados **nesta máquina** por script; verificar primeiro se os domínios (zenodo.org, dataverse.harvard.edu, figshare.com) são acessíveis |
| Digital twin | **Dois modelos, comparados**: analítico (capacidade por célula + fila M/M/1 para atraso) e aprendido (regressor gradient boosting treinado no dataset UdG/UPC) |
| Repositório | Este (`RuiPedroFerreira/amazing-6g-sliceSelection`) |

## Predefinições (propostas, confirmadas por omissão; podem ser revistas)

- **Stack:** Python 3.11, numpy, pandas, pydantic, scikit-learn, pytest. TOPSIS, VIKOR, AHP e entropia implementados no projeto; os testes confirmam contra `pymcdm`.
- **NEST (subconjunto NG.116):** tipo de slice (eMBB/URLLC/mMTC), débito DL/UL por dispositivo, latência, fiabilidade, n.º máximo de dispositivos, área, janela temporal, nível de isolamento, prioridade.
- **Critérios MCDM (6):**

  | Critério | Sentido | Origem |
  | --- | --- | --- |
  | Adequação do QoS previsto | benefício | digital twin (what-if) |
  | Custo em recursos (PRB/CPU adicionais) | custo | digital twin |
  | Isolamento | benefício | A1 baixo, A2 médio, A3 alto (configurável) |
  | Risco de SLA para os outros clientes do slice | custo | digital twin |
  | Tempo de implementação | custo | A1 ≈ 0, A2 baixo, A3 alto (configurável) |
  | Energia | custo | proporcional aos recursos ativados |

- **Cenários:** 6 a 12 slices ativos numa área; carga baixa, média e alta; snapshots JSON reprodutíveis (seed fixa).
- **Intents de teste:** ORION (100 de criação), CAIF (500 de ajuste) e intents gerados para o caso "reutilizar".
- Atenção ao *rank reversal* do TOPSIS com poucas alternativas: a análise de sensibilidade é obrigatória.

## Estrutura proposta

```
src/slicesel/
  intent/        rules_parser.py, ollama_translator.py, prompts/
  nest/          schema.py (pydantic), templates/ (NESTs de referência)
  twin/          inventory.py, scenarios.py, analytic.py, learned.py
  matching.py    alternatives.py    constraints.py
  mcdm/          ahp.py, entropy.py, weights.py, topsis.py, vikor.py
  actuation/     mock_tmf.py, camara_payload.py
  assurance.py   pipeline.py
scripts/download_data.sh
data/            (gitignored) raw/, processed/
notebooks/       casos de estudo
tests/
```

## Ordem de trabalho (parar e mostrar no fim de cada uma)

1. Esqueleto do projeto, `pyproject.toml`, `.gitignore`, esquema NEST e NESTs de referência.
2. `scripts/download_data.sh` + carregadores; testar acesso aos domínios.
3. Digital twin analítico + gerador de cenários.
4. Matching, alternativas e restrições (incluindo a contraproposta).
5. MCDM (AHP, entropia, pesos ajustados pelo intent, TOPSIS, VIKOR) com testes.
6. Tradução: parser por regras, depois Ollama; avaliar exatidão com CAIF e ORION.
7. Caso de estudo de ponta a ponta (notebook): um intent por alternativa + um sem alternativa viável.
8. Digital twin aprendido (UdG/UPC) e comparação com o analítico.
9. Validação: sensibilidade dos pesos, TOPSIS vs VIKOR (Spearman), baselines (criar sempre, reutilizar sempre, regras, só-LLM).

## Fontes de dados

| Fonte | Etapa | URL | Licença | Notas |
| --- | --- | --- | --- | --- |
| CAIF intents | 1–2 | https://github.com/bmw-ece-ntust/Contract-based_Agentic_Intent_Framework (testcase/*.json) | Apache-2.0 | 500 intents de ajuste + intent esperado (`slaSliceSpec`) |
| ORION intents | 1–2 | https://github.com/gabiSmachado/ORION (src/test/intent_dataset.csv, `;`) | sem licença | 100 intents de criação; rótulo "uRRLC" = URLLC. Não redistribuir |
| BINS | 1–2 | https://doi.org/10.6084/m9.figshare.27311538 (README do GitHub aponta para 27302643) | por confirmar | Opcional |
| GSMA NG.116 v10 + gsma-gst | 2–3 | https://www.gsma.com/newsroom/wp-content/uploads//NG.116-v10.0.pdf · https://github.com/5g-ridersonthestorm/gsma-gst | público / Apache-2.0 | O repo segue a v3.0: atualizar atributos |
| CAMARA NetworkSliceBooking | 1, 7 | https://github.com/camaraproject/NetworkSliceBooking | Apache-2.0 | Esquema do pedido |
| Slicing UdG/UPC | 3, 5, 8 | https://zenodo.org/records/10610616 | CC BY 4.0 | Atraso/jitter/perda por fluxo; só transporte; treino do twin aprendido |
| Milan Telecom Italia | 3 | https://doi.org/10.7910/DVN/EGZHFV | ODbL | Carga por célula, 10 min, 2013 |
| Milan pós-processado | 3, 5 | https://zenodo.org/record/14012611 | CC BY 4.0 | Carga, admitido, rejeitado, capacidade por BS |

Postos de parte: SliceVision-F2I, NIT. DeepSlice só como baseline. Colosseum (>450 GB) opcional.

## Questões em aberto (perguntar antes de assumir)

- Modelo Ollama a usar.
- Se os domínios de dados são acessíveis a partir desta máquina.
