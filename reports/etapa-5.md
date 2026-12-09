# Etapa 5 · Preferências e ranking

Especificação: CLAUDE.md, "Decisões da etapa 5" (commit f7c3aa9). Código: `src/slicesel/mcdm/`
(`weights.py`, `scales.py`, `mavt.py`, `topsis.py`, `vikor.py`, `rank.py`). Relatório:
`scripts/stage5_report.py reports/etapa5-pedidos.csv` (carga média, seeds 1–3, 11 zonas × 3 tipos,
cenário original e cobertura alargada; ≈ 25 s). Testes: 539 a passar, 8 saltados (`uv run pytest`, 9 dez 2026).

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

**Revisão de 9 dez 2026 (calibração no mês).** Os resultados usam a calibração das três semanas de 4–24 nov 2013 e o novo instante de carga média (ter 12 nov, 22h00). O código do MCDM não mudou. As conclusões mantêm-se: o agregador quase não conta, a escala sim; entropia e isolamento equidistante mudam os mesmos pedidos; as âncoras largas quase não mudam nada. Mudaram os denominadores (40 e 56 pedidos com pelo menos duas alternativas não dominadas, antes 39 e 57) e alguns casos concretos. No eMBB stadium seed 1, que era a única mudança por saturação dos recursos, os dois A1 passaram a ficar abaixo de B; os A2 desse pedido continuam acima. Prolongar a penalização acima de B não altera nenhuma primeira escolha nas duas coberturas.

| | Original | Cobertura alargada |
|---|---|---|
| Pedidos | 99 | 99 |
| Sem viável / uma viável | 11 / 45 | 14 / 27 |
| ≥ 2 viáveis (com ranking) | 43 | 58 |
| ≥ 2 não dominadas | **40** | **56** |
| Primeiro MAVT (tipo) | A1 43 | A1 37, A2 21 |
| Primeiro dominado (qualquer método) | 0 | 0 |

Relação entre os conjuntos de primeiros nos pedidos com ≥ 2 não dominadas
(idênticos / sobrepostos / disjuntos):

| Comparação | Original (n = 40) | Alargada (n = 56) |
|---|---|---|
| Escala: MAVT fixo vs relativa | 14 / 16 / 10 | 21 / 16 / 19 |
| Agregador: relativa vs TOPSIS | 40 / 0 / 0 | 56 / 0 / 0 |
| Agregador: relativa vs VIKOR (Q mín.) | 40 / 0 / 0 | 55 / 1 / 0 |
| Conjunto: MAVT fixo vs TOPSIS | 14 / 16 / 10 | 21 / 16 / 19 |
| Conjunto: MAVT fixo vs VIKOR | 14 / 16 / 10 | 22 / 15 / 19 |
| Ponderação, MAVT: intent vs 50/50 entropia | 28 / 0 / 12 | 37 / 0 / 19 |
| Ponderação, relativa / TOPSIS / VIKOR | 14 / 16 / 10 | 27 / 16 / 13 (VIKOR 27 / 15 / 14) |
| Âncoras largas (MAVT) | 39 / 0 / 1 | 55 / 0 / 1 |
| Isolamento equidistante (MAVT) | 28 / 0 / 12 | 37 / 0 / 19 |

Com as 43 e 58 com ≥ 2 viáveis, os números quase não mudam (tabela completa na saída do script).

### Leitura

1. **O agregador quase não conta; a escala sim.** Nos 96 pedidos com escolha entre alternativas
   não dominadas (40 + 56), os três agregadores aplicados à mesma matriz relativa (soma, TOPSIS e
   VIKOR pelo Q mínimo) dão conjuntos de primeiros idênticos em 95. No outro (mMTC industrial_zone, seed 3, cobertura
   alargada), a soma relativa e o TOPSIS empatam A2:s07 com A3 e o VIKOR escolhe só A2:s07. Já a mudança de escala (MAVT fixo → soma relativa) dá primeiros disjuntos em 29
   dos 96 (10 + 19).

2. **Dos 10 disjuntos (original), 9 são A1 no MAVT e A3 na relativa**, quase sempre com três
   viáveis. Exemplo: URLLC, university_campus, seed 1.
   - O A3 melhora o QoS (`qos_fit` 0,489 vs 0,480), o isolamento (5 vs 4) e o risco (0 vs 0,0005).
     Custa 15 min contra 0 e mais 899 PRB (o A1 ocupa reserva ociosa e custa 0).
   - Nas escalas fixas, essas melhorias valem pouco: QoS +0,009, isolamento +0,10, risco +0,004.
     As perdas pesam mais: tempo −0,17 e recursos −0,50 (o A3 satura em 0).
   - O min–max estica cada diferença até à amplitude completa. O A3 ganha três colunas inteiras
     contra duas, e com pesos iguais passa à frente.

   O décimo é o eMBB stadium, seed 1: o MAVT escolhe A1:s06 (menos 50 PRB) e a relativa A1:s08
   (`qos_fit` 0,2296 vs 0,2289), porque o min–max dá a amplitude completa a uma diferença de QoS
   de 0,0013 nas escalas fixas. É o efeito que o controlo devia isolar. Na cobertura alargada há
   19 disjuntos: 8 de A1 e 10 de A2 no MAVT para A3 na relativa, pelo mesmo mecanismo, e 1 de A1
   para A2.

