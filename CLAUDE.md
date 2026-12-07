# AMAZING-6G · Intent → Slice Selection (PoC)

Briefing para qualquer sessão do Claude Code que trabalhe neste repositório. Resume as decisões tomadas com o Rui na fase de desenho (30 nov 2026). **Ler na íntegra antes de escrever código.**

Documento completo (estado da arte, arquitetura, dados): https://claude.ai/artifact/7njP36rCdwE4RX8bfm6tVB
Whiteboard da arquitetura: https://claude.ai/artifact/LvuUvajWGMfvahoHLMK6ft

## Regras de trabalho (pedido explícito do Rui)

- **Não avançar em silêncio sem certezas.** Perante uma decisão que não está neste ficheiro e que muda o código (formato, modelo, critério, dataset), parar e perguntar. Decisões pequenas e reversíveis: tomar, e dizer no fim qual se tomou.
- **Uma etapa de cada vez.** No fim de cada etapa da ordem de trabalho (abaixo), mostrar o resultado (testes a passar, exemplo de saída) e esperar confirmação antes de passar à seguinte.
- **Dados fora do Git.** `data/` está no `.gitignore`. Nunca fazer commit de datasets: o Milan é ODbL (partilha igual) e o ORION não tem licença. Os dados chegam por `scripts/download_data.sh`. **Exceção: `data/MANIFEST.csv` é versionado** (só tem nome, fonte, URL, data, SHA-256 e licença, sem dados), com `!data/MANIFEST.csv` no `.gitignore`, para que uma cópia nova do repositório consiga verificar os checksums.
- Commits pequenos, em português ou inglês, um por etapa ou sub-etapa, **diretamente no `main`**, com uma tag `etapa-N` no fim de cada etapa confirmada.
- **Antes de cada push: `git pull --rebase origin main`.** Este `CLAUDE.md` também é atualizado a partir da conversa de desenho com o Rui. Esta sessão não o edita sem o Rui pedir; se o `pull` trouxer alterações a este ficheiro, relê-lo antes de continuar.

## Objetivo e âmbito

A arquitetura recebe um intent e decide, com MCDM, se **reutiliza** um slice existente (A1), se **ajusta/escala** um slice existente (A2) ou se **cria** um slice novo (A3). É uma **prova de conceito**: demonstra a ideia e a lógica de decisão com dados públicos e open-source, **sem testbed**. A atuação numa rede real (OpenSlice → OAI/Open5GS) é trabalho futuro.

Princípio: **o LLM interpreta, o digital twin prevê, o MCDM decide.** O LLM nunca escolhe a alternativa.

## Arquitetura (8 etapas em ciclo)

1. **Intent** — linguagem natural ou pedido no formato CAMARA Network Slice Booking; de um de dois tipos, **novo serviço** ou **modificação** de um slice existente (ver abaixo).
2. **Tradução** — LLM (Ollama local ou API da Anthropic) + RAG → NEST (subconjunto GSMA NG.116 v10) **+ prioridades do intent** (ex.: "crítico para a segurança" → mais peso ao isolamento).
3. **Digital twin leve** — estado sintético dos slices ativos: NEST de cada slice, carga temporal, KPIs, capacidade livre.
4. **Matching** — NEST pedido vs slices ativos: gap de QoS e capacidade → gera as alternativas candidatas: A1 e A2 para cada slice compatível *k*, mais A3. Logo, há 2K+1 alternativas. Numa modificação: ajustar o slice alvo, migrar para outro slice ou criar um novo.
5. **What-if + restrições rígidas** — o digital twin prevê os KPIs de cada alternativa; isolamento exigido, capacidade, área e janela eliminam as inviáveis. **Se nenhuma sobrar → contraproposta ao utilizador** (volta à etapa 1).
6. **Decisão MCDM** — MAVT aditivo com âncoras do pedido e pesos AHP sobre melhorias de referência, ajustados pelo intent. TOPSIS e VIKOR entram na comparação e a entropia na sensibilidade (decisões da etapa 5).
7. **Atuação** — PoC: pedido TMF921 / CAMARA simulado (mock). Futuro: OpenSlice.
8. **Garantia** — KPIs por slice; violação de SLA atualiza o digital twin (etapa 3) e dispara nova decisão.

Cada etapa deve ser um módulo com interface clara, para poder correr mais tarde como agente com ferramentas expostas por MCP.

## Decisões tomadas

| Tema | Decisão |
| --- | --- |
| Onde corre | Na máquina do Rui (terminal/VS Code), não no Mac nem na cloud |
| Ambiente | Python 3.11 gerido com **uv** (`uv run pytest`) |
| LLM (etapa 2) | Interface plugável com dois motores: **Ollama local** (`qwen2.5:14b`, via `http://localhost:11434`, temperatura 0) e **API da Anthropic** (modelo fixado por ID, `effort` fixo e saída com esquema JSON; os modelos atuais recusam `temperature`, por isso as saídas não são garantidamente idênticas entre execuções). O tradutor por regras serve de fallback e de baseline. Motor de referência: `claude-sonnet-5-5` (`effort=medium`) com as regras como recurso, por decisão operacional sobre os 71 pedidos de desenvolvimento. A terceira família independente pode rever a escolha. Pressuposto declarado: com a API, os intents saem da infraestrutura do operador. A chave da API fica fora do repositório, em `~/.config/slicesel/anthropic_api_key` (permissões 600) ou na variável `SLICESEL_ANTHROPIC_API_KEY`; nunca em `ANTHROPIC_API_KEY`, que o Claude Code também lê. As respostas do modelo guardam-se com o resultado da avaliação |
| Dados | Se os domínios não forem acessíveis daqui, o Rui descarrega noutro ambiente e copia para `data/raw/`. `scripts/download_data.sh` tem modo manual: se o ficheiro já existir, só verifica o SHA-256 contra `data/MANIFEST.csv` (fonte, URL, data, checksum, licença) |
| Digital twin | **Dois modelos, comparados**: analítico (capacidade por célula + fila para atraso, com percentis) e aprendido (gradient boosting treinado com telemetria simulada, com previsões de atraso e risco de violação do SLA) |
| Repositório | Este (`RuiPedroFerreira/amazing-6g-sliceSelection`) |

## Dois tipos de intent (corrige o desenho inicial)

A arquitetura trata dois tipos de pedido, como o 3GPP TR 28.836 (entregar vs modificar um slice):

- **Novo serviço** (ex.: ORION, CAMARA): `IntentRequest(kind="new", nest=...)`. Segue o fluxo completo e gera A1, A2 e A3.
- **Modificação de um serviço existente** (ex.: CAIF, "aumentar o débito DL 5 % no slice 1 da célula 1 em 30 min"): `IntentRequest(kind="modify", target_slice_id, metric, change_type ∈ {increase_percent, decrease_percent, set_absolute}, value, deadline)`. É relativo ao estado atual, que vem do digital twin. As alternativas passam a ser: ajustar o slice alvo, migrar o serviço para outro slice existente, ou criar um slice novo.

O NEST descreve requisitos de slice; o `IntentRequest` envolve-o e acrescenta o tipo, o alvo e as prioridades.

## Esquema NEST (pontos 1–8 propostos na etapa 1, revistos)

