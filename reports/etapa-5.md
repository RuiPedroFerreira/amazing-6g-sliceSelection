# Etapa 5 · Preferências e ranking

Especificação: CLAUDE.md, "Decisões da etapa 5" (commit f7c3aa9). Código: `src/slicesel/mcdm/`
(`weights.py`, `scales.py`, `mavt.py`, `topsis.py`, `vikor.py`, `rank.py`). Relatório:
`scripts/stage5_report.py reports/etapa5-pedidos.csv` (carga média, seeds 1–3, 11 zonas × 3 tipos,
cenário original e cobertura alargada; ≈ 25 s). Testes: 339 a passar (`uv run pytest`).

## O que foi implementado

- **Pesos:** AHP pelo vetor próprio com CR (RI de Tummala e Ling, o mesmo do pymcdm). A matriz de
  referência é uniforme: 0,20 × 5, CR = 0. Os multiplicadores do intent são 1,0 / 1,25 / 1,5, com
  renormalização, e cada `Ranking` regista o vetor final.
- **Escalas fixas por pedido** (`request_anchors`): QoS com `h = (L − max F − T90)/L`, recursos com a
  pegada nominal B, risco por troços, tempo de 0 a 90 min e isolamento [0; 0,10; 0,45; 0,55; 0,90; 1].
  Guardam-se os valores brutos, as âncoras, os valores transformados e os critérios fora das
  âncoras. Com `h ≤ 0` e `qos_fit > 0`, o cálculo dá erro antes do ranking. **Isso nunca aconteceu
  nos 198 pedidos.**
- **Referência:** MAVT sobre os valores fixos com os cinco pesos, mesmo quando uma coluna é
  constante.
- **Controlo da escala:** soma ponderada depois de min–max no pedido ("relativa").
- **Controlo do agregador:** relativa, TOPSIS (euclidiano, ideais observados) e VIKOR (v = 0,5)
  usam a mesma matriz relativa. As colunas constantes saem e os pesos ativos renormalizam-se.
- **Compromisso VIKOR:** DQ = 1/(m − 1), com estabilidade e empates. O motivo fica registado.
- **Entropia (sensibilidade):** calcula-se sobre os valores fixos, com 0 log 0 = 0. Cada método
  repete-se com pesos 50/50.
- **Âncoras (sensibilidade):** MAVT com âncoras largas e, à parte, com isolamento equidistante.
- **Testes contra o pymcdm 1.4.1:**
  - AHP com uma matriz não uniforme, incluindo o CR;
  - TOPSIS com min–max;
  - VIKOR, incluindo o caso de coluna constante, que o pymcdm recusa e que aqui se compara com a
    matriz reduzida;
  - entropia em matrizes estritamente positivas.

  O pymcdm diverge com zeros: dá 0,926 / 0,074 em `[[0,1],[0,5,2],[0,5,3]]`. O teste confirma
  `[0; 0,5; 0,5]` → E = ln 2 / ln 3.