3. **Os 16 sobrepostos são empates na relativa (todos A1 + A3).** Em 12 deles só discriminam o
   isolamento e o tempo:
   - o A1 é melhor num, o A3 no outro;
   - o min–max dá-lhes (1, 0) e (0, 1);
   - com pesos iguais, os scores empatam exatamente.

   É um artefacto da normalização relativa com duas colunas ativas, não um empate de preferência. O
   MAVT fixo separa-os (A1).

4. **Entropia e isolamento equidistante mudam os mesmos pedidos.** No original, os 12
   pedidos coincidem nas duas análises; na alargada, os 19. Nesses pedidos, a diferença de score
   MAVT entre o primeiro e o segundo é pequena: em média 0,011 no original e 0,006 na alargada,
   contra medianas de 0,059 e 0,047 em todos os pedidos com ranking.

   O espaçamento equidistante muda vários degraus da escala ao mesmo tempo. Para separar os efeitos
   (verificação com as matrizes sem arredondamento), o nível do primeiro antes → depois é:

   | Mudança no conjunto de primeiros do MAVT | Original | Alargada |
   |---|---:|---:|
   | Só o nível 5 sobe de 0,55 para 0,65 (degrau 4 → 5 de 0,10 para 0,20) | 0 de 43 | 9 de 58 (todas 4 → 5) |
   | Escala toda equidistante | 12 de 43 (todas 2 → 3) | 19 de 58 (10 de 2 → 3, 9 de 4 → 5) |

   - No original, as mudanças vêm do degrau 2 → 3: passar de inquilino de um slice `shared` a
     slice `shared` próprio, que vale 0,10 na referência e 0,20 no espaçamento equidistante.
   - Na semana original havia também um caso 4 → 3 (a escala equidistante reduz o degrau 3 → 4 de
     0,35 para 0,20); com a calibração do mês, desapareceu.
   - O degrau 4 → 5 (slice `logical` próprio) só conta na cobertura alargada, com 9 pedidos.

   Os valores do slice próprio dentro de cada nível são as preferências mais sensíveis da PoC.
   Com pesos iguais e a escala de 90 min, um ganho de 0,10 em isolamento compensa 9 min a mais de
   implementação, mantendo o resto igual, e um ganho de 0,20 compensa 18 min. É o que decide se
   vale a pena esperar os 15 min do A3.

5. **As âncoras largas quase não mudam nada:** 1 pedido no original e 1 na alargada, o mesmo
   URLLC stadium, seed 1, que troca A1:s06 por A1:s08.

6. **O VIKOR raramente dá um compromisso único:** é múltiplo em 39 de 43 pedidos no original e em
   48 de 58 na alargada.
   - Com m = 2, DQ = 1 exige o mesmo vencedor em S e em R.
   - Com m = 3, DQ = 0,5.
   - Motivos: "sem vantagem aceitável" em 23 e 33 pedidos, "empate no Q mínimo" em 16 e 15.

   O primeiro por Q coincide com o da relativa; o conjunto de compromisso diz sobretudo que as
   alternativas estão próximas.

7. **Amplitudes dos valores fixos nos pedidos com ranking** (mediana / máx.):

   | Critério | Original | Alargada |
   |---|---|---|
   | QoS | 0,001 / 0,055 | 0,002 / 0,038 |
   | Recursos | 0,28 / 0,5 | 0,12 / 0,5 |
   | Isolamento | 0,10 / 0,45 | 0,10 / 0,45 |
   | Risco | 0,000 / 0,29 | 0,000 / 0,10 |
   | Tempo | 0,17 | 0,17 |

   Com estas âncoras, o QoS quase não discrimina, porque as alternativas viáveis têm folgas
   semelhantes. O risco é constante em mais de metade das matrizes. O tempo e os recursos dominam
   a decisão.

8. **Saturação dos recursos:** o ΔPRB passa de B em 34 alternativas no original e em 81 na
   alargada. São quase todas A2, cujo redimensionamento abrange a reserva do anfitrião.
   - O valor satura em 0: dois A2 com custos diferentes acima de B ficam iguais neste critério.
   - Está registado em `outside`.
   - Prolongando linearmente a penalização acima de B, só para este diagnóstico (mesmos B, pesos e
     restantes critérios), nenhuma primeira escolha muda. Na semana original mudava uma, o eMBB
     stadium seed 1 (A1:s08 → A1:s06, com 1,595 e 1,580 × B); com a calibração do mês, esses A1
     consomem menos de B (os A2 continuam acima) e o MAVT já escolhe A1:s06.
   - O piso fica como preferência explícita da PoC: acima de B, consumir mais não piora o valor.

## Decisões e perguntas para o operador

- **Isolamento:** mantém-se o degrau de 0,10 entre os níveis 4 e 5, como pressuposto da PoC. Para
  validar com o operador, são duas perguntas distintas, porque os resultados mostram que a
  distinção importa:
  - quanto vale passar de inquilino a slice próprio dentro de `shared` (2 → 3)?
  - e dentro de `logical` (4 → 5)?

  Formulação concreta: compensa esperar os 15 min do A3 (0,17 em tempo) em troca desse ganho?
- **Saturação dos recursos:** mantém-se o piso em 0 acima de B, como preferência explícita; com a
  calibração do mês não muda nenhuma primeira escolha (ponto 8).

## Ficheiros

- `src/slicesel/mcdm/*.py`, `tests/mcdm/*.py`
- `tests/test_real_data.py::test_downtown_embb_medium_seed1_a1_is_first_in_every_method`
- `scripts/stage5_report.py`, `reports/etapa5-pedidos.csv`: uma linha por pedido e cenário, com a
  matriz bruta, os valores, as âncoras e os primeiros de cada método.
