# Etapa 9 · Decisões sequenciais de seleção de slices

O MAVT e a política por regras aceitaram 29 dos 36 pedidos e registaram 21 violações em 402 observações de serviço. O MAVT criou 11 instâncias e as regras 10. As duas políticas escolheram ações diferentes em dois pedidos. Nesta experiência, as métricas acumuladas não distinguem as duas políticas. O Sonnet 5.5 aceitou 29 pedidos e criou 11 instâncias.

**Revisão de 9 dez 2026 (mês de dados).** A etapa 8 passou à divisão mensal (`twin/periods.py`), e esta experiência acompanhou-a. Os perfis e o fundo calibram-se agora em 4–24 nov, em vez de só na segunda-feira 4 nov. As chegadas passaram de sexta a domingo 8–10 nov para sexta a domingo 6–8 dez, dentro do período de teste da etapa 8. Mantêm-se as seeds, os pedidos, as horas do dia e as restantes regras. A versão anterior está em `9f15514`.

**O que mudou em relação à versão anterior.** As 36 chegadas pedem o mesmo serviço; só mudam as datas da janela. O MAVT mudou duas decisões:
- **Seed 16, passo 4 (URLLC novo):** antes não havia ação viável, porque a célula 5159 ficava acima da capacidade DL. Com o fundo de sexta 6 dez às 18h, mais baixo, o A3 passa a caber e o MAVT aceita-o. A mesma mudança aparece em todas as políticas que aceitam A3.
- **Seed 14, passo 12 (modificação eMBB):** as duas opções viáveis são as mesmas, mas criar passa a custar 182 PRB em vez de 276, porque o fundo é mais baixo. O MAVT troca `ajustar:n10` por `criar` (pontuações 0,540 contra 0,526). A decisão estava perto do empate nas duas versões.

As restantes 34 decisões do MAVT coincidem. O MAVT ganhou uma aceitação e duas instâncias criadas. As violações passaram de 19 para 21, com a seed 15 a subir de 11 para 16 com as mesmas decisões. A diferença vem sobretudo do tráfego dos dias de dezembro, não das escolhas.

## Comparação principal

| Política | Aceites / oferecidos | Slices criados | Reconfigurações | Violações / observações | Taxa observada |
|---|---:|---:|---:|---:|---:|
| MAVT | 29 / 36 | 11 | 11 | 21 / 402 | 5,22% |
| Criar sempre | 23 / 36 | 23 | 5 | 21 / 402 | 5,22% |
| Reutilizar sempre | 10 / 36 | 0 | 2 | 18 / 365 | 4,93% |
| Regras | 29 / 36 | 10 | 11 | 21 / 402 | 5,22% |
| Sonnet 5.5 pela API | 29 / 36 | 11 | 12 | 21 / 402 | 5,22% |

Foram oferecidos os mesmos 24 pedidos novos e 12 modificações em três inventários (seeds 14–16). Cada política começa com o mesmo estado por seed. A ação aceite instala ou modifica o serviço e condiciona as escolhas seguintes. As janelas são fechadas à esquerda e abertas à direita. Uma modificação de um serviço ausente conta como rejeição. A1 reutiliza, A2 ajusta e A3 cria. As regras escolhem a primeira classe viável na ordem A1, A2, A3. «Criar sempre» e «reutilizar sempre» rejeitam quando a classe exigida está indisponível. Instanciar um novo slice e reconfigurar um serviço são contagens distintas. O MAVT funde estados físicos equivalentes e fica com a operação mais rápida. As políticas que distinguem ações recebem cada operação com o respetivo tempo de implantação.

O MAVT e as regras divergiram em dois pedidos. No passo 12 da seed 14, o MAVT escolheu `criar` e as regras `ajustar:n10`. No passo 9 da seed 16, o MAVT escolheu `ajustar:s06` e as regras `migrar-A1:s09`.

A avaliação abrange sexta a domingo, 6–8 dez de 2013, hora de Milão. Os perfis usam a calibração de 4–24 nov e dez minutos de atraso na decisão. As chegadas estão separadas por seis horas. Duas horas após cada chegada mede-se o SLA de todos os serviços ativos, incluindo os iniciais. Todas as implantações simuladas terminam antes dessa medição. O denominador depende dos serviços que a política manteve ativos. Aceitar menos tráfego pode baixar o número de violações. Os sorteios de atividade e transporte são emparelhados por inventário, passo, serviço estável e, para o transporte, célula. Estes resultados descrevem três trajetórias por política e uma medição discreta por chegada. A comparação exige considerar simultaneamente a aceitação e as violações.

