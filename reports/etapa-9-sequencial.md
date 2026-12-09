# Etapa 9 · Decisões sequenciais de seleção de slices

O MAVT e a política por regras aceitaram 28 dos 36 pedidos, criaram nove instâncias e registaram 19 violações em 398 observações de serviço. Escolheram ações diferentes num pedido. Nesta experiência, as métricas acumuladas não distinguem as duas políticas. Sonnet 5.5 aceitou 28 pedidos e criou dez instâncias.

**Revisão de 9 dez 2026.** Os parâmetros escondidos do estado verdadeiro passaram a usar uma sequência aleatória própria, independente da do inventário com a mesma seed (ver o relatório da etapa 8). As 360 escolhas, as opções viáveis e os critérios não mudaram, porque só usam o preditor. Mudaram as violações observadas: cada política perdeu uma ou duas, a ordem entre políticas manteve-se, e o ensaio de atraso fixo eMBB alargado passou de 85 para 102 violações no MAVT.

## Comparação principal

| Política | Aceites / oferecidos | Slices criados | Reconfigurações | Violações / observações | Taxa observada |
|---|---:|---:|---:|---:|---:|
| MAVT | 28 / 36 | 9 | 11 | 19 / 398 | 4,77% |
| Criar sempre | 22 / 36 | 22 | 5 | 19 / 398 | 4,77% |
| Reutilizar sempre | 10 / 36 | 0 | 2 | 17 / 365 | 4,66% |
| Regras | 28 / 36 | 9 | 11 | 19 / 398 | 4,77% |
| Sonnet 5.5 pela API | 28 / 36 | 10 | 12 | 19 / 398 | 4,77% |

Foram oferecidos os mesmos 24 pedidos novos e 12 modificações em três inventários (seeds 14–16). Cada política começa com o mesmo estado por seed. A ação aceite instala ou modifica o serviço e condiciona as escolhas seguintes. As janelas são fechadas à esquerda e abertas à direita. Uma modificação de um serviço ausente conta como rejeição. A1 reutiliza, A2 ajusta e A3 cria. As regras escolhem a primeira classe viável na ordem A1, A2, A3. «Criar sempre» e «reutilizar sempre» rejeitam quando a classe exigida está indisponível. Instanciar um novo slice e reconfigurar um serviço são contagens distintas.

Na repetição após a revisão, as 36 chegadas coincidiram com as originais. A política «criar sempre» passou de 17 para 22 aceitações porque cinco recriações, antes fundidas com o ajuste mais rápido, cabiam no prazo. O MAVT continua a fundir estados físicos equivalentes. As políticas que distinguem ações recebem cada operação com o respetivo tempo de implantação.

A avaliação abrange sexta-feira a domingo da mesma semana de Milão. Os perfis usam a calibração de segunda-feira e dez minutos de atraso na decisão. As chegadas estão separadas por seis horas. Duas horas após cada chegada mede-se o SLA de todos os serviços ativos, incluindo os iniciais. Todas as implantações simuladas terminam antes dessa medição. O denominador depende dos serviços que a política manteve ativos. Aceitar menos tráfego pode baixar o número de violações. Os sorteios de atividade e transporte são emparelhados por inventário, passo, serviço estável e, para o transporte, célula. Estes resultados descrevem três trajetórias por política e uma medição discreta por chegada. A comparação exige considerar simultaneamente a aceitação e as violações.

O MAVT aceitou 17/24 criações de serviço e 11/12 modificações. Nas seeds 14, 15 e 16, aceitou respetivamente 9, 11 e 8 pedidos, com 6/105, 11/168 e 2/125 violações. Em oito pedidos a trajetória MAVT teve zero opções viáveis, incluindo um alvo ausente. Em dezasseis houve uma só opção e em doze houve escolha entre alternativas.

O Sonnet recebeu o pedido, prioridades, descrições de anfitriões, capacidade livre DL/UL e opções geradas. A admissão foi verificada após a escolha. Das 35 decisões da API com esforço médio, 20 exigiram nova chamada e 15 reproduziram uma resposta arquivada para o mesmo conteúdo. Em cinco pedidos, o Sonnet escolheu uma ação inviável. Nos restantes dois devolveu uma recusa. Nenhum destes sete pedidos tinha uma ação viável. Um pedido adicional tinha o alvo ausente e dispensou a chamada. A API devolveu apenas o identificador da decisão. Um motivo de rejeição apresentado no monitor provém das verificações do simulador. A experiência usa pedidos estruturados para isolar a escolha da política. [Pedidos e respostas da API](etapa9-sonnet.json)

## Sensibilidades

| Política | Referência | Falha 10% | Falha 15% | Overhead 10% | Overhead 20% | Atraso fixo eMBB alargado | Base da fila com viés |
|---|---:|---:|---:|---:|---:|---:|---:|
| MAVT | 19 | 275 | 327 | 18 | 20 | 102 | 20 |
| Criar sempre | 19 | 275 | 327 | 18 | 19 | 102 | 19 |
| Reutilizar sempre | 17 | 252 | 300 | 17 | 18 | 90 | 18 |
| Regras | 19 | 275 | 327 | 18 | 20 | 102 | 20 |
| Sonnet | 19 | 275 | 327 | 18 | 20 | 102 | 20 |