1. Campos que o intent não indica: completados pelo NEST de referência do tipo, **registando quais foram assumidos**. A explicação da decisão lista-os, e a contraproposta pode pedir confirmação.
2. Débito DL/UL em Mbps por dispositivo; uma latência alvo em ms (se o CAMARA trouxer DL e UL, vale a mais exigente). Documentar que, na NG.116, a latência se divide em PDB do 5QI (UE→UPF, §3.4.26) + UPF→servidor (§3.4.36).
3. Usar o nome **`availability_pct`** (NG.116 §3.4.1 "Availability"), não "fiabilidade": na 3GPP, fiabilidade é taxa de sucesso de pacotes, outra grandeza. A taxa de erro de pacotes vem do 5QI, se for precisa.
4. Isolamento: escala própria `shared < logical < dedicated`. Correto: a NG.116 v10 deixa o atributo §3.4.9 "FFS". Documentar como pressuposto.
5. Área: lista de IDs de células (as células do digital twin, p. ex. quadrículas de Milan).
6. Janela temporal: início obrigatório, fim opcional, ISO 8601 com fuso.
7. `priority` 1–5 no NEST e, à parte, um rótulo `normal | high | critical` por critério MCDM. **O LLM só devolve rótulos, nunca números.** Os rótulos aplicam multiplicadores fixos (proposta: 1.0 / 1.25 / 1.5) aos pesos AHP do operador, que depois se renormalizam. Cada decisão regista os pesos finais.
8. NESTs de referência em JSON, cada valor com a sua origem (`source`: "NG.116 §4.x", "TS 23.501 5QI", ou "pressuposto PoC").

**Valores de referência:** alinhar com a NG.116 onde ela dá valores e marcar o resto como pressuposto:

| Tipo | Disponibilidade | Latência | Débito DL/UL por dispositivo | Dispositivos | Isolamento |
| --- | --- | --- | --- | --- | --- |
| eMBB | 99.999 % (NG.116 §4.1) | 20 ms (pressuposto) | 100 / 50 Mbps (ITU-R M.2410, taxa experimentada pelo utilizador IMT-2020, dense urban) | 100 (pressuposto) | shared |
| URLLC | 99.999 % (NG.116 §4.2) | 10 ms (PDB do 5QI 82 indicado na §4.2) | ≈ 2 / 2 Mbps (pressuposto: o 5QI 82 é automação com rajadas de 255 bytes; 30 Mbps só faria sentido para AR/VR industrial) | 100 (pressuposto) | logical |
| mMTC | 99.9 % (NG.116 §4.3) | 120 ms (pressuposto) | 0.5 / 0.5 Mbps (pressuposto) | densidade NG.116 §4.3 de 100 000/km² × área (uma quadrícula de Milan de 0,055 km² ≈ 5 500) | shared |

**Origem dos 10 ms do URLLC:** 3GPP TS 23.501, Tabela 5.7.4-1, 5QI 82 (delay-critical GBR): PDB 10 ms, PER 10⁻⁴, rajada máxima 255 bytes. O PDB vai do UE à UPF; a parte do core é 1 ms, logo o acesso rádio fica com 9 ms.

**Decisões da etapa 1 (confirmadas pelo Rui):**

1. **Área e janela:** os NESTs de referência não as têm; `complete_nest()` exige-as de quem chama. Quando o intent descreve a área em texto ("downtown", "campus", "shopping mall", como no ORION), **o digital twin define zonas com nome** (conjuntos de células) na etapa 3, e o tradutor mapeia o texto para uma zona. Se não houver correspondência, usa a área do cenário e marca o campo como assumido. A janela por omissão é "agora, sem fim", também marcada como assumida.
2. **Modificação:** `metric` usa os nomes dos cinco campos numéricos do NEST; o significado de `value` depende de `change_type` (`increase_percent`/`decrease_percent`: 5 = 5 %; `set_absolute`: valor na unidade do campo). `deadline` é uma duração ISO 8601 relativa (`PT30M`), **opcional**: se faltar, aplica-se um prazo por omissão do operador, marcado como assumido. O tradutor não deve inventar prazos.
3. **Células e slices:** IDs de célula inteiros (quadrículas de Milan); `target_slice_id` em texto. Como no CAIF o alvo é "slice 1 da célula 1", o `IntentRequest` de modificação aceita também `target_cell_id` opcional.
4. **Prioridade por omissão:** 3 nos três tipos.
5. **mMTC:** 0,055 km² por célula → 5 500 dispositivos **por célula**; numa área com várias células, multiplicar pelo número de células.
6. O `IntentRequest` vive em `intent/request.py`; os multiplicadores 1.0 / 1.25 / 1.5 aplicam-se na etapa 5 (MCDM).

**CAMARA:** a versão atual (`wip`) limita `maxNumOfDevices` a 20 (`NumberOfDevices`) e o valor de débito a 1024 por unidade. Este último não limita, porque a unidade pode subir até Tbps. O NEST **não herda** estes limites. Na etapa 7, um pedido fora dos limites gera um aviso no payload CAMARA, em vez de ser cortado.

## Predefinições (propostas, confirmadas por omissão; podem ser revistas)

- **Stack:** Python 3.11, numpy, pandas, pydantic, scikit-learn, pytest. TOPSIS, VIKOR, AHP, MAVT e entropia na etapa 5, com testes analíticos e comparação com `pymcdm` nas convenções comuns.
- **NEST (subconjunto NG.116):** tipo de slice (eMBB/URLLC/mMTC), débito DL/UL por dispositivo, latência, disponibilidade (`availability_pct`), n.º máximo de dispositivos, área, janela temporal, nível de isolamento, prioridade.
- **Critérios MCDM (5, revisão externa):**

  | Critério | Sentido | Origem |
  | --- | --- | --- |
  | Adequação do QoS previsto | benefício | digital twin (what-if) |
  | Custo em recursos (PRB/CPU adicionais) | custo | digital twin |
  | Isolamento | benefício | nível de isolamento e slice próprio (escala de 2 a 7) |
  | Risco de SLA para os outros clientes do slice | custo | digital twin |
  | Tempo de implementação | custo | A1 ≈ 0, A2 baixo, A3 alto (configurável) |


- **Cenários:** 6 a 12 slices ativos numa área; carga baixa, média e alta; snapshots JSON reprodutíveis (seed fixa).
- **Mapeamento Milan → tipos de slice:** internet → carga de fundo em PRB e perfil temporal eMBB; chamadas → perfil temporal URLLC; SMS → perfil temporal mMTC. É um pressuposto e tem de estar declarado: Milan são registos de 2013, sem slices, com escala alterada por anonimização.
- Atenção ao *rank reversal* do TOPSIS com poucas alternativas: a análise de sensibilidade é obrigatória.

## Regras de avaliação (evitam resultados circulares)