O MAVT aceitou 18/24 criações de serviço e 11/12 modificações. Nas seeds 14, 15 e 16, aceitou respetivamente 9, 11 e 9 pedidos, com 3/105, 16/168 e 2/129 violações. Em sete pedidos a trajetória MAVT teve zero opções viáveis, incluindo um alvo ausente. Em dezassete houve uma só opção e em doze houve escolha entre alternativas.

O Sonnet recebeu o pedido, prioridades, descrições de anfitriões, capacidade livre DL/UL e opções geradas. A admissão foi verificada após a escolha. As 35 decisões foram pedidas de novo à API com esforço médio, porque os pedidos de dezembro diferem dos arquivados. O arquivo guarda as decisões das duas versões. Em cinco pedidos, o Sonnet escolheu uma ação inviável. Noutro devolveu uma recusa. Nenhum destes seis pedidos tinha uma ação viável. Um pedido adicional tinha o alvo ausente e dispensou a chamada. O Sonnet e o MAVT escolheram ações diferentes em nove pedidos, contra sete na versão anterior. A API devolveu apenas o identificador da decisão. Um motivo de rejeição apresentado no monitor provém das verificações do simulador. A experiência usa pedidos estruturados para isolar a escolha da política. [Pedidos e respostas da API](etapa9-sonnet.json)

## Sensibilidades

| Política | Referência | Falha 10% | Falha 15% | Overhead 10% | Overhead 20% | Atraso fixo eMBB alargado | Base da fila com viés |
|---|---:|---:|---:|---:|---:|---:|---:|
| MAVT | 21 | 281 | 333 | 21 | 21 | 104 | 21 |
| Criar sempre | 21 | 281 | 333 | 21 | 21 | 104 | 21 |
| Reutilizar sempre | 18 | 254 | 302 | 18 | 18 | 91 | 18 |
| Regras | 21 | 281 | 333 | 21 | 21 | 104 | 21 |
| Sonnet | 21 | 281 | 333 | 21 | 21 | 104 | 21 |

A tabela conta violações nos mesmos estados instalados e com os denominadores da comparação principal. O choque de transporte é sorteado por célula e instante, partilhado pelos serviços dessa célula. Uma falha em qualquer célula viola o SLA do serviço. Esta regra explica o aumento acentuado em serviços multicélula. Os 10–15% são um pressuposto de stress que aplica à célula a proporção de colapso observada nos fluxos UdG. O overhead real varia em torno dos 14% nominais. No ensaio de atraso fixo, a componente real do eMBB varia entre 5–10 ms em DL e 8–20 ms em UL. O stress da fila usa o multiplicador de base entre 1,1 e 1,5. O preditor operacional mantém a calibração nominal nestes ensaios. Na versão anterior, o overhead de 10% e de 20% e a base com viés mudavam uma violação cada; agora não mudam nenhuma.

Com a mistura 50/50 dos pesos do intent e da entropia, o MAVT mudou três escolhas (as mesmas três da versão anterior) e criou 14 instâncias, mantendo 29 aceitações e 21 violações. O Spearman entre TOPSIS e o negativo de Q do VIKOR foi definido em dez dos doze pedidos com escolha, com média de 0,99 e mínimo de 0,90. Em dois pedidos havia uma ordenação constante. Os dados por pedido estão no arquivo de trajetórias.

Cada alteração de tempo A3 repetiu a trajetória MAVT completa. Com 4,4 / 9 / 10 / 15 / 90 minutos criaram-se 13 / 12 / 12 / 11 / 10 instâncias. Em todos os casos houve 29 aceitações. Uma recriação com prazo de dez minutos inclui um minuto de reassociação e pode caber se A3 demorar até nove minutos. Nesse subconjunto da amostra não houve recriação viável, mesmo com 4,4 minutos. O limiar vem da regra de admissão; o seu efeito isolado não foi observado nesses pedidos.

## Revisão técnica dos casos reservados

**Versões dos pacotes.** Cada boletim fica associado à versão exata dos casos que o revisor recebeu. O pacote de novembro e o boletim da IA ficam em [etapa9-experts](etapa9-experts/) como registo da avaliação anterior: 22/24 de concordância, 12/14 nos casos com várias opções. O pacote de dezembro está em [etapa9-experts-dez](etapa9-experts-dez/). A comparação caso a caso olhou para o pedido, as alternativas e os valores dos critérios, e não só para o identificador. Nenhum dos 24 casos ficou idêntico, porque a janela pedida passou de novembro para dezembro em todos. Em 5 casos só a data mudou. Em 18 mudaram também os valores dos critérios e em 1 o conjunto de alternativas. Por isso **nenhum voto foi reutilizado e os 24 foram recolhidos de novo**. A recolha foi feita numa sessão limpa de Claude, que viu apenas os casos cegos e o boletim. Não viu o voto anterior, as escolhas do sistema nem os resultados simulados.

