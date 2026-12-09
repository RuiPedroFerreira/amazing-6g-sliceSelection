# Etapa 9 · Decisões sequenciais de seleção de slices

O MAVT e a política por regras aceitaram 28 dos 36 pedidos, criaram nove instâncias e registaram 21 violações em 398 observações de serviço. Escolheram ações diferentes num pedido. Nesta experiência, as métricas acumuladas não distinguem as duas políticas. Sonnet 5.5 aceitou 28 pedidos e criou dez instâncias.

## Comparação principal

| Política | Aceites / oferecidos | Slices criados | Reconfigurações | Violações / observações | Taxa observada |
|---|---:|---:|---:|---:|---:|
| MAVT | 28 / 36 | 9 | 11 | 21 / 398 | 5,28% |
| Criar sempre | 22 / 36 | 22 | 5 | 20 / 398 | 5,03% |
| Reutilizar sempre | 10 / 36 | 0 | 2 | 18 / 365 | 4,93% |
| Regras | 28 / 36 | 9 | 11 | 21 / 398 | 5,28% |
| Sonnet 5.5 pela API | 28 / 36 | 10 | 12 | 21 / 398 | 5,28% |

Foram oferecidos os mesmos 24 pedidos novos e 12 modificações em três inventários (seeds 14–16). Cada política começa com o mesmo estado por seed. A ação aceite instala ou modifica o serviço e condiciona as escolhas seguintes. As janelas são fechadas à esquerda e abertas à direita. Uma modificação de um serviço ausente conta como rejeição. A1 reutiliza, A2 ajusta e A3 cria. As regras escolhem a primeira classe viável na ordem A1, A2, A3. «Criar sempre» e «reutilizar sempre» rejeitam quando a classe exigida está indisponível. Instanciar um novo slice e reconfigurar um serviço são contagens distintas.

Na repetição após a revisão, as 36 chegadas coincidiram com as originais. A política «criar sempre» passou de 17 para 22 aceitações porque cinco recriações, antes fundidas com o ajuste mais rápido, cabiam no prazo. O MAVT continua a fundir estados físicos equivalentes. As políticas que distinguem ações recebem cada operação com o respetivo tempo de implantação.

A avaliação abrange sexta-feira a domingo da mesma semana de Milão. Os perfis usam a calibração de segunda-feira e dez minutos de atraso na decisão. As chegadas estão separadas por seis horas. Duas horas após cada chegada mede-se o SLA de todos os serviços ativos, incluindo os iniciais. Todas as implantações simuladas terminam antes dessa medição. O denominador depende dos serviços que a política manteve ativos. Aceitar menos tráfego pode baixar o número de violações. Os sorteios de atividade e transporte são emparelhados por inventário, passo, serviço estável e, para o transporte, célula. Estes resultados descrevem três trajetórias por política e uma medição discreta por chegada. A comparação exige considerar simultaneamente a aceitação e as violações.

O MAVT aceitou 17/24 criações de serviço e 11/12 modificações. Nas seeds 14, 15 e 16, aceitou respetivamente 9, 11 e 8 pedidos, com 7/105, 11/168 e 3/125 violações. Em oito pedidos a trajetória MAVT teve zero opções viáveis, incluindo um alvo ausente. Em dezasseis houve uma só opção e em doze houve escolha entre alternativas.

O Sonnet recebeu o pedido, prioridades, descrições de anfitriões, capacidade livre DL/UL e opções geradas. A admissão foi verificada após a escolha. Das 35 decisões da API com esforço médio, 20 exigiram nova chamada e 15 reproduziram uma resposta arquivada para o mesmo conteúdo. Em cinco pedidos, o Sonnet escolheu uma ação inviável. Nos restantes dois devolveu uma recusa. Nenhum destes sete pedidos tinha uma ação viável. Um pedido adicional tinha o alvo ausente e dispensou a chamada. A API devolveu apenas o identificador da decisão. Um motivo de rejeição apresentado no monitor provém das verificações do simulador. A experiência usa pedidos estruturados para isolar a escolha da política. [Pedidos e respostas da API](etapa9-sonnet.json)

## Sensibilidades

| Política | Referência | Falha 10% | Falha 15% | Overhead 10% | Overhead 20% | Atraso fixo eMBB alargado | Base da fila com viés |
|---|---:|---:|---:|---:|---:|---:|---:|
| MAVT | 21 | 275 | 327 | 19 | 22 | 85 | 21 |
| Criar sempre | 20 | 275 | 327 | 19 | 21 | 84 | 20 |
| Reutilizar sempre | 18 | 252 | 300 | 17 | 19 | 72 | 18 |
| Regras | 21 | 275 | 327 | 19 | 22 | 85 | 21 |
| Sonnet | 21 | 275 | 327 | 19 | 22 | 85 | 21 |

