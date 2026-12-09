# Stage 8 · Learned digital twin

The analytic twin remains the operational predictor. On the three known inventories, the learned twin had lower overall Brier error and lower delay MAE in a fortnight of December test hours. Both paired hourly intervals excluded zero. Its ROC AUC there was essentially equal to the analytic twin's, with an interval including zero. On the first unseen inventory (seed 4), the analytic twin ranked violations better, and the learned twin had a higher delay MAE. Both intervals excluded zero. The Brier difference was inconclusive. On four further unseen inventories, the equal-weight mean also favoured the analytic twin in ROC AUC, with an interval excluding zero. The Brier and MAE differences there were inconclusive.

**Revision of 9 December 2026 (month of data).** The evaluation now uses the month split in `twin/periods.py`. The previous version used one week: Monday 4 November for calibration, Tuesday–Wednesday for training, Thursday for validation and Friday–Sunday for testing. It is kept at `6b4fa12`. Calibration and training now share 4–24 November. This period sets the background scale, the activity baselines and the load tertiles. Validation is 25 November – 1 December. The test covers 2–15 December, and a stress period covers 16 December – 1 January. Everything below was regenerated. The weekly conclusions hold. On the known inventories, the weekly MAE interval included zero and the monthly interval excludes it. The weekly Brier interval already excluded zero, by a small margin, and the monthly interval does so more clearly. The AUC difference remains inconclusive. On the unseen inventories, the AUC gap narrowed and its interval still excludes zero.

## What was observed and what was available at prediction time

Each hour produced one record per service per inventory. At time `t`, both predictors received the same inventory, reservations and calendar time. Their estimates of activity and background came from the Milan interval at `t − 10 min`. The learned inputs were service type, cell and device counts, local time encoded cyclically, and separate DL/UL measures of demand per cell, mean and maximum occupied PRBs, and mean and maximum host utilisation over the service area. Utilisation inputs were capped at 2. Occupied PRBs include background and reservations. The learned predictor receives neither truth parameters nor the analytic prediction.

The simulator used activity and background at `t`, hidden radio parameters fixed per inventory, and a fresh draw of activity and transport for each observation time. Hidden parameters use their own random stream (`HiddenParams.draw`, `default_rng([seed, 1])`), independent of the inventory generator. For each active direction, the simulator combined radio and transport within each cell and calculated the p90 of the traffic-weighted mixture across cells. The service target was the larger directional p90. UdG/UPC supplied the transport component. The end-to-end delay labels came from simulation.

## Temporal evaluation

Full weeks run from Monday to Sunday. Times are local to Milan and every service at a given timestamp belongs to the same partition. Nothing that calibrates or trains comes from a period after the one evaluated. Background occupancy was capped at capacity.

| Partition | Dates (Milan time) | Inventories | Hours | Service observations | Finite without loss | Total loss in any cell | Infinite p90 without loss | Violations |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Train | 4–24 Nov | Seeds 1–3 | 504 | 15,624 | 15,329 | 6 | 289 | 1,002 |
| Validation | 25 Nov – 1 Dec | Seeds 1–3 | 168 | 5,208 | 5,136 | 1 | 71 | 289 |
| Test, known inventories | 2–15 Dec | Seeds 1–3 | 336 | 10,416 | 10,293 | 1 | 122 | 607 |
| Test, new inventory | 2–15 Dec | Seed 4 | 336 | 3,696 | 3,609 | 2 | 85 | 203 |
| Stress, known inventories | 16 Dec – 1 Jan | Seeds 1–3 | 408 | 12,648 | 12,595 | 2 | 51 | 493 |
| Stress, new inventory | 16 Dec – 1 Jan | Seed 4 | 408 | 4,488 | 4,451 | 3 | 34 | 122 |

