# Stage 8 · Learned digital twin

The analytic twin remains the operational predictor. In the original test the learned twin had lower overall Brier error on the known inventories, with a paired hourly interval that only just excluded zero; its ROC AUC there was slightly higher, with an interval including zero. On the first unseen inventory (seed 4), only the AUC difference excluded zero, favouring the analytic twin. Four additional unseen inventories also favoured the analytic twin in mean ROC AUC, 0.871 versus 0.840, with each network weighted equally. Their mean Brier difference was small and its interval included zero.

**Revision of 9 December 2026.** The hidden parameters of the simulated true state used the same random stream as the inventory generator for the same seed, so some device counts and per-cell spectral efficiencies were drawn from identical numbers. The hidden parameters now use their own stream (`HiddenParams.draw`, `default_rng([seed, 1])`). Predictions and inventories are unchanged; observed outcomes, the fitted model and every number below were regenerated. Validation now selects depth 1 for the delay regressor. The main change from the previous version: on the known inventories the learned twin no longer ranks violations worse than the analytic twin, and the AUC gap on unseen networks halved (−0.031 instead of −0.069) while still excluding zero.

## What was observed and what was available at prediction time

Each hour produced one record per service per inventory. At time `t`, both predictors received the same inventory, reservations and calendar time. Their estimates of activity and background came from the Milan interval at `t − 10 min`. The learned inputs were service type, cell and device counts, local time encoded cyclically, and separate DL/UL measures of demand per cell, mean and maximum occupied PRBs, and mean and maximum host utilisation over the service area. Utilisation inputs were capped at 2. Occupied PRBs include background and reservations. The learned predictor receives neither truth parameters nor the analytic prediction.

The simulator used activity and background at `t`, hidden radio parameters fixed per inventory, and a fresh draw of activity and transport for each observation time. For each active direction, the simulator combined radio and transport within each cell and calculated the p90 of the traffic-weighted mixture across cells. The service target was the larger directional p90. UdG/UPC supplied the transport component. The end-to-end delay labels came from simulation.

## Temporal evaluation

The background scale, mean activity and city-load cutoffs used Monday 4 November 2013 only. Background occupancy was capped at capacity. The revised chronological split includes a weekday and the weekend in the test. Every service at a given timestamp belongs to the same partition. Times are local to Milan.

| Partition | Dates in November | Inventories | Hours | Service observations | Finite without loss | Total loss in any cell | Infinite p90 without loss |
|---|---|---|---:|---:|---:|---:|---:|
| Train | Tue 5 – Wed 6 | Seeds 1–3 | 48 | 1,488 | 1,430 | 1 | 57 |
| Validation | Thu 7 | Seeds 1–3 | 24 | 744 | 715 | 0 | 29 |
| Test, known inventories | Fri 8 – Sun 10 | Seeds 1–3 | 72 | 2,232 | 2,199 | 0 | 33 |
| Test, new inventory | Fri 8 – Sun 10 | Seed 4 | 72 | 792 | 777 | 0 | 15 |

The new inventory had 11 services and its own hidden network parameters. We used it only for scoring. The other three inventories retained the same 31 services and hidden parameters across all partitions. Their results describe future hours on known networks, where combinations of service features can identify a service even without an explicit ID. Seed 4 measures transfer to one new simulated network exposed to the same city traffic and calendar hours. Friday previously served as validation and earlier reports examined the weekend. This revision reuses that week of traffic.

Monday's lower and upper tertiles of lagged city internet activity (672,822 and 953,361 in trace units) divide all hours into load bands. Stage 3 used representative instants at the 10th, 50th and 90th percentiles. Friday contributed nine high-load hours, giving 279 test observations on the known inventories and 99 on the new inventory. There were no observed total losses in seeds 1–4. The extension below observed one in seed 5.

## Probability of SLA violation

