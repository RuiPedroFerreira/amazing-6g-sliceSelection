# Etapa 3.1 · Atraso fim a fim e cumprimento do SLA

A soma dos p90 e a convolução deram classificações diferentes em 20 das 930 observações do estado verdadeiro. Em 19 casos o serviço passou a cumprir o SLA e num caso passou a violá-lo. Os 93 serviços dos inventários cumpriram o SLA previsto com ambos os cálculos.

A comparação usa os dados processados Milan e UdG/UPC do projeto, os três instantes de carga da cidade e as seeds de inventário 1, 2 e 3. A eficiência e os pisos rádio por célula vêm da seed 99. Para cada inventário há dez sorteios de atividade e transporte, com seed igual a 1 000 × seed do inventário + índice de 0 a 9. O preditor é determinístico em cada snapshot.

## Efeito isolado da convolução

Para cada serviço e observação, a referência aditiva usa os p90 marginais obtidos no próprio sorteio. Na convolução, rádio e transporte pertencem à mesma célula e são independentes condicionados à célula. A mistura usa os pesos de tráfego. O KPI é o maior p90 entre os sentidos ativos. Uma perda total em qualquer célula conta como violação de disponibilidade.

| Carga | Serviços previstos | Previsto, cumpre → viola | Previsto, viola → cumpre | Observações verdadeiras | Verdadeiro, cumpre → viola | Verdadeiro, viola → cumpre |
|---|---:|---:|---:|---:|---:|---:|
| Baixa | 31 | 0 | 0 | 310 | 0 | 7 |
| Média | 31 | 0 | 0 | 310 | 0 | 6 |
| Alta | 31 | 0 | 0 | 310 | 1 | 6 |

No exemplo eMBB DL de nove células, oito a ρ = 0,05 e uma a ρ = 0,80, o orçamento aditivo dá 11,431 ms e a convolução dá 12,138 ms. Em cada integral usaram-se 96 nós de Gauss–Legendre sobre os quantis do transporte, concentrados nas caudas. A repetição com 1 024 nós conservou a classificação da observação verdadeira mais próxima do alvo em cada um dos nove inventários. A maior diferença absoluta nesses nove casos foi inferior a 0,000001 ms. O maior excesso observado na grelha anterior de **uma célula** foi 6,8 %.

## Comparação com a tag `etapa-3`

Cada seta mostra o resultado da tag e o da implementação atual, pelos mesmos níveis, seeds e tipos. Esta comparação inclui a introdução do piso rádio, o dimensionamento por sentido e as correções posteriores. O erro é a mediana de 100 × (p90 previsto / p90 verdadeiro − 1) nas observações em que ambos são finitos. As taxas de violação incluem todas as observações. A última coluna mostra a média do índice de transporte em cada versão. A versão atual inclui a probabilidade de perda total em qualquer célula.

| Carga | Tipo | Serviços admitidos, tag → atual | Observações finitas, tag → atual | Erro mediano (%) | Violação prevista (%) | Violação verdadeira (%) | Índice médio |
|---|---|---:|---:|---:|---:|---:|---:|
| Baixa | URLLC | 13 → 13 | 130 → 130 | -10,5 → -4,8 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0022 → 0,0060 |
| Baixa | eMBB | 12 → 12 | 120 → 120 | -2,1 → -0,7 | 0,0 → 0,0 | 0,8 → 7,5 | 0,0067 → 0,0611 |
| Baixa | mMTC | 6 → 6 | 60 → 60 | 3,3 → -0,5 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0106 → 0,0153 |
| Média | URLLC | 13 → 13 | 130 → 130 | -11,2 → -5,4 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0026 → 0,0061 |
| Média | eMBB | 12 → 12 | 120 → 120 | -4,6 → -1,1 | 0,0 → 0,0 | 0,8 → 8,3 | 0,0077 → 0,0704 |
| Média | mMTC | 6 → 6 | 60 → 60 | 2,5 → -0,5 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0107 → 0,0155 |
| Alta | URLLC | 13 → 13 | 130 → 130 | -11,9 → -5,3 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0028 → 0,0063 |
| Alta | eMBB | 12 → 12 | 100 → 100 | -6,5 → -4,2 | 0,0 → 0,0 | 27,5 → 32,5 | 0,0266 → 0,1474 |
| Alta | mMTC | 6 → 6 | 59 → 59 | 0,0 → -1,0 | 0,0 → 0,0 | 1,7 → 1,7 | 0,0110 → 0,0155 |

## Alternativas admitidas

Cada linha agrega 99 pedidos de criação, resultantes de três tipos de serviço, onze zonas e três inventários. Os números são do código com o ponto 8 completo (`7198fed`): A2 só quando a área do pedido interseta a cobertura do anfitrião, e alternativas com o mesmo estado físico fundidas. Os denominadores são, por isso, menores do que na versão anterior deste relatório (790, 770 e 761 alternativas), que incluía A2 em anfitriões de zonas disjuntas e alternativas com o mesmo estado físico. A coluna nominal coloca **todos** os serviços, incluindo os inquilinos, em perfil 1 e mantém o fundo do instante. O Δ de `qos_fit` é o valor pela convolução menos o valor aditivo com o perfil do instante, aplicando o mesmo piso de −1.

| Carga | Alternativas viáveis | Acima do SLA em nominal | Acima do SLA no instante | Δ mínimo | Δ mediano | Δ máximo |
|---|---:|---:|---:|---:|---:|---:|
| Baixa | 173 | 0 (0,0 %) | 0 (0,0 %) | 0,00000 | 0,00050 | 0,01850 |
| Média | 169 | 0 (0,0 %) | 2 (1,2 %) | 0,00000 | 0,01467 | 0,08344 |
| Alta | 166 | 0 (0,0 %) | 22 (13,3 %) | 0,00000 | 0,00973 | 0,08841 |

Na carga alta, 22 das 166 alternativas viáveis excederam o SLA previsto com o perfil do instante. O filtro de admissão testa cada célula em nominal. Avaliar o SLA no instante responde a uma pergunta diferente sobre o serviço admitido.

A reprodução usa `python scripts/review_scenarios.py atual low 1 saida.json`, repetindo para os três níveis e seeds. Para obter a referência histórica, usar o modo `etapa3` com `PYTHONPATH` apontado para o diretório `src` extraído da tag e `SLICESEL_DATA_DIR` apontado para os mesmos dados. Executar com o Python do projeto. Os resultados descrevem os cenários simulados. A comparação de políticas por ranking pertence à etapa 5.