The new inventory had 11 services and its own hidden network parameters. We used it only for scoring. The other three inventories kept the same 31 services and hidden parameters across all partitions. Their results describe future hours on known networks, where combinations of service features can identify a service even without an explicit ID. Seed 4 measures transfer to one new simulated network exposed to the same city traffic and calendar hours.

The lower and upper tertiles of lagged city internet activity in the calibration weeks (612,172 and 864,985 in trace units) divide all hours into load bands. Stage 3 still uses the 10th, 50th and 90th percentiles for its representative instants. The test had 38 high-load hours in 336: 1,178 observations on the known inventories and 418 on the new one. The stress period had 2 high-load hours in 408 (17 December, 16:00 and 17:00): 62 and 22 observations. Christmas traffic is lower than November traffic, so the stress period tests a change in the traffic regime, not high load.

## Probability of SLA violation

The binary classifier estimates the probability of an SLA violation within a service-hour. Its label is true for loss of any backhaul, infinite p90 from saturation, or finite end-to-end p90 exceeding the requested delay. It sees the same ex ante features as the delay regressor plus the requested latency target. We kept the conditional delay estimate and its point-based SLA flag available separately. A median latency prediction can stay below the target even when the predicted probability of crossing it is material.

Each gradient-boosted model uses 80 trees. We tried depths 1, 2 and 3 using training rows only. For the delay regressor and its companion outcome classifier, validation selected depth 2 by finite-delay MAE: 3.409 ms, against 3.413 ms for depth 1 and 3.419 ms for depth 3. The margin is small. For the binary risk model, it selected depth 1 by Brier score: 0.03764, against 0.03807 for depth 2. We refitted on training plus validation before scoring any cohort. The fitted model had SHA-256 `4b745b44c3cd633a1f14ccb9259c1f53397bc5b167978985fee9db46aa3d453e`.

The analytic comparator is the existing additive transport and total-loss index `p_violation`. It omits radio uncertainty. We scored both outputs against the same observed end-to-end event. Lower Brier scores indicate lower mean squared probability error. Higher ROC AUC indicates better ranking of violations across thresholds. The finite-delay rows condition only on the observed outcome, so all finite-delay violations enter this comparison regardless of either twin's point forecast.

| Period | Cohort | Outcomes | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned |
|---|---|---|---:|---:|---:|---:|---:|
| Test | Known inventories | All | 607 / 10,416 | 0.04795 | 0.04340 | 0.846 | 0.845 |
| Test | Known inventories | Finite, no loss | 484 / 10,293 | 0.04195 | 0.04099 | 0.817 | 0.810 |
| Test | Seed 4 | All | 203 / 3,696 | 0.02977 | 0.02995 | 0.921 | 0.911 |
| Test | Seed 4 | Finite, no loss | 116 / 3,609 | 0.02711 | 0.02816 | 0.880 | 0.860 |
| Stress | Known inventories | All | 493 / 12,648 | 0.03459 | 0.03350 | 0.810 | 0.794 |
| Stress | Known inventories | Finite, no loss | 440 / 12,595 | 0.03207 | 0.03231 | 0.792 | 0.772 |
| Stress | Seed 4 | All | 122 / 4,488 | 0.02052 | 0.01936 | 0.866 | 0.847 |
| Stress | Seed 4 | Finite, no loss | 85 / 4,451 | 0.01809 | 0.01824 | 0.840 | 0.807 |

The differences below are learned minus analytic. We used 10,000 paired bootstrap draws of the 336 test hours (seed 8). Each draw kept all services and networks at a drawn hour together. The intervals describe variation between hours for the evaluated inventories, conditional on the fitted models. Serial dependence between hours and variation between networks limit their interpretation. Stress risk metrics are point estimates and have no intervals.

