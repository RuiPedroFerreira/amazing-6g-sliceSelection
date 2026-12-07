# Etapa 4 · Matching, viabilidade e critérios

Em carga média, a mediana foi de oito alternativas viáveis por pedido e 10 dos 99 pedidos originaram contraproposta. Em carga alta houve 11 contrapropostas. Estes resultados permitem prosseguir segundo as regras de paragem do briefing.

Cada nível cruza os três NESTs de referência com as onze zonas Milan e as seeds de inventário 1, 2 e 3. Os critérios usam o perfil temporal do serviço na respetiva zona. K conta os anfitriões compatíveis antes das restrições. Em cada nível, K tomou os valores 2, 5, 6, 7, 8, 9 e 10 em onze pedidos cada, e 11 em 22 pedidos. Houve 897 alternativas geradas por nível.

| Carga | Pedidos | Viáveis no total | Mediana por pedido | Escolha única | Contraproposta com relaxação viável |
|---|---:|---:|---:|---:|---:|
| Baixa | 99 | 790 | 9 | 0 | 6 (6,1 %) |
| Média | 99 | 770 | 8 | 1 | 10 (10,1 %) |
| Alta | 99 | 761 | 8 | 0 | 11 (11,1 %) |

Distribuição do número de alternativas viáveis. Cada entrada conta pedidos.

| Carga | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baixa | 6 | 0 | 3 | 9 | 3 | 1 | 6 | 11 | 10 | 12 | 6 | 9 | 19 | 4 |
| Média | 10 | 1 | 0 | 9 | 2 | 1 | 6 | 11 | 10 | 12 | 6 | 8 | 19 | 4 |
| Alta | 11 | 0 | 0 | 9 | 3 | 1 | 6 | 11 | 10 | 12 | 6 | 8 | 18 | 4 |

## Efeito das alterações no conjunto de viáveis

Comparação por identificador de alternativa, sobre os mesmos pedidos e seeds. As primeiras correções, de `f9832bc` a `b5331c9`, preservaram os conjuntos nos 297 pedidos. A passagem a `b237a05` introduziu a conservação de capacidade com o fundo. A revisão atual passa a dimensionar A2 com os serviços presentes em cada célula. Todos estes pedidos de referência têm débitos individuais abaixo da capacidade nominal. Na amostra, as listas de alternativas geradas coincidiram entre as versões. Os caminhos novos de modificação de inquilinos e a deduplicação de ajustar/recriar são exercitados em testes.

| Carga | Conservação, pedidos alterados | Alternativas retiradas | Revisão atual, pedidos alterados | Alternativas recuperadas |
|---|---:|---:|---:|---:|
| Baixa | 4 | 14 | 4 | 13 |
| Média | 1 | 2 | 1 | 1 |
| Alta | 1 | 5 | 1 | 4 |

O controlo emparelhado que troca apenas o cálculo da latência obteve exatamente os mesmos IDs viáveis nos 297 pedidos. O efeito sobre o SLA e a adequação do QoS está detalhado no [relatório da etapa 3.1](etapa-3.1.md).

## Critérios constantes

Cada célula mostra quantas matrizes têm amplitude ≤ 10⁻⁹ × max(1, maior valor absoluto da coluna). O denominador inclui apenas pedidos com pelo menos duas alternativas viáveis. O risco é o maior aumento do índice aditivo de transporte entre os outros serviços afetados, incluindo a componente de perda total.

| Carga | Matrizes | Adequação do QoS | Custo em PRB | Isolamento | Risco | Tempo |
|---|---:|---:|---:|---:|---:|---:|
| Baixa | 93 | 26 (28 %) | 25 (27 %) | 5 (5 %) | 79 (85 %) | 5 (5 %) |
| Média | 88 | 23 (26 %) | 25 (28 %) | 1 (1 %) | 54 (61 %) | 1 (1 %) |
| Alta | 88 | 35 (40 %) | 51 (58 %) | 2 (2 %) | 53 (60 %) | 2 (2 %) |

## Exemplo de matriz

Pedido URLLC na zona downtown, em carga média. A escala de isolamento tem seis níveis de 2 a 7. A potência incremental está disponível em watts em `Assessment.power_delta_w`. A matriz contém os cinco critérios que entram na decisão.

| Alternativa | Adequação do QoS | Δ PRB | Isolamento | Δ risco | Tempo (min) |
|---|---:|---:|---:|---:|---:|
| A2:s06 | 0,48968 | 901,729 | 4 | 0,00000 | 5 |
| A2:s09 | 0,48968 | 901,729 | 4 | 0,00000 | 5 |
| A3 | 0,48968 | 901,729 | 5 | 0,00000 | 15 |

O exemplo usa a seed 2. Os dois A2 empatam à precisão apresentada e colocam o serviço em anfitriões diferentes. O número de alternativas viáveis pode, assim, exceder o número de vetores distintos para o ranking.

Para reproduzir as contagens, usar o modo `atual` de `scripts/review_scenarios.py` para cada nível e seed. Para a comparação de viabilidade, executar o modo `viaveis` apontando `PYTHONPATH` para o `src` de cada revisão histórica e `SLICESEL_DATA_DIR` para o mesmo diretório de dados. A experiência usa pedidos de criação e três inventários por nível. O desempenho relativo das políticas será medido depois da implementação do MCDM.