The binary classifier estimates the probability of an SLA violation within a service-hour. Its label is true for loss of any backhaul, infinite p90 from saturation, or finite end-to-end p90 exceeding the requested delay. It sees the same ex ante features as the delay regressor plus the requested latency target. We kept the conditional delay estimate and its point-based SLA flag available separately. A median latency prediction can stay below the target even when the predicted probability of crossing it is material.

Each gradient-boosted model uses 80 trees. We tried depths 1, 2 and 3 using training rows only. Validation selected depth 1 by finite-delay MAE (4.210 ms, against 4.217 ms for depth 2) for the delay regressor and its companion outcome classifier, and depth 1 by Brier score (0.04070) for the binary risk model. We refitted on Tuesday through Thursday before scoring either cohort.

The analytic comparator is the existing additive transport and total-loss index `p_violation`. It omits radio uncertainty. We scored both outputs against the same observed end-to-end event. Lower Brier scores indicate lower mean squared probability error. Higher ROC AUC indicates better ranking of violations across thresholds. The finite-delay rows condition only on the observed outcome, so all finite-delay violations enter this comparison regardless of either twin's point forecast.

| Test cohort | Observed outcomes | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned |
|---|---|---:|---:|---:|---:|---:|
| Known inventories | All | 110 / 2,232 | 0.03508 | 0.03055 | 0.868 | 0.877 |
| Known inventories | Finite, no loss | 77 / 2,199 | 0.03135 | 0.02910 | 0.817 | 0.826 |
| New inventory | All | 33 / 792 | 0.02334 | 0.02183 | 0.919 | 0.875 |
| New inventory | Finite, no loss | 18 / 777 | 0.02077 | 0.02075 | 0.853 | 0.771 |

Differences below are learned minus analytic. We used 10,000 paired bootstrap draws of the 72 test hours (seed 8), with all services and networks at each drawn hour kept together. Intervals describe variation across resampled hours conditional on these networks and fitted models. Serial dependence between hours and variation between networks limit their interpretation.

| Original cohort | Outcomes | Δ Brier [95% interval] | Δ AUC [95% interval] |
|---|---|---:|---:|
| Known inventories | All | −0.00453 [−0.01006, −0.00003] | +0.009 [−0.012, +0.028] |
| Known inventories | Finite | −0.00225 [−0.00662, +0.00105] | +0.009 [−0.019, +0.038] |
| Seed 4 | All | −0.00151 [−0.00548, +0.00147] | −0.045 [−0.089, −0.010] |
| Seed 4 | Finite | −0.00001 [−0.00198, +0.00197] | −0.082 [−0.162, −0.019] |

A constant probability fixed at the training-plus-validation event rate (10.17%) gives overall Brier scores of 0.04960 on the known networks and 0.04353 on seed 4. Both twins improve on this baseline in those two cohorts. The original comparison alone cannot establish that the learned twin memorised its training inventories.

Within the finite-delay rows, the learned probability had a median of 8.1% on violations and 2.0% on compliant observations in the known inventories. On the new inventory those medians were 7.4% and 2.0%. The overall Brier advantage narrowed on the known finite rows and vanished on the new finite rows. The ROC curves preserve the full trade-off between detections and false alarms. Choosing an operational alarm threshold would require an agreed cost for each. [Risk metrics](etapa8-risk.csv)

![ROC curves for both twins on known and new inventories, covering all observations and the finite-delay subset](etapa8-roc.png)

## Paired delay errors

These means use observed finite p90 without loss and finite point predictions from both twins. The confidence interval is for learned MAE minus analytic MAE. We sampled whole test hours with replacement 10,000 times (seed 8), keeping all services and predictions from each drawn hour together. This interval describes uncertainty across sampled hours, subject to serial dependence, conditional on the fitted models and inventories.

