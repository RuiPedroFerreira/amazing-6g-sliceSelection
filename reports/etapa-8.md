# Stage 8 · Learned digital twin

The analytic twin remains the operational predictor. In the original test the learned twin had lower overall Brier error on the known inventories, with a paired hourly interval excluding zero. On the first unseen inventory (seed 4), only the AUC difference excluded zero, favouring the analytic twin. Four additional unseen inventories also favoured the analytic twin in mean ROC AUC, 0.872 versus 0.803, with each network weighted equally. Their mean Brier difference was small and its interval included zero.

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

Monday's lower and upper tertiles of lagged city internet activity (672,822 and 953,361 in trace units) divide all hours into load bands. Stage 3 used representative instants at the 10th, 50th and 90th percentiles. Friday contributed nine high-load hours, giving 279 test observations on the known inventories and 99 on the new inventory. There were no observed total losses in seeds 1–4. The extension below observed one in seed 5.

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

Differences below are learned minus analytic. We used 10,000 paired bootstrap draws of the 72 test hours (seed 8), with all services and networks at each drawn hour kept together. Intervals describe variation across resampled hours conditional on these networks and fitted models. Serial dependence between hours and variation between networks limit their interpretation.

| Original cohort | Outcomes | Δ Brier [95% interval] | Δ AUC [95% interval] |
|---|---|---:|---:|
| Known inventories | All | −0.00378 [−0.00774, −0.00045] | −0.008 [−0.042, +0.020] |
| Known inventories | Finite | −0.00008 [−0.00324, +0.00241] | −0.037 [−0.076, +0.002] |
| Seed 4 | All | −0.00218 [−0.00665, +0.00106] | −0.032 [−0.068, −0.005] |
| Seed 4 | Finite | +0.00018 [−0.00143, +0.00170] | −0.062 [−0.117, −0.011] |

A constant probability fixed at the training-plus-validation event rate (10.44%) gives overall Brier scores of 0.05025 on the known networks and 0.04786 on seed 4. Both twins improve on this baseline in those two cohorts. The original comparison alone cannot establish that the learned twin memorised its training inventories.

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

## Transfer to four additional inventories

We evaluated seeds 5–8 using the saved Stage 8 model, the original calibration, and the same Friday–Sunday hours. The model file used here had SHA-256 `7d2e81f8dd5238dbde63e2d0a1b3f4980e64900537230f34f10b3633b372422b`. Predictions from the saved model exactly matched the recorded four output fields on all 3,024 original test rows before scoring the extension. Seed 4 was analysed before planning the extension and is reported separately. For the new cohort, metrics were calculated within each seed and then averaged with weight ¼. Counts in the mean row are totals.

| Inventory | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned |
|---|---:|---:|---:|---:|---:|
| 5 | 63 / 720 | 0.04674 | 0.04502 | 0.902 | 0.885 |
| 6 | 17 / 648 | 0.02451 | 0.02490 | 0.806 | 0.638 |
| 7 | 57 / 864 | 0.03269 | 0.02928 | 0.888 | 0.870 |
| 8 | 39 / 792 | 0.03448 | 0.03512 | 0.891 | 0.818 |
| Equal-weight mean | 176 / 3,024 | 0.03460 | 0.03358 | 0.872 | 0.803 |

For all observations, the mean AUC difference was −0.069 [−0.106, −0.032] and the mean Brier difference was −0.00102 [−0.00361, +0.00127]. Restricting the evaluation to the 2,949 finite-delay observations (101 violations) gave a mean AUC difference of −0.094 [−0.134, −0.054] and a mean Brier difference of +0.00120 [−0.00027, +0.00263]. Each bootstrap draw used the same sampled hours for all four seeds before averaging their metric differences. All 10,000 draws had defined AUC for each seed and population. [Per-inventory risk scores and paired intervals](etapa8-inventory-risk.csv)

The largest ranking gap occurred in seed 6, where all 17 violations had finite delay. Across the four seeds there were also 74 saturations and one total loss. The loss occurred in service s05 of seed 5. Both point-based SLA flags missed it. One observed loss is insufficient to estimate loss-detection performance.

For the 2,929 paired finite delay forecasts, equal-weight mean MAE was 4.872 ms for the analytic twin and 4.927 ms for the learned twin. The paired difference was +0.0545 ms [+0.0006, +0.1053]. Across all outcomes, the analytic point-based flag detected 59 of 176 violations with 3 false alarms. The learned flag detected 78 with 23 false alarms. These are counts at the existing point-based decision rule. [Per-inventory delay errors and SLA counts](etapa8-inventory-delay.csv)

The ranking advantage observed on seed 4 also appeared on four further simulated networks. This experiment varies the inventory and its hidden parameters together. It cannot identify memorisation as the cause. All five unseen networks share the same 72 traffic hours, with all nine high-load hours on Friday.

## Reproduction

From the repository root with processed Milan and UdG files available, run

```bash
uv run python scripts/stage8_report.py
```

The command writes telemetry, paired test predictions, the fitted model, delay summaries, bootstrap intervals, risk metrics, ROC coordinates and the plot to `data/processed/stage8-revised/`. Use `--reuse-telemetry` to fit and score from the revised telemetry. A second generation from the processed inputs reproduced every telemetry row, test prediction, ROC coordinate and aggregate metric. [Evaluation script](../scripts/stage8_report.py) · [Learned predictor](../src/slicesel/twin/learned.py)

To reproduce the inventory extension after generating the reference model, run

```bash
uv run python scripts/stage8_inventories.py
```

The extension writes its telemetry, paired test predictions, and the two inventory summary tables to `data/processed/stage8-inventories/`. Use `--reuse-telemetry` to rescore those rows with the saved model. A separate generation reproduced the complete contents of all four CSVs. [Inventory evaluation script](../scripts/stage8_inventories.py)