- **Gerador ≠ preditor.** O estado "verdadeiro" do digital twin (carga de Milan + KPIs derivados da UdG/UPC + ruído) nunca é gerado pelo mesmo modelo que faz o what-if. Assim o erro de previsão é visível, e a comparação entre twin analítico e aprendido tem significado.
- **Atraso com percentis**, não só médias: URLLC depende da cauda. O UdG/UPC só mede p10, p20, p50, p80 e p90, por isso **a comparação entre twins e contra o estado "verdadeiro" faz-se no p90**. O p95/p99 existe só no twin analítico, como pressuposto declarado, e nunca é apresentado como validado. Limitação a declarar: para URLLC, o p90 não chega para afirmar cumprimento de 99,999 %.
- **Perdas totais não se apagam.** Os 9 fluxos do UdG/UPC sem atraso por perda total (≥ 99,9 %) contam como violação de SLA (atraso infinito). No twin aprendido, ficam fora da regressão do atraso, mas entram como classe "perda". Apagá-los tornaria o modelo otimista.
- **Transporte sem curva de carga.** O UdG/UPC foi gerado com controlo de admissão e WFQ: a utilização da fila QoS a dividir pelo peso WFQ fica sempre entre 0,9 e 1,1, e a correlação com o p90 varia entre −0,98 e +0,92 de amostra para amostra. **Não há relação carga → atraso a extrair.** Decidido (etapa 3): o UdG/UPC dá só a **forma da distribuição** do atraso de transporte por tipo (razões p50/mediana e p90/mediana), escalada para que a **mediana = 0,5 × orçamento de transporte** do NEST, salvo se o p90 da mistura passar o orçamento (ponto 15 da etapa 3). O estado verdadeiro reamostra fluxos reais (as perdas totais contam como violação); o preditor usa as medianas das razões. **A congestão vem só do rádio.** Pressuposto declarado: transporte bem dimensionado, com controlo de admissão, sem congestão. Atraso fim a fim = rádio + transporte.
  - **Regime saudável:** 10–15 % dos fluxos do UdG/UPC estão em colapso (p90 > 10× a mediana, até 10⁵×, com 75–100 % de perda) e a perda mediana é de 6–19 % mesmo nos fluxos normais. A forma e a reamostragem usam **só os fluxos com perda ≤ 1 %**; declarar que percentagem dos 1,58 M fluxos fica nesse regime. À parte, um evento "perda total" com a probabilidade empírica do UdG/UPC (9 em 1,58 M) conta como violação.
  - **Sensibilidade (etapa 9):** repetir a simulação com uma probabilidade de "falha de transporte" igual à taxa de colapso observada (10–15 %), para mostrar o efeito de o pressuposto falhar.
  - **Agregação espacial:** o transporte sorteia-se **por célula** (cada célula tem o seu backhaul). O KPI de atraso do slice é o **p90 da mistura das suas células, ponderada pelo tráfego de cada célula**, nunca o máximo. A mesma regra agrega o atraso rádio.
- **Os rótulos dos datasets de intents não são a decisão.** "Cria um slice" (ORION) pode ter como resposta certa reutilizar (A1). ORION, CAIF e BINS servem para avaliar a **tradução** (etapa 2) e como carga de pedidos, nunca como resposta certa do MCDM.
- **O CAIF tem pouca diversidade.** Os 500 intents têm só 2 respostas esperadas distintas: todas pedem +5 % de débito DL no slice 1 da célula 1, e só o prazo varia (400 com 30 min, 100 com 10 min). Há, no entanto, 456 formulações diferentes. Serve para medir a robustez às paráfrases e às conversas em vários turnos, não a extração de parâmetros. Gerar intents de modificação variados (métrica, valor, slice, célula, prazo) **a partir de modelos de texto com paráfrases, não com o mesmo LLM que traduz**, e reservar um conjunto separado só para teste. O mesmo vale para os intents de "reutilizar".
- **Simulação sequencial:** os intents chegam ao longo do tempo e cada decisão consome capacidade para as seguintes. Métricas acumuladas: taxa de aceitação, slices criados, violações de SLA, reconfigurações. É a comparação principal com as baselines, porque intent a intent o MCDM ganha por construção.
- **Conjunto rotulado por especialistas:** 20 a 30 cenários em que o Rui ou colegas indicam a decisão que tomariam. Mede-se a concordância. É a única referência independente do sistema.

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
3. Digital twin analítico + gerador de cenários, incluindo zonas com nome (conjuntos de células) para a área descrita em texto.
4. Matching, alternativas e restrições (incluindo a contraproposta).
5. MCDM com testes. Referência MAVT, pesos AHP ajustados pelo intent, comparação com TOPSIS e VIKOR e sensibilidade à entropia.
6. Tradução: parser por regras, depois Ollama (`qwen2.5:14b`) e API da Anthropic, para os dois tipos de intent; avaliar exatidão com ORION, CAIF e os intents gerados (conjunto de teste separado).
7. Caso de estudo de ponta a ponta (notebook): um intent por alternativa, um de modificação e um sem alternativa viável.
8. Digital twin aprendido com telemetria simulada e comparação temporal com o analítico em atraso e risco de violação.
9. Validação: simulação sequencial contra as baselines (criar sempre, reutilizar sempre, regras, só-LLM), conjunto rotulado por especialistas, sensibilidade dos pesos, TOPSIS vs VIKOR (Spearman).

## Fontes de dados

| Fonte | Etapa | URL | Licença | Notas |
| --- | --- | --- | --- | --- |
| CAIF intents | 1–2 | https://github.com/bmw-ece-ntust/Contract-based_Agentic_Intent_Framework (testcase/*.json) | Apache-2.0 | 500 intents de ajuste + intent esperado (`slaSliceSpec`) |
| ORION intents | 1–2 | https://github.com/gabiSmachado/ORION (src/test/intent_dataset.csv, `;`) | sem licença | 100 intents de criação; rótulo "uRRLC" = URLLC. Não redistribuir |
| BINS | 1–2 | https://doi.org/10.6084/m9.figshare.27311538 (README do GitHub aponta para 27302643) | CC0 (indicado no figshare 27311538) | Opcional; usar o registo 27311538 |
| GSMA NG.116 v10 + gsma-gst | 2–3 | https://www.gsma.com/newsroom/wp-content/uploads//NG.116-v10.0.pdf · https://github.com/5g-ridersonthestorm/gsma-gst | público / Apache-2.0 | O repo segue a v3.0: atualizar atributos |
| CAMARA NetworkSliceBooking | 1, 7 | https://github.com/camaraproject/NetworkSliceBooking | Apache-2.0 | Esquema do pedido |
| Slicing UdG/UPC | 3, 5, 8 | https://zenodo.org/records/10610616 | CC BY 4.0 | Atraso/jitter/perda por fluxo; só transporte; amostragem pelo simulador que produz a telemetria |
| Milan Telecom Italia | 3 | https://doi.org/10.7910/DVN/EGZHFV | ODbL | Carga por célula, 10 min, 2013 |
| Milan pós-processado | — (secundário) | https://zenodo.org/record/14012611 (redireciona para 14012612) | CC BY 4.0 (confirmar no 14012612) | Só uma estação base (bsId 1), capacidade constante e valores negativos em `rawAct*`. **Não serve para calibrar capacidade.** Fica o carregador; não entra na etapa 3. A capacidade por célula é um pressuposto PoC declarado |

Postos de parte: SliceVision-F2I, NIT. DeepSlice só como baseline. Colosseum (>450 GB) opcional.

**Decisões da etapa 2:** carregadores em `src/slicesel/datasets/`; fontes em `scripts/sources.csv`, com os repositórios GitHub fixados num commit; o UdG/UPC é lido por um leitor próprio (não se executa o `datanetAPI.py` do registo); um ficheiro presente mas fora do manifesto dá erro, salvo com `--register`; BINS, NG.116, gsma-gst e CAMARA ficam sem carregador por agora. O Milan está em hora UTC; os padrões diários analisam-se em `Europe/Rome`.

**Decisões da etapa 3 (digital twin analítico e cenários):**