Em 24 casos dos inventários 17–19, o boletim de dezembro concordou com o MAVT em **21/24**. Nos 14 casos com duas ou mais opções, concordou em **11/14**. Em seis casos não havia alternativa viável e em quatro havia uma única opção. Esses dez casos dão concordância quase garantida: nos seis só havia a rejeição. Para descontar o acaso, cada caso oferece as opções viáveis mais a rejeição, e uma escolha uniforme ao acaso concorda com probabilidade 1/(opções + 1). A concordância esperada por acaso é 0,45 nos 24 casos e 0,23 nos 14 com várias opções. O kappa correspondente, (observada − acaso)/(1 − acaso), é **0,77** e **0,72**. O acaso de referência é uniforme, não o perfil de escolhas de um revisor. A inclusão no conjunto dos primeiros do MAVT deu a mesma contagem da concordância exata. O revisor pertence à mesma família de modelos usada no estudo. Uma avaliação humana independente continua por realizar.

- **E17-3.** A IA manteve o URLLC no slice lógico próprio, dando prioridade ao isolamento. O MAVT escolheu migrar para s04, libertando PRB.
- **E17-8.** A IA preferiu o isolamento adicional de um slice próprio. O MAVT preferiu reutilizar s11, com implementação imediata. As duas opções tinham custo incremental e risco previsto iguais na precisão apresentada.
- **E19-6.** A IA preferiu ajustar s07, que tem o melhor QoS e mantém o slice lógico próprio. O MAVT escolheu migrar para s01, libertando PRB. Na versão de novembro, este caso tinha tido concordância.

[Casos sem recomendações](etapa9-experts-dez/cases.json) · [Boletim em branco](etapa9-experts-dez/blank.csv) · [Escolhas e justificações da IA](etapa9-experts-dez/ai-ballot.csv) · [Concordância por caso](etapa9-experts-dez/agreement.json) · [Resumo com kappa](etapa9-experts-dez/agreement-summary.json)

## Monitor do operador

