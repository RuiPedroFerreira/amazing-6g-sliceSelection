# Etapa 3 · Recalibração com o mês do Milan

Os cenários passam a usar 62 dias do Milan (1 nov 2013 – 1 jan 2014) com papéis cronológicos fixos, definidos em `src/slicesel/twin/periods.py`, em hora de Milão: calibração e treino de 4 a 24 nov, validação de 25 nov a 1 dez, teste de 2 a 15 dez e stress (Natal e Ano Novo) de 16 dez a 1 jan. Os dias 1–3 nov ficam de fora. A escala do fundo, a média dos perfis e os percentis 10/50/90 dos cenários vêm só das três semanas de calibração. As outras semanas só se leem no instante pedido.

Com a calibração de três semanas, o inventário, os erros do preditor e as alternativas quase não mudam. A diferença visível está no eMBB com carga alta: o novo instante alto é uma hora de ponta de escritório, e um slice `shared` do business_district passa a saturar no preditor e no estado verdadeiro.

## Dados

Os 62 ficheiros diários verificaram contra o MD5 publicado pelo Dataverse, e os SHA-256 estão no `data/MANIFEST.csv`. A internet total da cidade não tem nenhum instante em falta: calibração 3 024, validação 1 008, teste 2 016 e stress 2 448 instantes de dez minutos. Na área do cenário (131 células × 8 928 instantes) faltavam 89 pares célula-instante em quatro células da zona do centro de congressos (7722: 58, 7623: 26, 7824: 4, 7823: 1). Quase todas as falhas são noturnas, e 25 caem na calibração, 5 no teste e 46 no stress. A semana original não tinha falhas.

Os pares em falta valem atividade 0, a regra que o carregador já aplica a campos vazios. Pressuposto declarado: algumas falhas podem ser falhas de recolha e não ausência de tráfego, porque a mediana da mesma célula e hora da semana noutras semanas é 7,6 (mediana geral dessas células: 12). A imputação daria no máximo 1,1 % dos PRB de uma célula. Não se usou porque traria informação das semanas de teste para a calibração.

## Calibração

| | Uma semana (4–10 nov) | Três semanas (4–24 nov) |
|---|---|---|
| Fator de escala do fundo | 1,4924 × 10⁻⁴ | 1,3516 × 10⁻⁴ |
| Célula e instante do pico | 5159, sex 8 nov 17h50 | 5061, sex 22 nov 16h10 |
| Instante de carga baixa | ter 5 nov 03h20 | sáb 9 nov 06h00 |
| Instante de carga média | dom 10 nov 19h30 | ter 12 nov 22h00 |
| Instante de carga alta | qua 6 nov 16h00 | qua 13 nov 17h20 |

O pico das três semanas é 10,4 % mais alto. Como a escala varia com o inverso do pico, a mesma atividade dá um fundo 9,4 % mais baixo.

## Preditor contra o estado verdadeiro

Mesmo protocolo do relatório 3.1: seeds de inventário 1–3, dez sorteios por inventário e parâmetros escondidos da seed 99. Cada célula mostra uma semana → três semanas. O erro é a mediana de 100 × (p90 previsto / p90 verdadeiro − 1) nas observações com ambos finitos.

| Carga | Tipo | Serviços | Obs. finitas | Erro mediano (%) | Violação prevista (%) | Violação verdadeira (%) | Índice médio |
|---|---|---:|---:|---:|---:|---:|---:|
| Baixa | URLLC | 13 → 13 | 130 → 130 | −5,7 → −5,7 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0060 → 0,0060 |
| Baixa | eMBB | 12 → 12 | 120 → 120 | −0,5 → −0,6 | 0,0 → 0,0 | 7,5 → 7,5 | 0,0611 → 0,0610 |
| Baixa | mMTC | 6 → 6 | 60 → 60 | 3,7 → 3,7 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0153 → 0,0153 |
| Média | URLLC | 13 → 13 | 130 → 130 | −5,5 → −5,6 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0061 → 0,0060 |
| Média | eMBB | 12 → 12 | 120 → 120 | −0,9 → −0,7 | 0,0 → 0,0 | 8,3 → 8,3 | 0,0704 → 0,0673 |
| Média | mMTC | 6 → 6 | 60 → 60 | 3,7 → 3,7 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0155 → 0,0154 |
| Alta | URLLC | 13 → 13 | 130 → 130 | −5,5 → −5,5 | 0,0 → 0,0 | 0,0 → 0,0 | 0,0063 → 0,0063 |
| Alta | eMBB | 12 → 12 | 107 → 96 | −3,1 → −3,1 | 0,0 → 16,7 | 29,2 → 33,3 | 0,1474 → 0,2479 |
| Alta | mMTC | 6 → 6 | 58 → 60 | 3,2 → 3,2 | 0,0 → 0,0 | 3,3 → 0,0 | 0,0155 → 0,0156 |

Os 16,7 % de violação prevista no eMBB alto são o slice s01 das seeds 2 e 3: eMBB `shared` no business_district. No novo instante alto, o perfil da zona sobe de 1,65 para 1,82 e o fundo máximo de 26 % para 31 % dos PRB. O preditor dá saturação, e o estado verdadeiro viola em 10/10 e 7/10 sorteios (antes, 6/10 em cada). É o caso previsto na decisão 10a: um slice admitido com procura nominal pode violar quando o perfil passa de 1.

## Alternativas

Com 99 pedidos de criação por nível (3 tipos × 11 zonas × 3 inventários), o K mediano continua 8 e a mediana de alternativas viáveis continua 1. A contraproposta passa de 10/12/13 % para 10/11/11 % (baixa/média/alta). O caso eMBB de downtown da etapa 5 (carga média, seed 1) mantém A1:s04 em primeiro em todos os métodos.

## Reprodução

```
scripts/download_data.sh milan      # DATAVERSE_EMAIL no ambiente; 62 dias
uv run python scripts/build_processed.py milan
uv run python scripts/review_scenarios.py atual {low,medium,high} {1,2,3} saída.json
```

Com os sete dias originais, o `build_processed.py` com leitura paralela e grelha completa reproduz byte a byte os dados processados anteriores.