1. **Célula:** um setor 5G NR por quadrícula de Milan: n78, 100 MHz TDD, SCS 30 kHz → 273 PRB (TS 38.101-1); padrão DDDSU (DL ≈ 0,74, UL ≈ 0,23, pressuposto); eficiência espetral média DL 7,8 / UL 5,4 bit/s/Hz (ITU-R M.2410, dense urban); overhead 14 % (pressuposto) → **≈ 500 Mbps DL / 105 Mbps UL por célula** (≈ 1,8 Mbps DL por PRB).
2. **Partilha:** `shared` usa o conjunto comum de PRB; `logical` tem quota mínima garantida e pode usar a sobra; `dedicated` tem partição exclusiva.
3. **Carga de fundo em PRB vem só da atividade de internet do Milan**, escalada para que a célula mais carregada **da área do cenário** (as ≈ 115 células simuladas, não a grelha toda) chegue a 80 % dos PRB no seu pico semanal. Cada snapshot regista o fator de escala e a célula de calibração, porque dependem das zonas escolhidas. As três atividades do Milan são contagens em unidades diferentes e não se somam; voz e SMS ocupam uma fração desprezável dos PRB face aos dados (pressuposto declarado). **A carga UL de fundo não usa a mesma fração que a DL:** em Mbps, UL = DL × 10/90, porque o tráfego móvel típico é ≈ 90:10 DL:UL (Ericsson Mobility Report, nov. 2026). Na prática, a fração UL fica ≈ metade da fração DL. **Chamadas e SMS servem de perfil temporal** da atividade dos slices URLLC e mMTC, respetivamente. Cenários baixa/média/alta = instantes reais nos percentis 10/50/90 da carga total da cidade (hora `Europe/Rome`).
4. **Procura de um slice = dispositivos × débito × fator de atividade**, distribuída pelas células da sua área (nunca concentrada numa só). Fatores (pressuposto PoC): **eMBB 0,2 em DL e ≈ 0,044 em UL** (para a procura média UL = 1/9 da DL, coerente com o 90:10; o NEST mantém 100 / 50 Mbps, que é o que o slice tem de conseguir entregar, não a procura média); **URLLC 1,0 (GBR), simétrico; mMTC 0,001**. Para mMTC, a restrição que vincula é o **número de dispositivos ligados por célula** (densidade NG.116 §4.3), não o débito. `max_devices` de eMBB/URLLC é por slice; o de mMTC é por célula × n.º de células. **Variação no tempo:** procura do slice = procura nominal × perfil Milan do seu tipo (média 1 na semana), com o perfil calculado sobre o conjunto de células da área do slice (não célula a célula); a procura nunca passa o máximo do NEST (dispositivos × débito por dispositivo); no URLLC (GBR) a **capacidade reservada é sempre a nominal** e o perfil só modula o uso efetivo. O sorteio aleatório da atividade fica só no gerador do estado verdadeiro.
5. **Zonas com nome** em `twin/zones.json` (pressuposto PoC): downtown (Duomo, 5060, 5×5), business_district (6059), university_campus (5772), train_station (6165), stadium (5738), convention_center (7723), shopping_mall (5749), airport (4189), hospital (7259), city_park (Parco Sempione, célula central a indicar), industrial_zone (Via Mecenate, 5×5); as restantes 3×3. "port", "harbor", "smart city", "rural" → área do cenário, marcada como assumida; "city-wide" → área do cenário. Área do cenário por omissão = união das zonas (**131 células**: 2 × 25 + 9 × 9, sem sobreposições); o twin só simula essas células. Parco Sempione = célula 5455; Via Mecenate = célula 4378.
6. **Atraso fim a fim = rádio + transporte.** Orçamento de transporte: **URLLC 1 ms** (PDB do núcleo para o 5QI 82, TS 23.501); **eMBB 5 ms** (pressuposto: UPF local/MEC; o valor genérico de 20 ms do núcleo não caberia nos 20 ms do eMBB); **mMTC 20 ms** (nota da TS 23.501 Tab. 5.7.4-1 para 5QI não críticos; confirmar a nota ao implementar). O resto é o orçamento rádio. Transporte: distribuição do UdG/UPC por tipo, sem dependência da carga (ver 'Transporte sem curva de carga'), com **mediana = 0,5 × orçamento**, limitada pelo ponto 15.
7. **Rádio no twin analítico** (substituído pela etapa 3.1, abaixo): M/M/1 por slice e por célula, média = base de escalonamento (slot 0,5 ms + HARQ) / (1 − ρ); p90 ≈ 2,3×, p95 ≈ 3,0×, p99 ≈ 4,6× a média (exponencial). p95/p99 declarados como não validados.
8. **Gerador ≠ preditor (concretização):** o estado "verdadeiro" (a) usa parâmetros escondidos **centrados nos valores do preditor, sem viés sistemático**: eficiência espetral sorteada por célula (±20 %) e base de escalonamento 1,0 × U(0,8; 1,2) (não U(1,1; 1,5), que tornava o preditor otimista por construção; essa versão com viés fica como sensibilidade na etapa 9); (b) usa para o atraso rádio uma distribuição de **cauda mais pesada** que a exponencial (p. ex. gama ou lognormal), para testar o pressuposto do analítico; (c) sorteia a atividade real em torno do fator, enquanto o preditor usa só a média; (d) reamostra os fluxos reais do UdG/UPC para o transporte, enquanto o preditor usa as medianas das razões; (e) vive num módulo que o preditor não importa, com um teste que garante essa separação.

9. **Reserva dimensionada pelo orçamento de latência** (substitui a folga fixa de 1,25): **para cada slice**, com a latência do seu próprio NEST, ρ_max é a maior ocupação em que **p90 rádio previsto (uso nominal) + p90 transporte previsto ≤ latência do NEST** (o transporte desconta-se uma só vez; a versão anterior deste ponto descontava-o duas). Reserva de `logical`/`dedicated` = procura nominal / ρ_max (mínimo 1,1 × nominal). Com os NESTs de referência e o transporte dos pontos 10b e 15: ρ_max URLLC ≈ 0,744, eMBB ≈ 0,846, mMTC ≈ 0,977 → reserva URLLC ≈ 1,34–1,35×, eMBB ≈ 1,18×, mMTC = 1,1× (o mínimo). Registado em cada snapshot.
10a. **Controlo de admissão no gerador:** um slice ativo só entra no cenário se, com procura nominal (perfil = 1), o ρ previsto ficar ≤ ρ_max do seu tipo em **todas** as células da sua área, incluindo os `shared` (que não reservam, mas ocupam). Um slice ativo foi admitido pelo operador e não pode nascer inviável. Violações com carga alta continuam possíveis, quando o perfil passa de 1.
10b. **Transporte no preditor:** usa o **p90 da mistura de fluxos saudáveis** do UdG/UPC, calculado antecipadamente por Monte Carlo para áreas de 9 e 25 células (por tipo), e não a mediana das razões p90/mediana, que ignora os fluxos da cauda que dominam o p90 de um slice com várias células. É uma estatística dos dados, não o código do gerador.
10. **KPIs do slice:** ocupação de PRB = pior célula (é uma restrição de capacidade, tem de caber em todas); atraso = p90 da mistura das células ponderada pelo tráfego. Simplificações declaradas: entre p50 e p90 de cada fluxo assume-se lognormal, para poder misturar células; p90 fim a fim obtido por convolução em cada célula e sentido, seguida da mistura espacial (revisão externa, ponto 4).
11. **Regime saudável do UdG/UPC medido:** 23,8 % dos fluxos (375 142 em 1 576 669); URLLC 37,0 %, eMBB 18,6 %, mMTC 20,5 %. Probabilidade de perda total: URLLC 1,8 × 10⁻⁵, eMBB 4,5 × 10⁻⁵, mMTC 0. Notas da TS 23.501 V20.3.0 Tab. 5.7.4-1 confirmadas: NOTE 4 (núcleo 1 ms, 5QI 82) e NOTE 13 (núcleo 20 ms, 5QI não críticos).
12. **Dados processados:** `scripts/build_processed.py` gera `data/processed/` (fora do Git), em ≈ 7 min.
13. **Risco de violação no preditor (fecho da etapa 3):** o p90 previsto continua a ser a **mediana** das réplicas Monte Carlo da mistura (estimativa sem viés: erro do mMTC entre +2 e +5 %). À parte, o preditor devolve **`p_violation`** = fração das réplicas em que p90 transporte da mistura > latência do NEST − p90 rádio previsto. É uma estatística dos dados do UdG/UPC, como a 10b. **Não** se usa um percentil mais alto das réplicas como estimativa pontual, porque isso enviesava o p90 e misturava estimativa com prudência. Como se usa `p_violation` (limiar nas restrições, critério "risco de SLA" no MCDM) decide-se na etapa 4.
14. **Rádio sem incerteza no twin analítico (limitação declarada):** o preditor **não** usa a distribuição dos parâmetros escondidos do gerador (±20 % de eficiência, atividade lognormal), porque isso quebraria "gerador ≠ preditor". Resultado medido: com carga alta, o eMBB viola em 29 % das observações verdadeiras e em 0 % das previstas, apesar de o erro mediano do p90 ser −1 a −7 %. A causa é a ocupação ser a **pior célula**: os parâmetros são sem viés célula a célula, mas o máximo sobre 9–25 células não é. Este é o erro do twin analítico que a etapa 8 deve medir: o twin aprendido, treinado com telemetria, pode captar esta cauda.

