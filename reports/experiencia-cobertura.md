# Etapa 4 · Experiência emparelhada de cobertura

Com carga média, alargar a cobertura dos anfitriões elevou de 43 para 58 os pedidos com pelo menos duas alternativas viáveis em 99 e a mediana passou de 1 para 2. O ganho concentrou-se em A2. Os pedidos com pelo menos um A1 viável passaram de 43 para 40 e os pedidos que precisaram de contraproposta aumentaram de 11 para 14.

**Revisão de 9 dez 2026 (calibração no mês).** A experiência foi repetida com a calibração das três semanas de 4–24 nov 2013 e os respetivos instantes de carga, sem outra alteração. A conclusão mantém-se: com carga média, a cobertura original fica na mediana de 1 e a alargada atinge 2, com 58 pedidos com pelo menos duas alternativas viáveis, como na versão de uma semana. Na cobertura original, os pedidos com pelo menos duas passaram de 42 para 43 e os sem viável de 12 para 11. O inventário alargado de carga alta, seed 3, continua inadmissível, agora só na célula 5259 (ocupação DL 0,9164).

## Protocolo

A regra foi fixada antes da execução. Cada anfitrião conserva a sua zona inteira e recebe três células da outra zona cujo centro está mais próximo do seu centro original. Dentro da zona de destino, escolhem-se as três células mais próximas do centro de origem. Ambas as distâncias usam linha e coluna na grelha Milan e distância euclidiana ao quadrado. Em empate, ganha o menor ID do centro ou da célula, respetivamente. A cobertura representa dois blocos servidos pelo mesmo anfitrião. As células intermédias continuam fora da extensão.

Partimos dos nove inventários da etapa 4, com as seeds 1–3 e os mesmos três instantes Milan. Em cada par preservámos o número e a identidade dos anfitriões, as propriedades dos serviços, o número total de dispositivos, o perfil temporal original e o fundo por célula. Cada variante recebeu os mesmos 33 pedidos por inventário, com o mesmo NEST e o mesmo perfil do pedido. A avaliação usa o matching, a fusão de alternativas, a admissão e a contraproposta da etapa 4.

A procura total por serviço foi verificada em DL e UL, em nominal e com o perfil do instante. Com a distribuição uniforme do modelo, passar de 9 para 12 células reduz a procura de cada serviço por célula em 25 %. Passar de 25 para 28 reduz-a em 10,7 %. Nas células de destino passa a haver mais serviços a disputar capacidade. O preditor recalcula o transporte para 12 ou 28 células, e o dimensionamento recalcula o limite nominal e a reserva por sentido. Por exemplo, no URLLC s01 de carga média, seed 1, o p90 previsto do transporte passou de 1,000 para 1,017 ms. O limite nominal DL passou de 0,72267 para 0,72210 e a reserva DL por célula de 11,07 para 8,31 Mbps. A experiência mede estes efeitos em conjunto.

**Admissão dos inventários.** Validámos o estado completo antes de apresentar o primeiro pedido. Os nove inventários originais e oito dos nove alargados passaram. Em carga alta, seed 3, quatro slices excederam o limite DL na célula 5259, com ocupação 0,9164 e limites entre 0,7920 e 0,7949. Na semana original excediam também na célula 5258. O inventário foi registado como inadmissível. A comparação principal de carga alta usa as seeds 1 e 2 nos dois braços. O CSV conserva também as linhas da seed 3, com os motivos da falha e os resultados dessa variante em branco.

## Distribuição de alternativas viáveis

Cada linha agrega pedidos nos pares admissíveis. Todos os pedidos sem alternativa viável obtiveram pelo menos uma relaxação viável.

| Carga | Cobertura | Pedidos | Alternativas viáveis | Mediana | Sem viável | Uma viável | Duas ou mais |
|---|---|---:|---:|---:|---:|---:|---:|
| Baixa | Original | 99 | 176 | 1 | 10 | 45 | 44 |
| Baixa | Alargada | 99 | 217 | 2 | 13 | 24 | 62 |
| Média | Original | 99 | 172 | 1 | 11 | 45 | 43 |
| Média | Alargada | 99 | 203 | 2 | 14 | 27 | 58 |
| Alta | Original | 66 | 109 | 1 | 8 | 31 | 27 |
| Alta | Alargada | 66 | 120 | 2 | 13 | 16 | 37 |

Em carga média, 19 pedidos passaram de zero ou uma alternativa para pelo menos duas e quatro fizeram o percurso inverso. A mediana de 2 fica exatamente no limiar do briefing. Na experiência alargada, a taxa de contraproposta foi de 14/99 em carga média e de 13/66 nos pares admissíveis de carga alta. O resultado de paragem do cenário original permanece registado no [relatório de referência](etapa-4.md).

## Funil por pedido

A tabela conta os pedidos que têm **pelo menos um anfitrião ou alternativa** em cada passo. A1 exige cobertura integral. A2 admite uma interseção parcial. As colunas de A2 distinguem a elegibilidade geográfica, a ação conservada depois de fundir estados físicos equivalentes e a ação que passa a admissão.

| Carga | Cobertura | Pedidos | Cumpre requisitos | Cobre toda a área | A1 viável | Interseta a área | A2 após fusão | A2 viável |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Baixa | Original | 99 | 99 | 54 | 44 | 54 | 36 | 32 |
| Baixa | Alargada | 99 | 99 | 54 | 43 | 75 | 69 | 56 |
| Média | Original | 99 | 99 | 54 | 43 | 54 | 36 | 31 |
| Média | Alargada | 99 | 99 | 54 | 40 | 75 | 69 | 55 |
| Alta | Original | 66 | 66 | 35 | 27 | 35 | 21 | 18 |
| Alta | Alargada | 66 | 66 | 35 | 24 | 51 | 45 | 32 |

Em carga média, 45 dos 99 pedidos ficaram sem anfitrião compatível que cobrisse toda a sua área em ambas as variantes. É uma consequência da regra geográfica: acrescentar três células não cobre uma segunda zona inteira, cujo tamanho mínimo é nove. Dos 54 pedidos com cobertura integral, 11 perderam todos os A1 na admissão original e 14 na alargada. Para A2, a extensão aumentou as interseções e os pedidos com A2 viável passaram de 31 para 55.

Contando alternativas individuais em carga média, os 759 pares pedido–anfitrião compatíveis deram 69 candidatos A1 com cobertura integral, com 50 A1 viáveis na cobertura original e 48 na alargada. Para A2, os pares com interseção passaram de 69 para 138, os A2 conservados após fusão de 39 para 108 e os A2 viáveis de 34 para 73. Os A3 viáveis passaram de 88 para 82. Estes números medem oportunidades de seleção no modelo, com três seeds e uma única regra geográfica. A etapa 5 e as variantes de catálogo ficam para decisão posterior.

## Reprodução

Na raiz do repositório, com os dados processados e o ambiente Python do projeto, executar `python scripts/coverage_experiment.py pedidos.csv`. O anexo tem uma linha por nível, seed, zona, tipo e variante. As colunas `compatible`, `cover` e `intersect` contam anfitriões. Para cada ação, `generated` conta alternativas retidas após fusão e `viable` conta as que passam as restrições. A coluna `relaxed` indica se foi encontrada uma contraproposta viável. [Funil completo em CSV](cobertura-pedidos.csv) · [Script da experiência](../scripts/coverage_experiment.py)