| Test cohort | Outcomes | Δ Brier [95% interval] | Δ AUC [95% interval] |
|---|---|---:|---:|
| Known inventories | All | −0.00454 [−0.00626, −0.00293] | −0.000 [−0.008, +0.007] |
| Known inventories | Finite | −0.00095 [−0.00222, +0.00029] | −0.008 [−0.016, +0.001] |
| Seed 4 | All | +0.00018 [−0.00198, +0.00231] | −0.010 [−0.019, −0.002] |
| Seed 4 | Finite | +0.00105 [−0.00092, +0.00302] | −0.020 [−0.035, −0.006] |

A constant probability fixed at the training-plus-validation event rate (6.20%) gives overall Brier scores of 0.05489 on the known networks and 0.05196 on seed 4. Both twins improve on this baseline in both cohorts.

Within the finite-delay test rows, the learned probability had a median of 7.2% on violations and 1.5% on compliant observations in the known inventories. On the new inventory the medians were 7.2% and 1.3%. The ROC curves preserve the full trade-off between detections and false alarms. Choosing an operational alarm threshold would require an agreed cost for each. [Risk metrics](etapa8-risk.csv)

![ROC curves for both twins on known and new inventories in the test period, covering all observations and the finite-delay subset](etapa8-roc.png)

## Paired delay errors

These means use observed finite p90 without loss and finite point predictions from both twins. The interval is for learned MAE minus analytic MAE, with the same hourly bootstrap as above.

| Period | Cohort | Finite pairs | Analytic MAE (ms) | Learned MAE (ms) | Difference (ms) | 95% interval (ms) |
|---|---|---:|---:|---:|---:|---:|
| Test | Known inventories | 10,261 | 4.074 | 4.010 | −0.064 | [−0.082, −0.048] |
| Test | Seed 4 | 3,572 | 4.454 | 4.532 | +0.079 | [+0.050, +0.107] |
| Stress | Known inventories | 12,582 | 3.725 | 3.676 | −0.048 | [−0.058, −0.038] |
| Stress | Seed 4 | 4,431 | 4.413 | 4.488 | +0.074 | [+0.046, +0.102] |

On the known inventories, most of the learned twin's MAE gain is in eMBB (2.489 against 2.399 ms) and URLLC (0.512 against 0.436 ms). On mMTC they are practically equal (14.92 against 14.93 ms). The analytic twin's median signed error is −0.30 ms, so it tends to underpredict. The learned twin's median signed error is +0.01 ms. [Paired delay and point-flag metrics by service type and load](etapa8-comparison.csv) · [Bootstrap estimates](etapa8-mae-intervals.csv)

### Point-based SLA flag

The counts below do not threshold the probabilities used for ROC AUC. They come from each twin's point decision: a violation is flagged when the twin predicts loss, predicts saturation, or predicts a finite p90 above the SLA. In the test, the analytic twin missed 577 of the 607 violations on the known inventories, with 9 false alarms. The learned twin missed 554, with 21 false alarms. On seed 4, the analytic twin missed 131 of 203, with 9 false alarms, and the learned twin missed 122, with 25. Both twins miss most violations with this rule. The probability output keeps every threshold available. An operator configuring alarms should choose a threshold on that output, with an agreed cost for misses and false alarms, and not rely on the point flag.

## Transfer to four additional inventories

We evaluated seeds 5–8 in the test hours (2–15 December), with the saved Stage 8 model and the same calibration. The stress period was not evaluated for these seeds. Before scoring the extension, the saved model's predictions were checked against the recorded output fields on all original test rows and matched exactly. Seed 4 was analysed before the extension was planned and is reported separately. For the new cohort, metrics were calculated within each seed and then averaged with weight ¼. Counts in the mean row are totals.