15. **Transporte dimensionado para o seu orçamento:** o fator de escala da forma do UdG/UPC, por tipo, é **min(0,5 × orçamento / mediana; orçamento / p90 previsto da mistura de 9 células)**. Com a regra só da mediana, o p90 do transporte do mMTC ficava ≈ 78 ms para um orçamento de 20 ms, e o mMTC violava ≈ 27 % do tempo mesmo com carga baixa. Isso contradizia o pressuposto declarado de "transporte bem dimensionado". O fator é uma calibração dos dados, **comum ao gerador e ao preditor** (ambos usam a mesma escala; o gerador continua a reamostrar fluxos e o preditor a usar as réplicas), por isso não cria viés. A falha do transporte avalia-se na sensibilidade da etapa 9. **Resultado:** a regra do p90 ficou ativa **nos três tipos** (fator 0,311 / 2,046 / 2,673 para URLLC / eMBB / mMTC), porque com a regra da mediana nenhum cabia no orçamento: p90 do transporte de 9 células URLLC 1,61 → 1,00 ms, eMBB 6,11 → 5,00 ms, mMTC 74,8 → 20,0 ms. O erro do p90 contra o estado verdadeiro quase não mudou (pior caso −11,9 %); o `p_violation` do mMTC desceu de 0,27 para 0,011 e as suas violações verdadeiras de 25–27 % para 0–1,7 %.
16. **Rejeição do mMTC na admissão (aceite):** ≈ 14 % dos mMTC sorteados são rejeitados pelo limite de dispositivos ligados por célula (5 500, NG.116 §4.3), quando já há outro mMTC na mesma zona. Não depende da carga. É uma restrição física declarada; a mistura admitida fica equilibrada (seeds 1–20: URLLC 35 %, eMBB 32 %, mMTC 33 %).

**Acesso aos dados a partir desta máquina:** o Zenodo e o figshare descarregam diretamente. O Milan descarrega-se pela API do Harvard Dataverse (6.12.1) com resposta ao guestbook 96 (só email): `POST /api/access/datafile/<id>?signed=true` com `{"guestbookResponse":{...}}` e depois o URL assinado. **Subconjunto usado: só a semana de 4 a 10 nov 2013 (7 ficheiros diários) + `milano-grid.geojson`.** O nome e o email não ficam em nenhum ficheiro do repositório.

**Decisões da etapa 3.1 (parte fixa do atraso rádio; confirmadas pelo Rui, 4 dez 2026).** O modelo anterior dava um p90 rádio sem carga de 2,3 ms, muito abaixo das medições de 5G SA. Aplicar antes do relatório da etapa 4.

1. **Modelo:** p90 rádio = **F(tipo, sentido)** + **2,3 × base × ρ/(1 − ρ)**, com base = 1 ms. O F é a parte fixa (espera pelo slot no TDD, processamento no UE e no gNB, concessão no UL); a segunda parcela é a espera em fila, nula sem carga. Na distribuição, o preditor usa F constante + exponencial de média base × ρ/(1 − ρ) (com ρ = 0, só F). Calcula-se **por sentido**: `utilizations` passa a dar ρ em DL e em UL; o p90 rádio do slice é o pior dos dois sentidos, cada um como p90 da mistura das células.
2. **Valores de F (pressuposto PoC, com fontes):**

   | Tipo | Hipótese | F DL | F UL |
   | --- | --- | --- | --- |
   | URLLC | UL pré-atribuído (configured grant), prioridade do 5QI 82 | 3 ms | 4 ms |
   | eMBB | concessão dinâmica, TDD comercial | 6 ms | 10 ms |
   | mMTC | concessão dinâmica, modo ligado (sem DRX) | 10 ms | 20 ms |

   Fontes: testbed 5G SA a 100 MHz / 30 kHz com 5–10 ms em DL e 8–20 ms em UL num só sentido (Univ. Padova, WCNC 2025); Rischke et al. 2–8 ms num só sentido, citado no ChronoRAN (arXiv 2511.21277), que dá também processamento no UE de 1–3 ms e no gNB de 0,5–1,66 ms e mostra que em FR1 só sem pedido de concessão se chega perto de 1–2 ms. O DRX fica de fora (dispositivos em modo ligado), declarado.
3. **ρ_max e reserva por sentido:** ρ_max = q / (q + 2,3 × base), com q = latência − p90 transporte − F. Com os NESTs de referência e o transporte de 9 células: URLLC DL ≈ 0,723 / UL ≈ 0,685; eMBB DL ≈ 0,796 / UL ≈ 0,685; mMTC ≈ 0,97. Reserva de cada sentido = procura nominal desse sentido / ρ_max desse sentido (mínimo 1,1×). `ReservationSizing` passa a ter valores por sentido. Substitui os números do ponto 9 da etapa 3; a regra do ponto 9 mantém-se.
4. **Gerador ≠ preditor:** no estado verdadeiro, F de cada célula = F × U(0,8; 1,2) (centrado, sem viés, como o ponto 8a), mais a fila com cauda gama já existente. O intervalo completo das fontes (p. ex. eMBB UL de 8 a 20 ms) vai para a sensibilidade da etapa 9.
5. **Repetir** a comparação da etapa 3 (erro do p90 por tipo e nível, violações previstas e verdadeiras, `p_violation`, mistura de tipos admitidos) e mostrar a diferença para antes. Commit próprio "Etapa 3.1".

**Decisões da etapa 4 (matching, alternativas, restrições, contraproposta).** Revistas por um revisor independente. Só usam o preditor (`AnalyticTwin`); o estado verdadeiro serve apenas para avaliar.