A tabela conta violações nos mesmos estados instalados e com os denominadores da comparação principal. O choque de transporte é sorteado por célula e instante, partilhado pelos serviços dessa célula. Uma falha em qualquer célula viola o SLA do serviço. Esta regra explica o aumento acentuado em serviços multicélula. Os 10–15% são um pressuposto de stress que aplica à célula a proporção de colapso observada nos fluxos UdG. O overhead real varia em torno dos 14% nominais. No ensaio de atraso fixo, a componente real do eMBB varia entre 5–10 ms em DL e 8–20 ms em UL. O stress da fila usa o multiplicador de base entre 1,1 e 1,5. O preditor operacional mantém a calibração nominal nestes ensaios.

Com a mistura 50/50 dos pesos do intent e da entropia, o MAVT mudou três escolhas e criou doze instâncias, mantendo 28 aceitações e 21 violações. O Spearman entre TOPSIS e o negativo de Q do VIKOR foi definido em dez dos doze pedidos com escolha, com média de 0,99 e mínimo de 0,90. Em dois pedidos havia uma ordenação constante. Os dados por pedido estão no arquivo de trajetórias.

Cada alteração de tempo A3 repetiu a trajetória MAVT completa. Com 4,4 / 9 / 10 / 15 / 90 minutos criaram-se 12 / 10 / 10 / 9 / 9 instâncias. Em todos os casos houve 28 aceitações. Uma recriação com prazo de dez minutos inclui um minuto de reassociação e pode caber se A3 demorar até nove minutos. Nesse subconjunto da amostra não houve recriação viável, mesmo com 4,4 minutos. O limiar vem da regra de admissão; o seu efeito isolado não foi observado nesses pedidos.

## Revisão técnica dos casos reservados

Em 24 casos dos inventários 17–19, o revisor de IA registou a decisão e a justificação antes de consultar as escolhas MAVT. O boletim original obteve **22/24**. Na revisão, 18 casos permaneceram idênticos e tiveram **17/18** de concordância. Nos seis pedidos de modificação mudou apenas o início da janela apresentada. As opções, os valores dos critérios e os prazos coincidiram. A aplicação dos votos originais a esses seis casos deu **5/6**, mantendo o total de **22/24**. Estes seis votos foram recolhidos sobre a versão anterior do pedido. Entre os 14 casos com duas ou mais opções, foi **12/14**. Em seis casos não havia alternativa viável e em quatro havia uma única opção. A inclusão no conjunto dos primeiros do MAVT deu a mesma contagem da concordância exata. O revisor participou no desenho da experiência. Uma avaliação humana independente continua por realizar.

- **E17-3.** A IA manteve o URLLC no slice lógico próprio, dando prioridade ao isolamento e à margem de atraso. O MAVT escolheu migrar para s04, libertando cerca de 435 PRB.
- **E17-8.** A IA preferiu o isolamento adicional de um slice próprio. O MAVT preferiu reutilizar s11, com implementação imediata. As duas opções tinham o mesmo custo incremental e o mesmo risco previsto na precisão apresentada.

[Casos sem recomendações](etapa9-experts/cases.json) · [Boletim em branco](etapa9-experts/blank.csv) · [Escolhas e justificações da IA](etapa9-experts/ai-ballot.csv) · [Concordância por caso](etapa9-experts/agreement.json)

## Monitor do operador

A vista **Ao vivo** acompanha eventos emitidos durante uma execução do simulador. Mostra o pedido, as alternativas viáveis, os motivos de exclusão, a escolha e a medição posterior do SLA. Para o MAVT, o detalhe permite confrontar os critérios brutos, pesos e contribuições do vencedor e da segunda opção. Para decisões aceites, o monitor inclui o rascunho de atuação TMF921/CAMARA e os avisos de representação. A área CAMARA usa o retângulo envolvente das células, como na etapa 7. A confirmação de execução vem do simulador. Uma integração futura terá de obter confirmação e telemetria do controlador de rede.

Em **Histórico** podem consultar-se as trajetórias publicadas e os eventos das execuções locais. Os casos semelhantes são observações descritivas de outros inventários com a mesma política, classe e tipo de pedido. A consulta considera apenas medições anteriores ao instante simulado e ordena pela distância em ocupação de fundo, número de dispositivos e células. A seleção dos casos não altera a ação escolhida.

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
