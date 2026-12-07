# Stage 8 · Learned digital twin

The analytic twin remains the operational predictor. On 1,484 paired finite delays, its mean absolute error was 3.507 ms, compared with 3.528 ms for the learned twin. Both detected the same 4 of 44 SLA violations. All four involved saturation. Both missed every finite-delay violation. The experiment evaluates future hours of three simulated networks with fixed inventories.

## What was observed and what was available at prediction time

Each hour produced one record per service per inventory. At time `t`, both predictors received the same inventory, reservations and calendar time. Their estimates of activity and background came from the Milan interval at `t − 10 min`. The learned inputs were service type, cell and device counts, local time encoded cyclically, and separate DL/UL measures of demand per cell, mean and maximum occupied PRBs, and mean and maximum host utilisation over the service area. Utilisation inputs were capped at 2. Occupied PRBs include background and reservations. The learned predictor receives neither truth parameters nor the analytic prediction.

The simulator used activity and background at `t`, hidden radio parameters fixed per inventory, and a fresh draw of activity and transport for each observation time. For each active direction, the simulator combined radio and transport within each cell and calculated the p90 of the traffic-weighted mixture across cells. The service target was the larger directional p90. UdG/UPC supplied the transport component. The end-to-end delay labels came from simulation.

## Temporal evaluation

The initial inventory, background scale, mean activity and city-load cutoffs used 4 November 2013 only. Background occupancy was capped at capacity. The inventories used seeds 1, 2 and 3 and contained 31 services in total. Every inventory and service at a given timestamp belonged to the same partition. Times below are local to Milan.

| Partition | Dates in November | Hourly timestamps | Service observations | Finite without loss | Total loss in any cell | Infinite p90 without loss |
|---|---|---:|---:|---:|---:|---:|
| Train | 5–7 | 72 | 2,232 | 2,136 | 1 | 95 |
| Validation | 8 | 24 | 744 | 711 | 0 | 33 |
| Test | 9–10 | 48 | 1,488 | 1,484 | 0 | 4 |

A gradient-boosted regressor minimised absolute error on finite observations without loss. A separate classifier learned the three outcomes using all training rows. Both used 80 trees. Regressor validation MAE for depths 1, 2 and 3 was 3.478, 3.497 and 3.505 ms respectively. Both models were then fitted at depth 1 on training and validation combined. The SLA decision uses the predicted outcome and the service's latency target. A predicted loss flags an availability violation and leaves the delay estimate undefined. Predicted saturation yields infinite delay.

## Paired test results

MAE and median signed error (prediction minus observation) use the same rows for both twins, requiring finite predictions and finite observed delay without loss. SLA counts include every row. The missed and false-alarm columns apply to **each** twin because their binary decisions coincided on every row.

| Group | Observations | Finite pairs | Analytic MAE (ms) | Learned MAE (ms) | Analytic median signed (ms) | Learned median signed (ms) | Missed / actual violations | False alarms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| All | 1,488 | 1,484 | 3.507 | 3.528 | −0.229 | +0.099 | 40 / 44 | 0 |
| URLLC | 624 | 624 | 0.509 | 0.470 | −0.193 | +0.011 | 3 / 3 | 0 |
| eMBB | 576 | 572 | 1.544 | 1.634 | −0.434 | +0.485 | 33 / 37 | 0 |
| mMTC | 288 | 288 | 13.901 | 13.912 | +1.047 | +0.099 | 4 / 4 | 0 |
| Low load | 589 | 589 | 3.721 | 3.701 | −0.226 | +0.088 | 11 / 11 | 0 |
| Medium load | 899 | 895 | 3.366 | 3.413 | −0.236 | +0.102 | 29 / 33 | 0 |
| High load | 0 | 0 | — | — | — | — | — | — |

Most missed violations belonged to eMBB (33 of 40). Both twins raised zero false alarms across 1,444 compliant observations. For mMTC the learned twin brought the median signed error closer to zero while leaving the mean absolute error near 13.9 ms. The CSV gives the full service-type × load breakdown, including empty groups. [Paired metrics by group](etapa8-comparison.csv)

The city-load bands use Monday's lower and upper tertiles of lagged city internet activity (672,822 and 953,361 in trace units). No test hour reached the upper band during the weekend. The held-out sample therefore gives no estimate of high-load performance or of total-loss detection. Multiple services at the same hour share network conditions. The 1,488 rows represent 48 test hours in the same three inventories, with simulated labels.

## Reproduction

From the repository root, with the processed Milan and UdG files available, run:

```bash
uv run python scripts/stage8_report.py
```

The command writes the full telemetry, paired test predictions, aggregate comparison and fitted model to `data/processed/stage8/`. Use `--reuse-telemetry` to repeat fitting and scoring on the saved rows. A second generation from the processed inputs reproduced every telemetry row, test prediction and aggregate metric. [Evaluation script](../scripts/stage8_report.py) · [Learned predictor](../src/slicesel/twin/learned.py)