1. **Modelo das alternativas no código: inquilinos.** `ActiveSlice` ganha `tenants: tuple[Tenant, ...] = ()`, em que `Tenant` = id + NEST do serviço. A procura do slice passa a ser a própria mais a dos inquilinos, cada um espalhado pelas **suas** células; o tipo de cada inquilino dá o seu fator de atividade e a sua classe de transporte. As funções de procura ficam em `inventory.py`, por isso o estado verdadeiro herda a mesma física sem importar nada novo. Com `tenants=()` os snapshots da etapa 3 não mudam (teste).
   - **A1 · reutilizar k:** o pedido entra como inquilino; a reserva de k **não** muda (fica a de antes).
   - **A2 · ajustar k:** o pedido entra como inquilino; a reserva de k é redimensionada (fator × procura nominal própria + inquilinos, com ρ_max = mínimo do de k e do do pedido) e a área de k pode alargar-se às células do pedido. Num k `shared` sem alargamento de área, A2 ≡ A1: não se gera.
   - **A3 · criar:** `with_slice` com o NEST do pedido e `reservation.sizing`.
   - **Modificação:** aplica-se a alteração ao NEST do alvo. *Ajustar* = A2 no alvo; *migrar* = `without_slice(alvo)` + A1/A2 num k compatível; *criar* = `without_slice(alvo)` + A3. `target_cell_id` só identifica o slice (mapeamento do CAIF): a alteração aplica-se ao slice todo (simplificação declarada).
2. **Compatibilidade de k por requisitos, não pelo rótulo do tipo:** latência de k ≤ latência pedida, `availability_pct` de k ≥ a pedida, isolamento de k ≥ o pedido, janela de k cobre a do pedido. A1 exige ainda área do pedido ⊆ área de k; A2 pode alargar a área. Motivo: as zonas não se sobrepõem e há ≈ 9 slices para 11 zonas × 3 tipos; com "mesmo tipo e mesma zona", quase todos os pedidos teriam K = 0 e nenhuma decisão a tomar. A sessão mede e mostra a distribuição de K e de alternativas viáveis.
3. **Restrições rígidas, todas com procura nominal (perfil = 1)** (a carga do instante entra só nos critérios; com ela, a carga alta daria contraproposta a tudo):
   - **Pedido:** limite nominal ρ ≤ ρ_max por célula e sentido e débito por dispositivo até à capacidade nominal nesse sentido. O p90 fim a fim e o índice de risco entram nos critérios (revisão externa, pontos 4–6).
   - **Slices ativos:** a regra de admissão do gerador (ponto 10a: ρ ≤ ρ_max, reservas ≤ capacidade, dispositivos mMTC ≤ 5 500 por célula). `scenarios.admissible` passa para um módulo partilhado (p. ex. `twin/admission.py`), usado pelo gerador e pelas restrições.
   - **Isolamento, disponibilidade e janela** do slice onde o serviço fica ≥ os pedidos.
   - **Prazo, só em modificações:** tempo de implementação ≤ prazo. Prazo por omissão = **PT30M** (só se aplica a intents gerados; o CAIF traz sempre prazo), marcado como assumido.
4. **Tempos de implementação (pressuposto PoC, configuráveis):** A1 = 0; A2 = 5 min; A3 = **15 min**; migrar = tempo da alternativa no destino + 1 min de reassociação dos UE. Referências: OSM mediu ≈ 4,4 min para instanciar um serviço (arXiv 2010.03849); a meta 5G PPP é 90 min para criar um serviço. Etapa 9: varrer o A3 de 4,4 a 90 min e mostrar onde o prazo de 10 min o passa a excluir.
5. **Critérios (com o perfil do instante do snapshot):**
   - Adequação do QoS = (latência − p90 previsto) / latência do pedido (benefício).
   - Custo em recursos = Δ PRB ocupados ou reservados (DL + UL), somados pelas células, a partir de `cell_usage` (capacidade − livre) antes e depois (custo).
   - Isolamento = nível do slice onde o serviço fica (shared 2, logical 4, dedicated 6) + 1 se o serviço tem um slice só seu (benefício; pressuposto configurável).
   - Risco de SLA = maior **Δ `p_violation`** (depois − antes) entre os slices ativos afetados, ou seja, todos os que têm células em comum com o serviço, incluindo os `shared` das células onde o A3 reserva PRB (custo). O valor absoluto seria quase igual em todas as alternativas.
   - Tempo de implementação (custo), em minutos.
   - Potência incremental (KPI informativo, W) = Δ PRB × constante + Δ do número de instâncias × potência fixa.
   - Saída para a etapa 5: matriz alternativas × 5 critérios, mais a explicação de cada alternativa eliminada. Um critério constante tem de ser tratado na etapa 5: entropia normalizada = 1, logo peso de entropia = 0; no VIKOR, f* = f⁻ daria divisão por zero, e esse termo passa a 0.
6. **Uma só alternativa viável:** escolhe-se sem MCDM e regista-se o motivo.
7. **Contraproposta (nenhuma viável):** relaxar **uma dimensão de cada vez**, por bisseção com o mesmo what-if, e devolver o valor mínimo que torna alguma alternativa viável. Novo serviço: débito por dispositivo, n.º de dispositivos, latência, área (retirar as células que falham). Para o débito, preservar o sentido oposto sempre que possível; se nenhum ajuste isolado bastar, procurar um par DL/UL viável. O par devolvido é verificado na admissão. Modificação: o maior valor da alteração que cabe (p. ex. +3 % em vez de +5 %) e o prazo mínimo. O LLM só redige; não escolhe.
8. **Paragem e relatório da etapa 4:** com pedidos sintéticos (NESTs de referência × zonas × tipos) sobre os cenários da etapa 3, mostrar por nível de carga: distribuição de K, n.º de alternativas viáveis, taxa de contraproposta, fração de critérios constantes, e um exemplo de matriz. Parar se, com carga média, a mediana de alternativas viáveis for < 2 ou a contraproposta passar de 50 %; ou se, com carga alta, nunca houver contraproposta.

**Decisões da revisão externa (Codex, verificada pela sessão; 7 dez 2026).** Correções ao código da 3.1 e da etapa 4, antes do relatório da etapa 4.

1. **Correções aceites sem mudar decisões:** mistura do transporte calculada para o número real de células, com cache (substitui "9 ou 25" da 10b; a escala do ponto 15 continua a usar 9); reserva e admissão só nos sentidos com tráfego; comparação da massa infinita na mistura sem normalizar os pesos; a mesma tolerância numérica na admissão e em `SliceKPI.violation`; contraproposta de área procurada por alternativa, com os dispositivos reduzidos na proporção da área (densidade constante) e valores devolvidos inteiros quando o campo é inteiro; IDs únicos também nos inquilinos. Snapshots antigos regeneram-se, sem migração.
2. **`qos_fit` infinito:** uma alternativa viável (restrições com procura nominal) pode ter p90 infinito com a carga do instante. **Não** passa a inviável, porque isso poria a carga do instante nas restrições. O `qos_fit` tem um piso de −1 (p90 = 2 × latência) e a alternativa leva a marca "saturada no instante" na explicação.
3. **Conservação da capacidade (tráfego de fundo):** o fundo representa utilizadores sem slice e **não é expulso** para dar lugar a reservas. Em cada célula e sentido, com procura nominal e o fundo do instante: fundo + Σ max(reserva, procura) ≤ capacidade (`free ≥ 0` em `cell_usage`). Entra na admissão partilhada, logo vale para o gerador e para as restrições.
4. **P90 fim a fim no preditor e no estado verdadeiro.** Em cada sentido com tráfego, calcular a distribuição de R + T em cada célula, com rádio e transporte independentes condicionados à célula. Misturar essas distribuições com os pesos de tráfego do serviço, obter o p90 e tomar o pior dos sentidos ativos. No estado verdadeiro, usar o rádio e o transporte sorteado para a mesma célula. Na grelha de sensibilidade de uma célula, o maior excesso observado de p90(R + T) sobre a soma dos p90 foi 6,8 %. Como teste multicélula, usar eMBB DL, F = 6 ms, nove células de igual peso, oito com ρ = 0,05 e uma com ρ = 0,80, transporte com p50 = 2,12662 ms e p90 = 5 ms. A soma dá 11,431 ms e a convolução dá 12,138 ms. Validar a precisão da quadratura contra uma referência mais fina, incluindo casos próximos do SLA.
   - **Admissão.** O ρ_max mantém a forma fechada como limite nominal pelo orçamento aditivo. A restrição usa esse limite por célula e sentido. O p90 fim a fim entra na avaliação do SLA e no `qos_fit`.
   - **Relatório 3.1.** Comparar soma e convolução nos mesmos estados e sorteios. Contar as transições de cumprimento do SLA nos dois sentidos, separadamente no preditor e no estado verdadeiro. Nas alternativas viáveis, reportar a fração com p90 previsto do pedido acima do alvo em nominal e com o perfil do instante, e a variação do `qos_fit`. Ao isolar o ponto 4, verificar a igualdade dos conjuntos de alternativas viáveis. Na comparação global, identificar o efeito das alterações às restrições e à geração de alternativas. A comparação de escolhas por ranking fica para a etapa 5.