- **Teste com dados reais (eMBB downtown, carga média, seed 1):** A1:s04 é a única não dominada.
  Fica em primeiro em todos os métodos, com Q mínimo e compromisso VIKOR {A1:s04} ("vantagem
  aceitável e estável").

## Resultados (carga média)

| | Original | Cobertura alargada |
|---|---|---|
| Pedidos | 99 | 99 |
| Sem viável / uma viável | 12 / 45 | 15 / 26 |
| ≥ 2 viáveis (com ranking) | 42 | 58 |
| ≥ 2 não dominadas | **39** | **57** |
| Primeiro MAVT (tipo) | A1 42 | A1 36, A2 21, A3 1 |
| Primeiro dominado (qualquer método) | 0 | 0 |

Relação entre os conjuntos de primeiros nos pedidos com ≥ 2 não dominadas
(idênticos / sobrepostos / disjuntos):

| Comparação | Original (n = 39) | Alargada (n = 57) |
|---|---|---|
| Escala: MAVT fixo vs relativa | 16 / 12 / 11 | 26 / 12 / 19 |
| Agregador: relativa vs TOPSIS | 39 / 0 / 0 | 57 / 0 / 0 |
| Agregador: relativa vs VIKOR (Q mín.) | 39 / 0 / 0 | 56 / 1 / 0 |
| Conjunto: MAVT fixo vs TOPSIS | 16 / 12 / 11 | 26 / 12 / 19 |
| Conjunto: MAVT fixo vs VIKOR | 16 / 12 / 11 | 27 / 11 / 19 |
| Ponderação, MAVT: intent vs 50/50 entropia | 27 / 0 / 12 | 38 / 0 / 19 |
| Ponderação, relativa / TOPSIS / VIKOR | 15 / 12 / 12 | 30 / 12 / 15 (VIKOR 30 / 11 / 16) |
| Âncoras largas (MAVT) | 38 / 0 / 1 | 55 / 0 / 2 |
| Isolamento equidistante (MAVT) | 27 / 0 / 12 | 39 / 0 / 18 |

Com as 42 e 58 com ≥ 2 viáveis, os números quase não mudam (tabela completa na saída do script).

### Leitura

1. **O agregador quase não conta; a escala sim.** Sobre a mesma matriz relativa, a soma, o TOPSIS e
   o VIKOR dão o mesmo conjunto de primeiros em 95 dos 96 pedidos. Todas as diferenças face ao MAVT de referência
   vêm do min–max dentro do pedido.

2. **Os 11 disjuntos (original) são todos A1 no MAVT e A3 na relativa**, quase sempre com três
   viáveis. Exemplo: URLLC, university_campus, seed 1.
   - O A3 melhora o QoS (`qos_fit` 0,460 vs 0,424), o isolamento (5 vs 4) e o risco (0 vs 0,003).
     Custa 15 min contra 0 e mais 589 PRB.
   - Nas escalas fixas, essas melhorias valem pouco: QoS +0,036, isolamento +0,10, risco +0,024.
     As perdas pesam mais: tempo −0,17 e recursos −0,33 (o A3 satura em 0).
   - O min–max estica cada diferença até à amplitude completa. O A3 ganha três colunas inteiras
     contra duas, e com pesos iguais passa à frente.

   É o efeito que o controlo devia isolar. Na cobertura alargada há mais 8 disjuntos, de A2 no MAVT
   para A3 na relativa, pelo mesmo mecanismo.

3. **Os 12 sobrepostos são empates na relativa (todos A1 + A3).** Em 11 deles só discriminam o
   isolamento e o tempo:
   - o A1 é melhor num, o A3 no outro;
   - o min–max dá-lhes (1, 0) e (0, 1);
   - com pesos iguais, os scores empatam exatamente.

   É um artefacto da normalização relativa com duas colunas ativas, não um empate de preferência. O
   MAVT fixo separa-os (A1).

4. **Entropia e isolamento equidistante mudam os mesmos pedidos.** As mudanças são A1 → A3 (12 no
   original; 19 e 18 na alargada, com A2 → A3 incluído). No original, os 12 pedidos coincidem nas
   duas análises; na alargada, coincidem 18 dos 19.
   - Nesses pedidos, a margem do MAVT entre o primeiro e o segundo é pequena: 0,013 em score médio,
     contra uma mediana de 0,049 em todos os pedidos.
   - A escolha entre partilhar um slice `logical` (nível 4) e criar um próprio (nível 5) depende do
     valor dado ao slice próprio. Na referência, esse degrau vale 0,10; no espaçamento
     equidistante, vale 0,20.

   É a decisão de preferência mais sensível da PoC.

5. **As âncoras largas quase não mudam nada:** 1 pedido no original e 2 na alargada, todos URLLC.
   Exemplo: stadium troca A1:s06 por A1:s08.

6. **O VIKOR raramente dá um compromisso único:** é múltiplo em 38 de 42 pedidos no original e em
   47 de 58 na alargada.
   - Com m = 2, DQ = 1 exige o mesmo vencedor em S e em R.
   - Com m = 3, DQ = 0,5.
   - Motivos: "sem vantagem aceitável" em 26 e 36 pedidos, "empate no Q mínimo" em 12 e 11.

   O primeiro por Q coincide com o da relativa; o conjunto de compromisso diz sobretudo que as
   alternativas estão próximas.

7. **Amplitudes dos valores fixos nos pedidos com ranking** (mediana / máx.):

   | Critério | Original | Alargada |
   |---|---|---|
   | QoS | 0,004 / 0,045 | 0,004 / 0,037 |
   | Recursos | 0,25 / 0,5 | 0,11 / 0,5 |
   | Isolamento | 0,10 / 0,45 | 0,10 / 0,45 |
   | Risco | 0,002 / 0,49 | 0,001 / 0,50 |
   | Tempo | 0,17 | 0,17 |

   Com estas âncoras, o QoS quase não discrimina, porque as alternativas viáveis têm folgas
   semelhantes. O tempo e os recursos dominam a decisão.

8. **Saturação dos recursos:** o ΔPRB passa de B em 38 alternativas no original e em 83 na
   alargada. São quase todas A2, cujo redimensionamento abrange a reserva do anfitrião.
   - O valor satura em 0: dois A2 com custos diferentes acima de B ficam iguais neste critério.
   - Está registado em `outside`.
   - Não altera nenhuma primeira escolha (com âncoras largas, sem saturação, só mudam 1 e 2
     pedidos, e por outro motivo).

## Pontos para decisão (não alterei nada)

- **Valor do slice próprio (nível 4 → 5):** é a principal fonte de sensibilidade (ponto 4). Os
  valores atuais são pressupostos PoC; convém confirmá-los com o operador, ou no conjunto rotulado
  por especialistas.
- **Saturação dos recursos em A2 (ponto 8):** fica registada e não muda escolhas; pode manter-se.

## Ficheiros

- `src/slicesel/mcdm/*.py`, `tests/mcdm/*.py`
- `tests/test_real_data.py::test_downtown_embb_medium_seed1_a1_is_first_in_every_method`
- `scripts/stage5_report.py`, `reports/etapa5-pedidos.csv`: uma linha por pedido e cenário, com a
  matriz bruta, os valores, as âncoras e os primeiros de cada método.
