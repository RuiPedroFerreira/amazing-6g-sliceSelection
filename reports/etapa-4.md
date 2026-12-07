# Etapa 4 · Matching, viabilidade e critérios

**A regra de paragem da etapa 4 disparou.** Com carga média, a mediana é de uma alternativa viável por pedido, abaixo do limiar de 2. A contraproposta fica em 12 de 99 pedidos (abaixo dos 50 %), e com carga alta há contraproposta (13 pedidos). Os números são do código com o ponto 8 da revisão externa completo (`7198fed`).

Cada nível cruza os três NESTs de referência com as onze zonas Milan e as seeds de inventário 1, 2 e 3: 99 pedidos de criação por nível. Os critérios usam o perfil temporal do serviço na respetiva zona. K conta os anfitriões compatíveis antes das restrições. Em cada nível, K tomou os valores 2, 5, 6, 7, 8, 9 e 10 em onze pedidos cada, e 11 em 22 pedidos. O matching só compara requisitos, por isso K não depende da carga.

| Carga | Pedidos | Geradas | Viáveis no total | Mediana por pedido | Uma só viável | Com ≥ 2 viáveis | Sem viável (contraproposta) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baixa | 99 | 207 | 173 | 1 | 46 | 43 | 10 (10,1 %) |
| Média | 99 | 207 | 169 | 1 | 45 | 42 | 12 (12,1 %) |
| Alta | 99 | 207 | 166 | 1 | 45 | 41 | 13 (13,1 %) |

Em todos os pedidos sem alternativa viável, a contraproposta encontrou pelo menos uma relaxação que torna alguma alternativa viável.

Distribuição do número de alternativas viáveis. Cada entrada conta pedidos.

| Carga | 0 | 1 | 2 | 3 | 5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baixa | 10 | 46 | 10 | 29 | 4 |
| Média | 12 | 45 | 10 | 28 | 4 |
| Alta | 13 | 45 | 10 | 27 | 4 |

Alternativas viáveis por tipo, no total dos 99 pedidos: A1 50 / 48 / 47, A2 35 / 34 / 33, A3 88 / 87 / 86 (baixa / média / alta).

## Efeito do ponto 8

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

Com o filtro, 56 a 58 dos 99 pedidos por nível não têm nenhum A1 viável (mediana 0). As zonas não se sobrepõem, os pedidos coincidem com zonas inteiras e cada cenário tem 9 a 11 slices para 11 zonas × 3 tipos. A compatibilidade por requisitos (ponto 2) aumentou K, mas a sobreposição de áreas continua rara. Decidir como mudar os cenários (áreas parciais, slices em várias zonas, mais slices por zona, intents de reutilização) fica para o Rui.

## Critérios constantes

Cada célula conta as matrizes com amplitude ≤ 10⁻⁹ × max(1, maior valor absoluto da coluna). O denominador inclui só pedidos com pelo menos duas alternativas viáveis. Isolamento e tempo nunca foram constantes.

| Carga | Matrizes | Adequação do QoS | Custo em PRB | Isolamento | Risco | Tempo |
|---|---:|---:|---:|---:|---:|---:|
| Baixa | 43 | 13 (30 %) | 12 (28 %) | 0 | 39 (91 %) | 0 |
| Média | 42 | 11 (26 %) | 11 (26 %) | 0 | 19 (45 %) | 0 |
| Alta | 41 | 14 (34 %) | 11 (27 %) | 0 | 14 (34 %) | 0 |

## Exemplos

O pedido URLLC em downtown, carga média, seed 2 (o exemplo da versão anterior) tem agora só o A3 viável: os A2:s06 e A2:s09 eram alargamentos a zonas disjuntas, com o mesmo estado do A3. É o teste de aceitação em `tests/test_real_data.py`.

Exemplo com escolha: pedido eMBB em downtown, carga média, seed 1 (K = 7).

| Alternativa | Adequação do QoS | Δ PRB | Isolamento | Δ risco | Tempo (min) |
|---|---:|---:|---:|---:|---:|
| A1:s04 | 0,23290 | 858,54 | 4 | 0,00000 | 0 |
| A2:s04 | 0,23290 | 2 374,23 | 4 | 0,00000 | 5 |
| A3 | 0,23146 | 1 312,95 | 3 | 0,00000 | 15 |

O anfitrião s04 é `logical` e o pedido é `shared` (eMBB de referência), por isso A1 e A2 têm isolamento 4 e o A3 tem 3 (`shared` próprio). A potência incremental está em `Assessment.power_delta_w` e não entra na matriz.

Para reproduzir: `python scripts/review_scenarios.py atual <nível> <seed> saida.json` para cada nível e seed 1–3, com o Python do projeto. A comparação com `dfea99f` fez-se com o mesmo cálculo sobre esse commit. O desempenho relativo das políticas será medido depois da implementação do MCDM.