5. **Índice de risco do transporte e perda total.** Manter em `p_violation` o índice aditivo da decisão 13, incluindo a quebra de disponibilidade por perda total em qualquer célula. Seja p_transporte a fração das réplicas saudáveis cujo p90 de transporte excede latência − p90 rádio. Com probabilidade de perda p_perda por célula e eventos de perda independentes entre células, o índice combinado é 1 − (1 − p_transporte) × (1 − p_perda)^n_células. Identificá-lo nos relatórios como índice de risco do transporte. A frequência de violação do SLA fim a fim mede-se separadamente no estado verdadeiro.
6. **Débito por dispositivo:** um pedido com débito por dispositivo acima da capacidade nominal da célula nesse sentido (≈ 496 Mbps DL / 105 Mbps UL) é inviável em todas as alternativas, com motivo; a contraproposta reduz o débito.
7. **Identidade dos serviços:** `TwinState` encontra um serviço quer seja slice quer seja inquilino (devolve o anfitrião e o inquilino). Modificar um inquilino: *ajustar* = A2 no anfitrião com o NEST do inquilino alterado; *migrar* = retirar o inquilino + A1/A2 noutro k; *criar* = retirar o inquilino + A3. Em todas, "os outros" do critério de risco são todos os serviços exceto o alvo (o anfitrião e os restantes inquilinos contam).
8. **A2 por célula e sem duplicados:** no redimensionamento, o ρ_max de cada célula é o mínimo dos serviços **com tráfego nessa célula**, não o do inquilino mais exigente em todas. Alternativas cujo estado resultante é igual (mesmas reservas e áreas) fundem-se, ficando a de menor tempo de implementação.
9. **Critérios:**
   - **Energia sai da matriz de decisão** (passa a 5 critérios) e fica só como KPI informativo. No modelo, todas as células estão sempre ativas (há fundo), por isso a energia era uma transformação afim do custo (0,7 × ΔPRB + 50 × [A3]) e só duplicava o peso do custo. Volta a fazer sentido se houver um modelo de desligar células (trabalho futuro).
   - **Isolamento:** escala ordinal em que o nível domina e o slice próprio desempata: shared como inquilino 2, shared próprio 3, logical como inquilino 4, logical próprio 5, dedicated como inquilino 6, dedicated próprio 7 (configurável).
   - **Custo:** mantém max(reserva, procura). Um A1 que ocupa reserva ociosa custa 0 PRB, o que está certo (a reserva já estava bloqueada); o consumo dessa folga aparece no risco do anfitrião.
10. **Viés intencional do estado verdadeiro (mantém-se):** a cauda gama (p90/média 2,71 contra 2,30) é o ponto 8b; o corte da atividade URLLC no máximo do NEST é o ponto 4. Ficam declarados como fontes de erro do preditor, não como bugs.
11. **Para a etapa 9 (registado, sem mudança agora):** sorteios do estado verdadeiro que dependem do número de serviços, janelas não filtradas na procura, teste congelado; sensibilidade do overhead de 14 %, dos tempos de implementação e de F.

## Decisões da etapa 5 · Preferências e ranking

**Referência PoC (opção 1).** Usar MAVT aditivo com escalas fixadas por pedido, antes de gerar as opções. O NEST de uma modificação é o NEST resultante da alteração pedida. Todos os candidatos do pedido usam as mesmas âncoras. Os valores seguintes são pressupostos da PoC, a rever com o operador. Foram escolhidos depois do diagnóstico das amplitudes da etapa 4 e antes da comparação de rankings. O cenário original continua a referência e a cobertura alargada é um caso de sensibilidade.

### Escalas de valor

Todas as colunas transformadas são benefícios em `[0,1]`. Nas fórmulas, `clip(x)` limita x a esse intervalo. Guardar os critérios brutos, as âncoras usadas, os valores transformados e as ocorrências fora das âncoras. Isto permite distinguir empates de preferência de igualdade física.

| Critério | Âncora e função de valor |
|---|---|
| Adequação do QoS | Seja `x = qos_fit`, `L` a latência pedida e `T90` o p90 analítico do transporte saudável para o tipo e o número de células do pedido. Com fila nula, o p90 de F + T é F + T90. Para o pior sentido ativo, usar `h = (L − max(F nos sentidos ativos) − T90) / L`, com os parâmetros do preditor. A parte negativa conserva a escala de violação: para `x ≤ 0`, valor `(1+x)/2`. Para `x > 0` e `h > 0`, valor `clip(0,5 + x/(2h))`. Assim, o piso de −1 vale 0, cumprir exatamente o SLA vale 0,5 e a folga sem fila vale 1. Se `h ≤ 0`, o modelo não dispõe de folga positiva: conservar o ramo de violação e sinalizar qualquer `x > 0` como inconsistência do modelo antes do ranking. |
| Recursos | Seja `B` a pegada nominal do serviço pedido em PRB equivalentes. Calcular `nominal_per_cell(NEST)` em DL/UL. Para `shared`, usar a procura nominal, pois a reserva explícita é zero. Para `logical/dedicated`, multiplicá-la pelo fator do dimensionamento nominal de cada sentido. Converter Mbps em PRB com as mesmas capacidades por sentido de `occupied_prb`, somar DL+UL e multiplicar pelo número de células do pedido. Usar `B = max(1 PRB equivalente, B)` como resolução mínima. Para o Δ PRB medido em todas as células tocadas pela ação, valor `clip((1 − ΔPRB/B)/2)`. Libertar B vale 1, variação zero vale 0,5 e consumir B vale 0. Custos superiores a B são possíveis em A2 e em modificações e ficam registados como saturação da escala. |
| Risco para terceiros | O índice pertence aos serviços afetados. Fixar para todos os pedidos uma referência PoC de 0,05 de variação absoluta do índice. Interpolar linearmente entre os pares (Δ índice, valor) `(−1, 1), (−0,05, 0,9), (0, 0,5), (+0,05, 0,1), (+1, 0)`. Assim, uma redução recebe crédito e um aumento extremo continua distinguível de um aumento de 0,05. O ponto de 0,05 é um pressuposto de preferência da PoC, expresso na escala do índice que combina atraso do transporte e perda. |
| Tempo | Valor `clip(1 − minutos/90)`. O prazo do pedido permanece na admissão. |
| Isolamento | Para os níveis 2 a 7 usar, por ordem, `[0,00, 0,10, 0,45, 0,55, 0,90, 1,00]`. Em sensibilidade usar os seis valores equidistantes de 0 a 1. |