A vista **Ao vivo** acompanha eventos emitidos durante uma execução do simulador. Mostra o pedido, as alternativas viáveis, os motivos de exclusão, a escolha e a medição posterior do SLA. Para o MAVT, o detalhe permite confrontar os critérios brutos, pesos e contribuições do vencedor e da segunda opção. Para decisões aceites, o monitor inclui o rascunho de atuação TMF921/CAMARA e os avisos de representação. O contorno CAMARA segue a fronteira das células pedidas. Uma cobertura descontínua, um anel interior ou um contorno acima de 15 vértices exige adaptação. A interface distingue a admissão do serviço da representabilidade dos campos da reserva. Nos 29 pedidos aceites pelo MAVT, o número de dispositivos excede 20 em todos, o débito DL excede as representações exatas disponíveis em cinco e um contorno tem 20 vértices. A confirmação de execução vem do simulador. [Definição CAMARA da reserva](https://github.com/camaraproject/NetworkSliceBooking/blob/main/code/API_definitions/network-slice-booking.yaml) · [Esquema de área](https://github.com/camaraproject/NetworkSliceBooking/blob/main/code/common/CAMARA_common.yaml) Uma integração futura terá de obter confirmação e telemetria do controlador de rede.

Em **Histórico** podem consultar-se as trajetórias publicadas e os eventos das execuções locais. Os casos semelhantes são observações descritivas de outros inventários com a mesma política, classe e tipo de pedido. A consulta exige a mesma classe, tipo de pedido, política, isolamento e tipos de ação viáveis. Só entram casos de outro inventário cuja medição de duas horas já estava disponível. A ordenação considera também a melhor folga QoS normalizada das opções viáveis, o prazo, a carga e a dimensão do pedido. A interface mostra o número de casos e até três exemplos. A seleção dos casos não altera a ação escolhida.

### Reservas concorrentes e telemetria

No seletor de cenário, **Reservas concorrentes · uma célula** usa MAVT, uma célula com 496,392 Mbps DL e 2% de ocupação de fundo. Às 00h00 é aceite uma reserva dedicada de 300 Mbps para 00h30–01h30. Às 00h10 chega um segundo pedido para 00h10–01h00. A partir das 00h30 as reservas somariam 600 Mbps e a admissão identifica a hora e a célula do conflito. Um terceiro pedido pode começar às 01h30, quando a primeira reserva expira. O monitor apresenta os estados agendado, ativo e expirado a dez minutos simulados por segundo. O cálculo da admissão mantém a estimativa de fundo conhecida na decisão em cada intervalo. Uma alteração futura dessa carga pode alterar o SLA observado.

As trajetórias da comparação preservam a medição de referência a duas horas. Como complemento, há amostras horárias até à chegada seguinte, excluindo o instante dessa chegada, e até ao fim dos dados do ensaio. Um serviço ativo continua a aparecer nas amostras das decisões seguintes. No detalhe do pedido, o p90 previsto na decisão é confrontado com o p90 observado no simulador. Para os serviços das células afetadas, o cenário sem a ação usa o mesmo estado inicial, tráfego e sorteios. Essa comparação termina antes de outra intervenção. Um serviço novo tem a coluna sem ação vazia. As amostras horárias estão no campo `telemetry` das trajetórias e têm o seu próprio denominador.

Nas três trajetórias MAVT com A3 a 15 minutos, o monitor conta 96 violações em 2 010 observações horárias de serviço. A medição de referência às +2 h tem 21 em 402. Cada serviço contribui uma vez por instante em que foi observado. No inventário 15 são, respetivamente, 68/840 e 16/168. Uma violação que persiste em duas horas consecutivas conta nas duas observações.

A pré-visualização CAMARA propõe a mais tardia entre a hora pedida e a conclusão prevista da implementação. O fim contratual mantém-se. O detalhe mostra também o início original e a confirmação do controlador, que nesta simulação fica em aberto.

### Casos de compromisso (revisão por IA)

Nos inventários reservados 20–22, a seleção de dezembro deu 20 pedidos em que uma opção melhora a folga de latência à custa de recursos, ou melhora o isolamento à custa de tempo. São os 19 casos de novembro, todos com janela e critérios alterados, mais um caso novo (T22-4). O critério de inclusão usa os critérios brutos antes de calcular o ranking. O ficheiro de resultados, separado do pacote cego, contém o MAVT e a simulação de todas as alternativas viáveis e da recusa a partir do mesmo estado, com medição emparelhada a duas horas. O pacote de novembro (19 casos, [etapa9-tradeoffs](etapa9-tradeoffs/)) fica no histórico.

O pacote de dezembro foi revisto por **Claude Opus 5.5 pela API** (`claude-opus-5-5`, esforço alto), como revisor técnico de redes, numa chamada sem histórico por caso. O revisor recebeu só o caso do boletim do operador: o pedido, as prioridades e as opções viáveis com os critérios brutos. Não recebeu a escolha do sistema, os votos anteriores nem os resultados simulados. Em cada caso indicou a alternativa que recomendaria, o compromisso que mais pesou e a preferência do operador que faltava para desempatar, se faltasse alguma. Esta revisão é separada da avaliação por IA dos 24 casos acima. Tem boletim próprio e não substitui a revisão humana, que continua por fazer.

A escolha do Opus pertenceu ao conjunto dos primeiros do MAVT em **18 dos 20 casos**. Em nove casos, o revisor indicou uma preferência do operador em falta. As duas divergências:
- **T21-8 (eMBB, isolamento crítico).** O Opus escolheu A3, um slice lógico próprio (isolamento 5 contra 4), com mais folga e menos risco para os outros, por cerca de 390 PRB e 15 minutos a mais. O MAVT escolheu A1:s02. Na medição emparelhada, nenhuma das duas opções violou o SLA do serviço.
- **T22-4 (URLLC, risco de SLA crítico).** A2:s06 e A3 empatavam em QoS, custo e risco. O Opus preferiu o isolamento próprio do A3 aos 10 minutos a mais e indicou como preferência em falta quanto vale um nível de isolamento face a esse tempo. O MAVT escolheu A2:s06. Na medição emparelhada, o serviço violou o SLA nas duas opções, com o mesmo p90.

[Casos](etapa9-tradeoffs-dez/cases.json) · [Boletim em branco](etapa9-tradeoffs-dez/blank.csv) · [Boletim do Opus](etapa9-tradeoffs-dez/ai-review/ai-ballot.csv) · [Pedidos e respostas da API](etapa9-tradeoffs-dez/ai-review/responses.json) · [Concordância e resultados emparelhados](etapa9-tradeoffs-dez/ai-review/agreement.json)

### Sessão do operador

O separador **Sessão do operador** do monitor serve para testar a decisão com quem gere a rede. Apresenta, um de cada vez, cinco casos do pacote de dezembro: T21-8 e T22-4, onde o MAVT e o Opus divergiram, e T20-11, T21-7 e T22-7, onde concordaram e um critério crítico decide de forma clara. Para cada caso, o operador vê o pedido, as prioridades do cliente e as opções viáveis. Regista a escolha, a restrição decisiva, o compromisso que pesou mais e a informação que lhe faltou. Gravada a resposta, passa ao caso seguinte sem ver nada. A recomendação do MAVT, o voto e a justificação do Opus e a medição simulada às +2 h de todas as opções só aparecem depois da quinta resposta, para os cinco casos de uma vez; a API também não as devolve antes, nem na submissão nem na retoma da sessão. Uma revelação a meio podia influenciar os casos seguintes. Uma resposta gravada não se altera, e as respostas seguem a ordem fixa dos casos. Cada sessão fica em `data/processed/stage9-sequence/operator/<id>.jsonl`, fora do Git, com o SHA-256 da versão dos casos e o instante em que cada caso foi mostrado e respondido. O boletim da sessão descarrega-se em CSV. O identificador da sessão é opcional e não deve ser o nome real. Ainda não houve nenhuma sessão com um operador.

### Registo de operação

O separador **Ao vivo** tem um registo de operação só de leitura. Para cada pedido, regista em separado:

- a recomendação e quem a fez;
- a ação efetivamente tomada e quem a escolheu;
- cada medição de SLA do serviço, com a fonte e três instantes:
  - **medida**: quando o simulador mediu o SLA (tempo simulado);
  - **disponível**: quando a medição ficou disponível na fonte. No adaptador do simulador, é a hora de gravação do evento mais o atraso configurado;
  - **registada**: quando o monitor a consultou e registou.

  A disponibilidade e o registo usam o mesmo relógio, o do monitor. A diferença entre os dois mostra quanto tempo a medição esperou pela consulta. Com a página fechada, pode ser muito maior que o atraso da fonte. Os registos anteriores a esta distinção não têm a disponibilidade, que fica desconhecida.

Nesta PoC, quem escolhe é sempre a política automática, e uma escolha recusada pela admissão fica registada como recusa. A telemetria chega por um adaptador de leitura (`SimulatorTelemetry` em `scripts/operations_log.py`), que entrega as medições do simulador só `--telemetry-delay` segundos depois de gravadas (20 s por omissão). Durante o atraso, a linha mostra «A aguardar telemetria». Quando a medição chega, mostra o p90, o cumprimento do SLA e a fonte «Simulador». A vista bruta da execução também esconde as medições em trânsito. O registo fica em `data/processed/stage9-sequence/operations/<execução>.jsonl`, fora do Git, e nunca altera o ficheiro da execução. Uma fonte real pode substituir o adaptador, desde que entregue as medições da mesma forma. Nada aqui atua na rede.

## Reprodução

Na raiz do projeto, com os dados processados de Milão e UdG, executar:

```bash
uv run python scripts/stage9_sequence.py
uv run python scripts/stage9_experts.py
uv run python scripts/stage9_experts.py --score data/processed/stage9-sequence/experts/ai-ballot.csv
uv run python scripts/stage9_publish.py
uv run python scripts/stage9_tradeoffs.py
uv run python scripts/stage9_tradeoff_review.py reports/etapa9-tradeoffs-dez/cases.json SAIDA/
uv run python scripts/stage9_tradeoffs.py --score SAIDA/ai-ballot.csv
uv run python scripts/stage9_monitor.py
```

A execução em lote reproduz as decisões Sonnet a partir do arquivo, pelo hash do pedido. Com `--live`, pede à API as decisões que não estão na cache da execução. `stage9_tradeoff_review.py` chama a API do Opus, uma vez por caso; as respostas não são garantidamente idênticas entre execuções. O monitor abre em [127.0.0.1:8790](http://127.0.0.1:8790). No monitor, a opção de nova chamada usa a API Sonnet do projeto e guarda as novas respostas com a execução. O modo de respostas guardadas permite a reprodução sem chamadas. As execuções iniciadas no monitor preservam os resultados publicados. A pré-visualização geográfica usa o ficheiro local da grelha de Milão quando disponível. As fronteiras derivam da grelha do Telecom Italia Big Data Challenge (ODbL). [Proveniência dos dados](../data/MANIFEST.csv) · [Protocolo](../scripts/evaluation/stage9-protocol.md) · [Trajetórias](etapa9-sequence.json)
