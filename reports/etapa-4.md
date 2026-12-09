# Etapa 4 · Matching, viabilidade e critérios

**A regra de paragem da etapa 4 disparou.** Com carga média, a mediana é de uma alternativa viável por pedido, abaixo do limiar de 2. A contraproposta fica em 11 de 99 pedidos (abaixo dos 50 %), e com carga alta há contraproposta (11 pedidos). Os números são do código com o ponto 8 da revisão externa completo (`7198fed`).

**Revisão de 9 dez 2026 (calibração no mês).** Os números passam a usar a calibração das três semanas de 4–24 nov 2013 (relatório da etapa 3 recalibrada) e os respetivos instantes de carga. A regra de paragem continua a disparar pelo mesmo motivo. Com carga média, as alternativas viáveis passaram de 169 para 172, os pedidos com pelo menos duas de 42 para 43 e os pedidos sem nenhuma de 12 para 11. K não muda, porque o matching só compara requisitos. A secção «Efeito do ponto 8» conserva os números da semana original, porque compara commits anteriores.

Cada nível cruza os três NESTs de referência com as onze zonas Milan e as seeds de inventário 1, 2 e 3: 99 pedidos de criação por nível. Os critérios usam o perfil temporal do serviço na respetiva zona. K conta os anfitriões compatíveis antes das restrições. Em cada nível, K tomou os valores 2, 5, 6, 7, 8, 9 e 10 em onze pedidos cada, e 11 em 22 pedidos. O matching só compara requisitos, por isso K não depende da carga.

| Carga | Pedidos | Geradas | Viáveis no total | Mediana por pedido | Uma só viável | Com ≥ 2 viáveis | Sem viável (contraproposta) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baixa | 99 | 207 | 176 | 1 | 45 | 44 | 10 (10,1 %) |
| Média | 99 | 207 | 172 | 1 | 45 | 43 | 11 (11,1 %) |
| Alta | 99 | 207 | 172 | 1 | 45 | 43 | 11 (11,1 %) |

Em todos os pedidos sem alternativa viável, a contraproposta encontrou pelo menos uma relaxação que torna alguma alternativa viável.

Distribuição do número de alternativas viáveis. Cada entrada conta pedidos.

| Carga | 0 | 1 | 2 | 3 | 4 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Baixa | 10 | 45 | 10 | 29 | 1 | 4 |
| Média | 11 | 45 | 10 | 29 | 0 | 4 |
| Alta | 11 | 45 | 10 | 29 | 0 | 4 |

Alternativas viáveis por tipo, no total dos 99 pedidos: A1 52 / 50 / 50, A2 35 / 34 / 34, A3 89 / 88 / 88 (baixa / média / alta).

## Efeito do ponto 8 (semana original, 4–10 nov)

Duas alterações, no mesmo commit: (1) A2 só se gera quando a área do pedido interseta a cobertura atual do anfitrião, incluindo a dos seus inquilinos; alargar um slice a uma zona disjunta é, na prática, criar, e fica representado pelo A3; (2) alternativas com o mesmo estado físico por célula (isolamento, reservas DL/UL e serviços agrupados por slice, identificados pelo id estável) fundem-se, ficando a de menor tempo.

A tabela mede, nos mesmos 99 pedidos por nível, o código anterior (`dfea99f`), o mesmo código contando só estados físicos distintos, e o código atual.

| Carga | Mediana `dfea99f` | Mediana de estados físicos distintos (`dfea99f`) | Mediana atual | Pedidos com ≥ 2: `dfea99f` → distintos → atual | Pedidos sem viável: `dfea99f` → atual |
|---|---:|---:|---:|---:|---:|
| Baixa | 9 | 2 | 1 | 93 → 68 → 43 | 6 → 10 |
| Média | 8 | 2 | 1 | 88 → 66 → 42 | 10 → 12 |
| Alta | 8 | 2 | 1 | 88 → 65 → 41 | 11 → 13 |

- **É o filtro de sobreposição que faz disparar a regra de paragem.** A fusão por estado físico, sozinha, baixa a mediana de 8 para 2, que fica no limiar (a regra é estritamente inferior a 2). O filtro baixa-a de 2 para 1. Os duplicados inflacionavam a escolha apresentada na versão anterior deste relatório, mas não explicam sozinhos a paragem.
- **O filtro retira também escolhas reais.** Com carga média, 24 pedidos passam de pelo menos dois estados físicos distintos para uma só alternativa viável. Todos pedem `shared`, e os A2 disjuntos removidos incluem anfitriões `logical`: colocar o pedido `shared` num `logical` de outra zona dá um estado diferente do A3 (há reserva). As três seeds só têm slices `shared` e `logical`. É, na prática, uma criação com isolamento acima do pedido, que o A3 não oferece; poderá voltar como variante do A3, se se decidir.
- **Alguns pedidos ficam sem alternativa** (6 → 10, 10 → 12, 11 → 13): pedidos cuja única alternativa viável era um A2 disjunto.

## Causa de fundo

Com o filtro, 55 a 56 dos 99 pedidos por nível não têm nenhum A1 viável (mediana 0). As zonas não se sobrepõem, os pedidos coincidem com zonas inteiras e cada cenário tem 9 a 11 slices para 11 zonas × 3 tipos. A compatibilidade por requisitos (ponto 2) aumentou K, mas a sobreposição de áreas continua rara. Decidir como mudar os cenários (áreas parciais, slices em várias zonas, mais slices por zona, intents de reutilização) fica para o Rui.

## Critérios constantes

Cada célula conta as matrizes com amplitude ≤ 10⁻⁹ × max(1, maior valor absoluto da coluna). O denominador inclui só pedidos com pelo menos duas alternativas viáveis. Isolamento e tempo nunca foram constantes.

| Carga | Matrizes | Adequação do QoS | Custo em PRB | Isolamento | Risco | Tempo |
|---|---:|---:|---:|---:|---:|---:|
| Baixa | 44 | 13 (30 %) | 12 (27 %) | 0 | 39 (89 %) | 0 |
| Média | 43 | 12 (28 %) | 12 (28 %) | 0 | 24 (56 %) | 0 |
| Alta | 43 | 13 (30 %) | 12 (28 %) | 0 | 15 (35 %) | 0 |

## Exemplos

O pedido URLLC em downtown, carga média, seed 2 (o exemplo da versão anterior) tem agora só o A3 viável: os A2:s06 e A2:s09 eram alargamentos a zonas disjuntas, com o mesmo estado do A3. É o teste de aceitação em `tests/test_real_data.py`.

Exemplo com escolha: pedido eMBB em downtown, carga média, seed 1 (K = 7).

| Alternativa | Adequação do QoS | Δ PRB | Isolamento | Δ risco | Tempo (min) |
|---|---:|---:|---:|---:|---:|
| A1:s04 | 0,23435 | 742,48 | 4 | 0,00000 | 0 |
| A2:s04 | 0,23435 | 2 374,23 | 4 | 0,00000 | 5 |
| A3 | 0,23256 | 1 281,12 | 3 | 0,00000 | 15 |

O anfitrião s04 é `logical` e o pedido é `shared` (eMBB de referência), por isso A1 e A2 têm isolamento 4 e o A3 tem 3 (`shared` próprio). A potência incremental está em `Assessment.power_delta_w` e não entra na matriz.

Para reproduzir: `python scripts/review_scenarios.py atual <nível> <seed> saida.json` para cada nível e seed 1–3, com o Python do projeto. A comparação com `dfea99f` fez-se com o mesmo cálculo sobre esse commit. O desempenho relativo das políticas será medido depois da implementação do MCDM.