| Test cohort | Finite pairs | Analytic MAE (ms) | Learned MAE (ms) | Difference (ms) | 95% interval (ms) |
|---|---:|---:|---:|---:|---:|
| Known inventories | 2,191 | 3.514 | 3.434 | −0.080 | [−0.213, +0.003] |
| New inventory | 772 | 4.291 | 4.317 | +0.026 | [−0.025, +0.074] |

The point-based SLA flag detected 28 of 110 violations on the known inventories with 6 false alarms for the analytic twin, and 38 with 6 false alarms for the learned twin. Both flagged 15 of 33 violations on the new inventory, with 2 false alarms each. These counts describe the point forecast and predicted loss or saturation. The probability comparison above uses every threshold. [Paired delay and point-flag metrics by service type and load](etapa8-comparison.csv) · [Bootstrap estimates](etapa8-mae-intervals.csv)

The earlier weekend-only evaluation at commit `8be3c68`, before the revision of the random streams, gave 3.507 ms for the analytic twin and 3.528 ms for the learned twin on 1,484 pairs, a difference of +0.021 ms (95% hourly bootstrap interval [−0.015, +0.057]). Both point-based flags detected the four saturations and missed 40 finite-delay violations. The earlier evaluation had no learned probability output.

## Transfer to four additional inventories

We evaluated seeds 5–8 using the saved Stage 8 model, the original calibration, and the same Friday–Sunday hours. The model file used here had SHA-256 `12557a314c54ad3debf94f2087d2941e3b973a26076bed38d316a8d84ad250d8`. Predictions from the saved model exactly matched the recorded four output fields on all 3,024 original test rows before scoring the extension. Seed 4 was analysed before planning the extension and is reported separately. For the new cohort, metrics were calculated within each seed and then averaged with weight ¼. Counts in the mean row are totals.

| Inventory | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned |
|---|---:|---:|---:|---:|---:|
| 5 | 74 / 720 | 0.05363 | 0.05053 | 0.910 | 0.902 |
| 6 | 20 / 648 | 0.02840 | 0.02814 | 0.827 | 0.760 |
| 7 | 39 / 864 | 0.03357 | 0.03005 | 0.885 | 0.876 |
| 8 | 31 / 792 | 0.03440 | 0.03600 | 0.864 | 0.823 |
| Equal-weight mean | 164 / 3,024 | 0.03750 | 0.03618 | 0.871 | 0.840 |

For all observations, the mean AUC difference was −0.031 [−0.052, −0.014] and the mean Brier difference was −0.00132 [−0.00376, +0.00084]. Restricting the evaluation to the 2,963 finite-delay observations (103 violations) gave a mean AUC difference of −0.040 [−0.063, −0.019] and a mean Brier difference of +0.00005 [−0.00224, +0.00202]. Each bootstrap draw used the same sampled hours for all four seeds before averaging their metric differences. All 10,000 draws had defined AUC for each seed and population. [Per-inventory risk scores and paired intervals](etapa8-inventory-risk.csv)

The largest ranking gap occurred in seed 6, where all 20 violations had finite delay. Across the four seeds there were also 60 saturations and one total loss. The loss occurred in service s05 of seed 5. Both point-based SLA flags missed it. One observed loss is insufficient to estimate loss-detection performance.

For the 2,948 paired finite delay forecasts, equal-weight mean MAE was 4.892 ms for the analytic twin and 4.863 ms for the learned twin. The paired difference was −0.029 ms [−0.146, +0.044]. Across all outcomes, the analytic point-based flag detected 52 of 164 violations with 10 false alarms. The learned flag detected 59 with 11 false alarms. These are counts at the existing point-based decision rule. [Per-inventory delay errors and SLA counts](etapa8-inventory-delay.csv)

The ranking advantage observed on seed 4 also appeared, on average, on four further simulated networks. Per network, its interval excluded zero in seeds 6 and 8 and included zero in seeds 5 and 7. This experiment varies the inventory and its hidden parameters together. It cannot identify memorisation as the cause. All five unseen networks share the same 72 traffic hours, with all nine high-load hours on Friday.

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
