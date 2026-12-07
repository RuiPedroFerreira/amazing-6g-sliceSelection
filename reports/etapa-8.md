# Stage 8 · Learned digital twin

The analytic twin remains the operational predictor. The learned twin now emits the probability of an end-to-end SLA violation for each service. Its overall Brier score was lower on both the original inventories and a new inventory. The analytic transport risk index had higher ROC AUC in both cohorts, including when evaluation was restricted to services with finite observed delay. Paired delay errors were indistinguishable at the precision of this experiment.

## What was observed and what was available at prediction time

Each hour produced one record per service per inventory. At time `t`, both predictors received the same inventory, reservations and calendar time. Their estimates of activity and background came from the Milan interval at `t − 10 min`. The learned inputs were service type, cell and device counts, local time encoded cyclically, and separate DL/UL measures of demand per cell, mean and maximum occupied PRBs, and mean and maximum host utilisation over the service area. Utilisation inputs were capped at 2. Occupied PRBs include background and reservations. The learned predictor receives neither truth parameters nor the analytic prediction.

The simulator used activity and background at `t`, hidden radio parameters fixed per inventory, and a fresh draw of activity and transport for each observation time. For each active direction, the simulator combined radio and transport within each cell and calculated the p90 of the traffic-weighted mixture across cells. The service target was the larger directional p90. UdG/UPC supplied the transport component. The end-to-end delay labels came from simulation.

## Temporal evaluation

The background scale, mean activity and city-load cutoffs used Monday 4 November 2013 only. Background occupancy was capped at capacity. The revised chronological split includes a weekday and the weekend in the test. Every service at a given timestamp belongs to the same partition. Times are local to Milan.

| Partition | Dates in November | Inventories | Hours | Service observations | Finite without loss | Total loss in any cell | Infinite p90 without loss |
|---|---|---|---:|---:|---:|---:|---:|
| Train | Tue 5 – Wed 6 | Seeds 1–3 | 48 | 1,488 | 1,418 | 1 | 69 |
| Validation | Thu 7 | Seeds 1–3 | 24 | 744 | 718 | 0 | 26 |
| Test, known inventories | Fri 8 – Sun 10 | Seeds 1–3 | 72 | 2,232 | 2,195 | 0 | 37 |
| Test, new inventory | Fri 8 – Sun 10 | Seed 4 | 72 | 792 | 774 | 0 | 18 |

The new inventory had 11 services and its own hidden network parameters. We used it only for scoring. The other three inventories retained the same 31 services and hidden parameters across all partitions. Their results describe future hours on known networks, where combinations of service features can identify a service even without an explicit ID. Seed 4 measures transfer to one new simulated network exposed to the same city traffic and calendar hours. Friday previously served as validation and earlier reports examined the weekend. This revision reuses that week of traffic.

Monday's lower and upper tertiles of lagged city internet activity (672,822 and 953,361 in trace units) divide all hours into load bands. Stage 3 used representative instants at the 10th, 50th and 90th percentiles. Friday contributed nine high-load hours, giving 279 test observations on the known inventories and 99 on the new inventory. There were no test losses, so total-loss detection remains unmeasured.

## Probability of SLA violation

The binary classifier estimates the probability of an SLA violation within a service-hour. Its label is true for loss of any backhaul, infinite p90 from saturation, or finite end-to-end p90 exceeding the requested delay. It sees the same ex ante features as the delay regressor plus the requested latency target. We kept the conditional delay estimate and its point-based SLA flag available separately. A median latency prediction can stay below the target even when the predicted probability of crossing it is material.

Each gradient-boosted model uses 80 trees. We tried depths 1, 2 and 3 using training rows only. Validation selected depth 2 by finite-delay MAE (4.180 ms) for the delay regressor and its companion outcome classifier, and depth 1 by Brier score (0.04055) for the binary risk model. We refitted on Tuesday through Thursday before scoring either cohort.

The analytic comparator is the existing additive transport and total-loss index `p_violation`. It omits radio uncertainty. We scored both outputs against the same observed end-to-end event. Lower Brier scores indicate lower mean squared probability error. Higher ROC AUC indicates better ranking of violations across thresholds. The finite-delay rows condition only on the observed outcome, so all finite-delay violations enter this comparison regardless of either twin's point forecast.

| Test cohort | Observed outcomes | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned |
|---|---|---:|---:|---:|---:|---:|
| Known inventories | All | 111 / 2,232 | 0.03555 | 0.03177 | 0.868 | 0.860 |
| Known inventories | Finite, no loss | 74 / 2,195 | 0.03083 | 0.03075 | 0.828 | 0.792 |
| New inventory | All | 37 / 792 | 0.02532 | 0.02314 | 0.915 | 0.883 |
| New inventory | Finite, no loss | 19 / 774 | 0.02184 | 0.02202 | 0.836 | 0.773 |

Within the finite-delay rows, the learned probability had a median of 8.0% on violations and 1.7% on compliant observations in the known inventories. On the new inventory those medians were 5.7% and 1.5%. The overall Brier advantage narrowed on the known finite rows and reversed on the new finite rows. The ROC curves preserve the full trade-off between detections and false alarms. Choosing an operational alarm threshold would require an agreed cost for each. [Risk metrics](etapa8-risk.csv)

![ROC curves for both twins on known and new inventories, covering all observations and the finite-delay subset](etapa8-roc.png)

## Paired delay errors

These means use observed finite p90 without loss and finite point predictions from both twins. The confidence interval is for learned MAE minus analytic MAE. We sampled whole test hours with replacement 10,000 times (seed 8), keeping all services and predictions from each drawn hour together. This interval describes uncertainty across sampled hours, subject to serial dependence, conditional on the fitted models and inventories.

| Test cohort | Finite pairs | Analytic MAE (ms) | Learned MAE (ms) | Difference (ms) | 95% interval (ms) |
|---|---:|---:|---:|---:|---:|
| Known inventories | 2,186 | 3.552 | 3.553 | +0.002 | [−0.091, +0.088] |
| New inventory | 769 | 4.398 | 4.348 | −0.050 | [−0.196, +0.098] |

The point-based SLA flag detected 28 of 111 violations on the known inventories with 6 false alarms for the analytic twin, and 36 with 22 false alarms for the learned twin. Both flagged 16 of 37 violations on the new inventory, with 1 and 3 false alarms respectively. These counts describe the point forecast and predicted loss or saturation. The probability comparison above uses every threshold. [Paired delay and point-flag metrics by service type and load](etapa8-comparison.csv) · [Bootstrap estimates](etapa8-mae-intervals.csv)

The earlier weekend-only evaluation at commit `8be3c68` gave 3.507 ms for the analytic twin and 3.528 ms for the learned twin on 1,484 pairs, a difference of +0.021 ms (95% hourly bootstrap interval [−0.015, +0.057]). Both point-based flags detected the four saturations and missed 40 finite-delay violations. The earlier evaluation had no learned probability output.

## Reproduction

From the repository root with processed Milan and UdG files available, run

```bash
uv run python scripts/stage8_report.py
```

The command writes telemetry, paired test predictions, the fitted model, delay summaries, bootstrap intervals, risk metrics, ROC coordinates and the plot to `data/processed/stage8-revised/`. Use `--reuse-telemetry` to fit and score from the revised telemetry. A second generation from the processed inputs reproduced every telemetry row, test prediction, ROC coordinate and aggregate metric. [Evaluation script](../scripts/stage8_report.py) · [Learned predictor](../src/slicesel/twin/learned.py)