| Inventory | Violations / observations | Brier analytic | Brier learned | ROC AUC analytic | ROC AUC learned | Δ AUC [95% interval] |
|---|---:|---:|---:|---:|---:|---:|
| 5 | 466 / 3,360 | 0.06525 | 0.06595 | 0.900 | 0.885 | [−0.023, −0.008] |
| 6 | 87 / 3,024 | 0.02682 | 0.02760 | 0.790 | 0.768 | [−0.035, −0.008] |
| 7 | 234 / 4,032 | 0.04373 | 0.04020 | 0.866 | 0.863 | [−0.017, +0.011] |
| 8 | 118 / 3,696 | 0.02866 | 0.02785 | 0.808 | 0.803 | [−0.023, +0.010] |
| Equal-weight mean | 905 / 14,112 | 0.04111 | 0.04040 | 0.841 | 0.830 | [−0.018, −0.005] |

Over all observations, the mean Brier difference was −0.00071 [−0.00190, +0.00045]. On the 13,811 finite-delay observations (604 violations), the mean AUC difference was −0.021 [−0.029, −0.014] and the mean Brier difference was −0.00086 [−0.00191, +0.00017]. Each bootstrap draw used the same sampled hours for all four seeds before averaging their metric differences. All 10,000 draws had defined AUC for each seed and population. [Per-inventory risk scores and paired intervals](etapa8-inventory-risk.csv)

Considering all observations, the AUC interval excluded zero in seeds 5 and 6 and included zero in seeds 7 and 8. Across the four seeds there were 292 saturations and 9 total losses.

For the 13,705 paired finite delay forecasts, equal-weight mean MAE was 4.901 ms for the analytic twin and 4.887 ms for the learned twin. The interval of the paired difference was [−0.035, +0.005] ms. With the point-based rule, the analytic twin missed 624 of 905 violations, with 37 false alarms. The learned twin missed 705, with 40 false alarms. Most of the gap comes from seed 5, where the learned twin missed 298 and the analytic twin 229. [Per-inventory delay errors and SLA counts](etapa8-inventory-delay.csv)

The ranking advantage of the analytic twin observed on seed 4 also appears in the mean of four further simulated networks. This experiment varies the inventory and its hidden parameters together, so it cannot identify memorisation as the cause. All five unseen networks share the same 336 traffic hours.

## Change from the one-week version

| Comparison | One week (`6b4fa12`) | Month |
|---|---|---|
| Known, Δ Brier, all | −0.00453 [−0.01006, −0.00003] | −0.00454 [−0.00626, −0.00293] |
| Known, Δ AUC, all | +0.009 [−0.012, +0.028] | −0.000 [−0.008, +0.007] |
| Known, Δ MAE (ms) | −0.080 [−0.213, +0.003] | −0.064 [−0.082, −0.048] |
| Seed 4, Δ AUC, all | −0.045 [−0.089, −0.010] | −0.010 [−0.019, −0.002] |
| Seeds 5–8 mean, Δ AUC, all | −0.031 [−0.052, −0.014] | −0.011 [−0.018, −0.005] |

Of the known-inventory differences, only the MAE interval newly excludes zero. The Brier interval already excluded zero by a small margin. The AUC difference remains inconclusive. The disadvantage of the learned twin on unseen networks is smaller with three weeks of training data, but it persists.

## Reproduction

From the repository root with processed Milan and UdG files available, run

```bash
uv run python scripts/stage8_report.py
```

The command writes telemetry, paired test and stress predictions, the fitted model, delay summaries, bootstrap intervals, risk metrics, ROC coordinates and the plot to `data/processed/stage8-revised/`. It took about 14 minutes with four workers. Use `--reuse-telemetry` to fit and score from the saved telemetry. An independent rerun of training and evaluation from the saved telemetry reproduced the selected depths, the test and stress predictions and the seed 5–8 results. [Evaluation script](../scripts/stage8_report.py) · [Learned predictor](../src/slicesel/twin/learned.py)

To reproduce the inventory extension after generating the reference model, run

```bash
uv run python scripts/stage8_inventories.py
```

The extension writes its telemetry, paired test predictions and the two inventory summary tables to `data/processed/stage8-inventories/`. Use `--reuse-telemetry` to rescore those rows with the saved model. [Inventory evaluation script](../scripts/stage8_inventories.py)