A tabela conta violações nos mesmos estados instalados e com os denominadores da comparação principal. O choque de transporte é sorteado por célula e instante, partilhado pelos serviços dessa célula. Uma falha em qualquer célula viola o SLA do serviço. Esta regra explica o aumento acentuado em serviços multicélula. Os 10–15% são um pressuposto de stress que aplica à célula a proporção de colapso observada nos fluxos UdG. O overhead real varia em torno dos 14% nominais. No ensaio de atraso fixo, a componente real do eMBB varia entre 5–10 ms em DL e 8–20 ms em UL. O stress da fila usa o multiplicador de base entre 1,1 e 1,5. O preditor operacional mantém a calibração nominal nestes ensaios.

Com a mistura 50/50 dos pesos do intent e da entropia, o MAVT mudou três escolhas e criou doze instâncias, mantendo 28 aceitações e 19 violações. O Spearman entre TOPSIS e o negativo de Q do VIKOR foi definido em dez dos doze pedidos com escolha, com média de 0,99 e mínimo de 0,90. Em dois pedidos havia uma ordenação constante. Os dados por pedido estão no arquivo de trajetórias.

Cada alteração de tempo A3 repetiu a trajetória MAVT completa. Com 4,4 / 9 / 10 / 15 / 90 minutos criaram-se 12 / 10 / 10 / 9 / 9 instâncias. Em todos os casos houve 28 aceitações. Uma recriação com prazo de dez minutos inclui um minuto de reassociação e pode caber se A3 demorar até nove minutos. Nesse subconjunto da amostra não houve recriação viável, mesmo com 4,4 minutos. O limiar vem da regra de admissão; o seu efeito isolado não foi observado nesses pedidos.

## Revisão técnica dos casos reservados

Em 24 casos dos inventários 17–19, o revisor de IA registou a decisão e a justificação antes de consultar as escolhas MAVT. O boletim original obteve **22/24**. Na revisão, 18 casos permaneceram idênticos e tiveram **17/18** de concordância. Nos seis pedidos de modificação mudou apenas o início da janela apresentada. As opções, os valores dos critérios e os prazos coincidiram. A aplicação dos votos originais a esses seis casos deu **5/6**, mantendo o total de **22/24**. Estes seis votos foram recolhidos sobre a versão anterior do pedido. Entre os 14 casos com duas ou mais opções, foi **12/14**. Em seis casos não havia alternativa viável e em quatro havia uma única opção. Esses dez casos dão concordância quase garantida: nos seis só havia a rejeição. Para descontar o acaso, cada caso oferece as opções viáveis mais a rejeição, e uma escolha uniforme ao acaso concorda com probabilidade 1/(opções + 1). A concordância esperada por acaso é 0,47 nos 24 casos e 0,23 nos 14 com várias opções. O kappa correspondente, (observada − acaso)/(1 − acaso), é **0,84** e **0,81**. O acaso de referência é uniforme, não o perfil de escolhas de um revisor. A inclusão no conjunto dos primeiros do MAVT deu a mesma contagem da concordância exata. O revisor participou no desenho da experiência. Uma avaliação humana independente continua por realizar.

- **E17-3.** A IA manteve o URLLC no slice lógico próprio, dando prioridade ao isolamento e à margem de atraso. O MAVT escolheu migrar para s04, libertando cerca de 435 PRB.
- **E17-8.** A IA preferiu o isolamento adicional de um slice próprio. O MAVT preferiu reutilizar s11, com implementação imediata. As duas opções tinham o mesmo custo incremental e o mesmo risco previsto na precisão apresentada.

[Casos sem recomendações](etapa9-experts/cases.json) · [Boletim em branco](etapa9-experts/blank.csv) · [Escolhas e justificações da IA](etapa9-experts/ai-ballot.csv) · [Concordância por caso](etapa9-experts/agreement.json) · [Resumo com kappa](etapa9-experts/agreement-summary.json)

## Monitor do operador

