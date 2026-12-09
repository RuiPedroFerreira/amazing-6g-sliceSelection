# AMAZING-6G · Intent → Slice Selection (PoC)

Prova de conceito que recebe um intent e decide, com MCDM, se reutiliza, ajusta ou cria um network slice. O desenho e as decisões estão em [CLAUDE.md](CLAUDE.md).

```bash
uv run pytest
```

## Intent translation

Service requests, structured responses and user-facing translation errors are in English. The command below sends the English request to the Sonnet API.

```bash
echo 'Increase uplink throughput by 8% on slice s07 in cell 501 within 12 minutes.' | uv run python -m slicesel.intent
```

Configure `SLICESEL_ANTHROPIC_API_KEY` or the project key file. The CLI uses Sonnet 5.5 by default. Stage 7 uses `--engine api-auto` to allow a deterministic rules fallback when extraction fails. The response identifies the translator that supplied the result. Use `--engine rules` for the deterministic baseline or `--engine ollama` for the local model. [Stage 6 evaluation](reports/etapa-6.md)

## Stage 7 case study

Open the [executed notebook](notebooks/stage7-slice-decisions.ipynb) to inspect five English requests, their translations, admission and ranking results, and simulated actuation. From the project root, run `uv run --group notebook jupyter execute notebooks/stage7-slice-decisions.ipynb` to recompute the decisions using the processed Milan and UdG data. The default execution reads the [recorded Sonnet translations](notebooks/stage7-translations.json). Set `LIVE = True` in the notebook to repeat the five API translations. `uv run python scripts/stage7_record.py` records them again at the current medium-load instant; the recording of 9 December 2026 used the instant of the month calibration (12 November 2013, 22:00 in Milan) and returned the same model responses as the original recording.

## Stage 8 learned twin

Run `uv run python scripts/stage8_report.py` with the processed Milan and UdG data to train the learned twin and compare it with the analytic predictor on held-out hours. The command saves the fitted model, paired predictions, risk scores and ROC curves under `data/processed/stage8-revised/`. [Evaluation and results](reports/etapa-8.md)

## Stage 9 training diversity sensitivity

Run `uv run python scripts/stage9_diversity.py` to compare training on three, six and eight inventories against the same five unseen networks. [Protocol and results](reports/etapa-9-diversity.md)

## Dados

Os datasets ficam em `data/`, fora do Git. A origem, a data, o SHA-256 e a licença de cada ficheiro descarregado são registados em `data/MANIFEST.csv`.

```bash
scripts/download_data.sh                    # descarrega o que falta e verifica o resto
scripts/download_data.sh --manual           # só verifica ficheiros já copiados para data/raw/
scripts/download_data.sh orion caif         # só alguns datasets (1.ª coluna de scripts/sources.csv)
```

Um ficheiro existente nunca é substituído. `--register` acrescenta ao manifesto um ficheiro presente que ainda lá não esteja. Os carregadores estão em `slicesel.datasets`.

| Dataset | Fonte | Licença |
| --- | --- | --- |
| `orion` | [gabiSmachado/ORION](https://github.com/gabiSmachado/ORION) | sem licença (não redistribuir) |
| `caif` | [Contract-based Agentic Intent Framework](https://github.com/bmw-ece-ntust/Contract-based_Agentic_Intent_Framework) | Apache-2.0 |
| `udg` | [Slicing UdG/UPC](https://doi.org/10.5281/zenodo.10610616) | CC BY 4.0 |
| `milan_post` | [Milan pós-processado](https://doi.org/10.5281/zenodo.14012612) | CC BY 4.0 |
| `milan` | ver abaixo | ODbL 1.0 |

O Milan só se descarrega automaticamente com `DATAVERSE_EMAIL=... scripts/download_data.sh milan`: o email responde ao guestbook do Dataverse e não é gravado.

Depois do download, `uv run python scripts/build_processed.py` gera `data/processed/`: o Milan só nas células das zonas, a internet total da cidade e a forma do atraso de transporte do UdG/UPC (cerca de 7 min).

### Milan (Telecom Italia)

Dados [from BigDataChallenge contest](http://www.telecomitalia.com/tit/en/bigdatachallenge.html), sob licença [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/):

- [Telecommunications - SMS, Call, Internet - MI](https://doi.org/10.7910/DVN/EGZHFV) (4 a 10 de novembro de 2013)
- [Milano Grid](https://doi.org/10.7910/DVN/QJWLFU)

## Stage 9 decision monitor

Run `uv run python scripts/stage9_monitor.py` and open [the local monitor](http://127.0.0.1:8790). **Ao vivo** starts a simulator run and displays arrivals, admissions and observed outcomes as they happen. Select **Reservas concorrentes** for a three-request walkthrough of booking, a capacity conflict, activation and expiry. The decision detail shows CAMARA representation issues and the sequential benchmark includes hourly SLA observations with a paired no-action comparison. **Histórico** compares frozen trajectories and opens completed event logs. For Sonnet, choose a fresh API decision or replay a recorded response. The simulator requires the processed Milan and UdG inputs. The archived results can be browsed without these datasets. [Sequential evaluation and reproduction](reports/etapa-9-sequencial.md)