### Pesos e comparações

- **Pesos de referência.** O AHP compara o valor de melhorias completas, 0 → 1, nas escalas acima. A matriz recíproca de referência tem entradas iguais a 1, cinco pesos de 0,20 e CR = 0. Aplicar os multiplicadores do intent (normal 1,0, high 1,25, critical 1,5) e renormalizar. Registar o vetor final. O score MAVT é a soma ponderada dos valores fixos. Conservar estes pesos mesmo se uma coluna for constante no pedido. A hipótese de pesos iguais atribui o mesmo valor aos cinco swings completos. A influência observada depende da amplitude percorrida por cada critério.
- **Controlo do efeito da escala.** Calcular MAVT sobre os valores fixos. Depois aplicar min–max por coluna aos mesmos valores, dentro do pedido, e repetir a soma ponderada com o mesmo vetor de pesos. Esta segunda soma mede o efeito da normalização relativa. Comparar **esta segunda soma, TOPSIS e VIKOR** sobre a mesma matriz relativa, os mesmos pesos e todas as alternativas viáveis. TOPSIS usa distância euclidiana aos ideais observados depois da ponderação. VIKOR usa as perdas relativas aos melhores valores e `v = 0,5`. As diferenças restantes incluem a agregação e, no VIKOR, a normalização própria de S e R. A normalização relativa cancela mudanças afins positivas de uma coluna, mas pode conservar efeitos de funções por troços e de saturação. A diferença direta entre o MAVT fixo e o TOPSIS/VIKOR convencional mede o efeito conjunto.
- **Entropia só em sensibilidade.** Calcular por pedido sobre os benefícios fixos, antes do min–max. Para cada coluna não constante, usar proporções por soma, `0 log 0 = 0`, entropia normalizada por `log(m)` e informação `1 − E` (m alternativas). Coluna constante, incluindo toda zero, tem informação zero. Normalizar a informação entre critérios e repetir cada método com a média aritmética dos pesos do intent e dos pesos de entropia (mistura PoC 50/50). Assim varia apenas a ponderação dentro do mesmo método e escala. Se toda a matriz de valores for constante, devolver empate entre todas as viáveis. Com duas alternativas, o min–max daria a mesma informação a todas as colunas variáveis, razão para calcular a entropia antes desse passo.
- **Sensibilidade às âncoras.** Repetir o MAVT de referência com as âncoras largas do diagnóstico, mantendo os pesos. Usar `(1+x)/2` para QoS, a capacidade nominal total DL+UL da área do cenário em PRB equivalentes como B na mesma fórmula de recursos e `(1−Δíndice)/2` para risco. Variar o espaçamento do isolamento separadamente. Reportar amplitudes, saturações, empates e mudanças da primeira escolha. Os resultados da comparação não servem para reajustar as âncoras desta execução.

### Verificação e relatório

- Usar as regras da etapa 4 para zero ou uma viável. Para a comparação com várias viáveis, identificar a dominância na matriz física original com a tolerância já usada na revisão (por coluna, `1e−9 × max(1, maior valor absoluto)`). Manter a matriz inteira no ranking para preservar a comparação com as mesmas opções. Usar essa tolerância relativa também para colunas constantes e empates numéricos em cada escala. Na matriz relativa, omitir as colunas constantes de todos os três cálculos e renormalizar os pesos ativos proporcionalmente. Se nenhuma coluna discriminar, há empate geral.
- No VIKOR, valores menores de Q são preferíveis. Um termo normalizado S ou R com amplitude zero contribui zero para Q. Reportar os primeiros por Q e o conjunto de compromisso segundo a vantagem aceitável `DQ = 1/(m−1)` e a estabilidade (o primeiro por Q tem também o melhor S ou R). Com duas alternativas e amplitudes positivas em S e R, a vantagem de 1 exige o mesmo vencedor nos dois. Se falhar a vantagem, incluir todos os candidatos cuja diferença para o Q mínimo seja inferior a DQ, tratando a igualdade numérica com a tolerância definida acima. Se falhar apenas a estabilidade, incluir também todos os segundos classificados. Um empate no Q mínimo inclui todos os primeiros. Preservar empates e registar o motivo de um conjunto de compromisso múltiplo. [Definição de VIKOR e das condições de compromisso](https://doi.org/10.1016/j.ejor.2006.01.020)
- Testar matriz AHP uniforme e recíproca não uniforme, sinais e pontos de mudança das escalas, invariância da ordem MAVT fixa à inclusão de uma opção com o mesmo pedido e pesos, dominância, colunas constantes, zeros, empates e VIKOR com dois candidatos. Comparar AHP, TOPSIS, VIKOR e entropia com `pymcdm 1.4.1` nos casos com convenções equivalentes e denominadores definidos. Para entropia, usar matrizes estritamente positivas com informação total positiva na comparação com a biblioteca. Confirmar por cálculo analítico que `[0, 0,5, 0,5]` tem entropia `ln(2)/ln(3)`.
- No caso eMBB de downtown, carga média e seed 1, verificar A1:s04 entre os primeiros de todos os métodos de referência, com Q mínimo e incluído no compromisso VIKOR. Em carga média, reportar os dois cenários sobre os respetivos 99 pedidos e destacar os 39 e 57 pedidos com pelo menos duas alternativas físicas não dominadas. Esses números são denominadores de comparação, não valores de m para o VIKOR. Distinguir conjuntos de primeiros idênticos, sobrepostos e disjuntos, bem como a frequência de empates e de compromisso múltiplo. Terminar na etapa 5 e apresentar os testes e o relatório antes de passar à etapa seguinte.

## Decisões da etapa 8 · Twin aprendido

- Treinar com observações horárias dos serviços no estado verdadeiro simulado. Para ambos os twins, estimar a atividade e o fundo a partir do intervalo anterior de dez minutos. O alvo de atraso é o p90 fim a fim no pior sentido ativo. A perda total em qualquer célula viola o SLA, mesmo quando o p90 agregado é finito.
- Conservar o estimador pontual do atraso e o classificador de perda/saturação. Acrescentar um classificador binário para a probabilidade de violação fim a fim, incluindo violações com p90 finito. Recebe as entradas ex ante e o limite de latência do serviço. Escolher separadamente as profundidades pelo MAE e pelo Brier na validação. Comparar a probabilidade com o índice aditivo de transporte e perda do analítico, usando Brier e ROC no mesmo evento observado e nos mesmos casos. Medir também o subconjunto com atraso finito e sem perda.
- Na revisão, usar 4 de novembro de 2013 para calibração inicial, 5–6 para treino, 7 para validação e 8–10 (sexta a domingo) para teste, em hora de Milão. Reajustar em treino + validação. Avaliar separadamente os inventários 1–3 e o inventário 4, reservado para teste. Os tercis de segunda-feira definem bandas horárias de carga para este relatório. Os percentis 10/50/90 continuam a definir os instantes dos cenários da etapa 3.
- Quantificar a incerteza da diferença emparelhada de MAE por bootstrap de horas inteiras. A validação usa a mesma semana simulada da versão anterior. O twin analítico continua a servir a admissão e o ranking.

## Questões em aberto (perguntar antes de assumir)

- Quem rotula os 20–30 cenários de especialistas, e quando.