A vista **Ao vivo** acompanha eventos emitidos durante uma execução do simulador. Mostra o pedido, as alternativas viáveis, os motivos de exclusão, a escolha e a medição posterior do SLA. Para o MAVT, o detalhe permite confrontar os critérios brutos, pesos e contribuições do vencedor e da segunda opção. Para decisões aceites, o monitor inclui o rascunho de atuação TMF921/CAMARA e os avisos de representação. O contorno CAMARA segue a fronteira das células pedidas. Uma cobertura descontínua, um anel interior ou um contorno acima de 15 vértices exige adaptação. A interface distingue a admissão do serviço da representabilidade dos campos da reserva. Nos 28 pedidos aceites pelo MAVT, o número de dispositivos excede 20 em todos e o débito DL excede as representações exatas disponíveis em cinco. A confirmação de execução vem do simulador. [Definição CAMARA da reserva](https://github.com/camaraproject/NetworkSliceBooking/blob/main/code/API_definitions/network-slice-booking.yaml) · [Esquema de área](https://github.com/camaraproject/NetworkSliceBooking/blob/main/code/common/CAMARA_common.yaml) Uma integração futura terá de obter confirmação e telemetria do controlador de rede.

Em **Histórico** podem consultar-se as trajetórias publicadas e os eventos das execuções locais. Os casos semelhantes são observações descritivas de outros inventários com a mesma política, classe e tipo de pedido. A consulta exige a mesma classe, tipo de pedido, política, isolamento e tipos de ação viáveis. Só entram casos de outro inventário cuja medição de duas horas já estava disponível. A ordenação considera também a melhor folga QoS normalizada das opções viáveis, o prazo, a carga e a dimensão do pedido. A interface mostra o número de casos e até três exemplos. A seleção dos casos não altera a ação escolhida.

### Reservas concorrentes e telemetria

No seletor de cenário, **Reservas concorrentes · uma célula** usa MAVT, uma célula com 496,392 Mbps DL e 2% de ocupação de fundo. Às 00h00 é aceite uma reserva dedicada de 300 Mbps para 00h30–01h30. Às 00h10 chega um segundo pedido para 00h10–01h00. A partir das 00h30 as reservas somariam 600 Mbps e a admissão identifica a hora e a célula do conflito. Um terceiro pedido pode começar às 01h30, quando a primeira reserva expira. O monitor apresenta os estados agendado, ativo e expirado a dez minutos simulados por segundo. O cálculo da admissão mantém a estimativa de fundo conhecida na decisão em cada intervalo. Uma alteração futura dessa carga pode alterar o SLA observado.

As trajetórias da comparação preservam a medição de referência a duas horas. Como complemento, há amostras horárias até à chegada seguinte, excluindo o instante dessa chegada, e até ao fim dos dados do ensaio. Um serviço ativo continua a aparecer nas amostras das decisões seguintes. No detalhe do pedido, o p90 previsto na decisão é confrontado com o p90 observado no simulador. Para os serviços das células afetadas, o cenário sem a ação usa o mesmo estado inicial, tráfego e sorteios. Essa comparação termina antes de outra intervenção. Um serviço novo tem a coluna sem ação vazia. As amostras horárias estão no campo `telemetry` das trajetórias e têm o seu próprio denominador.

Nas três trajetórias MAVT com A3 a 15 minutos, o monitor conta 104 violações em 1 990 observações horárias de serviço. A medição de referência às +2 h tem 19 em 398. Cada serviço contribui uma vez por instante em que foi observado. No inventário 15 são, respetivamente, 70/840 e 11/168. Uma violação que persiste em duas horas consecutivas conta nas duas observações.

A pré-visualização CAMARA propõe a mais tardia entre a hora pedida e a conclusão prevista da implementação. O fim contratual mantém-se. O detalhe mostra também o início original e a confirmação do controlador, que nesta simulação fica em aberto. Nas 30 trajetórias repetidas, as 360 escolhas e as medições de SLA coincidiram com a execução anterior. A reprodução dos 24 casos da revisão por IA e dos 19 casos para revisão humana produziu os mesmos pacotes.

### Casos para revisão humana

Nos inventários reservados 20–22, foram selecionados 19 pedidos em que uma opção melhora a folga de latência à custa de recursos, ou melhora o isolamento à custa de tempo. O critério de inclusão usa os critérios brutos antes de calcular o ranking. O operador recebe o pedido, as opções e um boletim para registar a escolha e o motivo. O ficheiro de resultados, separado do pacote cego, contém o MAVT e a simulação de todas as alternativas viáveis e da recusa a partir do mesmo estado, com medição emparelhada a duas horas. A avaliação é descritiva e o boletim humano está por preencher. [Casos](etapa9-tradeoffs/cases.json) · [Boletim](etapa9-tradeoffs/blank.csv)

Para recriar os casos, executar `uv run python scripts/stage9_tradeoffs.py`. Após preencher o boletim, executar `uv run python scripts/stage9_tradeoffs.py --score caminho/boletim.csv` para ver a concordância e os resultados das alternativas.

## Reprodução

Na raiz do projeto, com os dados processados de Milão e UdG, executar:

```bash
uv run python scripts/stage9_sequence.py
uv run python scripts/stage9_experts.py
uv run python scripts/stage9_experts.py --score reports/etapa9-experts/ai-ballot.csv
uv run python scripts/stage9_publish.py
uv run python scripts/stage9_monitor.py
```

O monitor abre em [127.0.0.1:8790](http://127.0.0.1:8790). A execução em lote reproduz as decisões Sonnet a partir do arquivo por hash do pedido. No monitor, a opção de nova chamada usa a API Sonnet do projeto e guarda as novas respostas com a execução. O modo de respostas guardadas permite a reprodução sem chamadas. As execuções iniciadas no monitor preservam os resultados publicados. A pré-visualização geográfica usa o ficheiro local da grelha de Milão quando disponível. As fronteiras derivam da grelha do Telecom Italia Big Data Challenge (ODbL). [Proveniência dos dados](../data/MANIFEST.csv) · [Protocolo](../scripts/evaluation/stage9-protocol.md) · [Trajetórias](etapa9-sequence.json)
