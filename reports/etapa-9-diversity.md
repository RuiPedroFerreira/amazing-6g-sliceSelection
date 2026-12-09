# Stage 9 sensitivity · Training inventory diversity

With 2,232 fitting observations per model, training on more simulated inventories did not improve risk predictions on five unseen networks. The primary six-inventory sample changed mean ROC AUC from 0.886 to 0.888 relative to three inventories, a paired difference of +0.0022 [95% interval −0.0111, +0.0146]. Of the six equal-volume samples (draws 19, 29 and 39 with six and eight inventories), none had an AUC gain whose interval excluded zero, and three had losses whose interval excluded zero (−0.0221, −0.0233 and −0.0192). Eight inventories fell below six in the primary draw, by −0.0255 [−0.0479, −0.0057]. The experiment provides no evidence that training diversity helps, and no basis for changing the operational predictor.

**Revision of 9 December 2026.** The previous version, built before the hidden truth parameters were given their own random stream (see the Stage 8 report), reported a gain of +0.0156 [+0.0070, +0.0268] for the primary six-inventory sample. With independent hidden parameters that gain disappears and the sign of most contrasts reverses. The earlier apparent effect was therefore not robust to the simulated network parameters. The Stage 8 validation now selects depth 1 for the delay regressor, so the delay models here also use depth 1; the risk models used depth 1 in both versions.

## Experiment design

The question is whether training on more simulated inventories improves risk predictions on unseen networks when the number of training observations is held fixed. Seeds 1–3, 1–6 and 1–8 define nested training sets. Seeds 9–13 were specified before evaluation and reserved exclusively for testing. All arms use the Stage 8 simulated telemetry generator, calibration on 4 November 2013, ten-minute feature lag and identical calendar hours in Europe/Rome. Each model fits observations from 5–7 November and forecasts 8–10 November. The tree depths (1 for delay and outcome, 1 for risk), 80 trees and estimator random state come from the Stage 8 validation. This sensitivity makes no further hyperparameter selections.

The full-history arms use every fitting row from their assigned inventories. Each matched arm samples without replacement from the corresponding full history, preserving the three-inventory reference count in **every hour and service type**. Selection uses only the row keys, type and prespecified random draw. Draw 19 is the primary comparison. Draws 29 and 39 test sensitivity to which rows were selected. The three-inventory full history is also the matched baseline. At equal volume, a model sees more distinct services and fewer observations per service as the inventory count increases.

Scores are computed separately on each test inventory. The reported mean gives each of the five networks equal weight. Brier and ROC AUC use all service-hours, and a second evaluation uses observed finite delays without loss. Delay MAE uses a single intersection of finite observed delays without loss and finite point predictions across all evaluated models. Every contrast uses 10,000 paired bootstrap draws of whole test hours with replacement (seed 8). Each draw is shared by every model and network. AUC draws without both observed classes in any network are excluded from the mean interval. The CSV records each valid draw count. The intervals condition on the inventories, fitted models and selected rows. They do not quantify uncertainty across new weeks or randomly selected training networks.

## Results on test inventories 9–13

The test covered 47 services over 72 hours. Of 3,384 observations, 345 violated the SLA: 236 saturations and 109 finite delays, with zero observed total losses. The finite-delay risk analysis uses all 3,148 observed finite delays. The MAE comparison uses 3,120 rows with finite predictions from every model. All 10,000 hourly draws yielded a defined mean AUC on both populations.

| Predictor | Fitting rows | Distinct fitting services | AUC all ↑ | Brier all ↓ | AUC finite ↑ | Brier finite ↓ | MAE (ms) ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Analytic | — | — | 0.8933 | 0.03874 | 0.8003 | 0.03664 | 7.146 |
| Three inventories | 2,232 | 31 | 0.8855 | 0.03764 | 0.7667 | 0.03625 | 7.131 |
| Six, matched | 2,232 | 61 | 0.8877 | 0.03676 | 0.7788 | 0.03701 | 7.147 |
| Six, full | 4,392 | 61 | 0.8827 | 0.03705 | 0.7660 | 0.03685 | 7.129 |
| Eight, matched | 2,232 | 84 | 0.8622 | 0.04243 | 0.7438 | 0.03792 | 7.187 |
| Eight, full | 6,048 | 84 | 0.8741 | 0.03789 | 0.7543 | 0.03706 | 7.127 |

**Diversity at equal volume.** The primary six-inventory fit raised all-event AUC in three of the five test inventories. Relative to three inventories, the mean finite-delay AUC changed by +0.0121 [−0.0059, +0.0302], overall Brier by −0.00089 [−0.00174, +0.00007] and MAE by +0.016 ms [−0.009, +0.040]. For eight versus three inventories, the primary all-event AUC difference was −0.0233 [−0.0484, −0.0016]. These intervals condition on the primary sample.

**More rows from the same networks.** Full history versus the primary matched sample changed all-event AUC by −0.0050 [−0.0121, +0.0011] with six inventories and +0.0119 [−0.0044, +0.0284] with eight. With eight inventories, full history reduced MAE by 0.0605 ms [difference −0.0917, −0.0298]. Across full histories, eight versus six slightly increased overall Brier, by +0.00084 [+0.00024, +0.00146].

**Sensitivity to the selected rows.** For draws 19, 29 and 39 the six-inventory all-event AUCs were 0.8877, 0.8782 and 0.8634, against the three-inventory value of 0.8855. With eight inventories they were 0.8622, 0.8825 and 0.8663. The primary eight-inventory draw also had the highest Brier score, 0.04243; its mean risk on observed saturations ranged from 0.65 to 0.96 across the test seeds with saturations. The three draws describe variation under this sampling rule.

**Operational interpretation.** The six-inventory full-history model had lower overall Brier than the analytic predictor (difference −0.00169 [−0.00350, −0.00000], an interval that only just excludes zero). Its overall AUC difference of −0.0106 [−0.0249, +0.0032] includes zero. The analytic predictor had the highest observed AUC of all models on all rows and on finite-delay rows. For the primary matched six-inventory model the finite-delay difference from analytic was −0.0215 [−0.0387, −0.0034]. The five test networks and the three nested training sets share one week of traffic. Their results describe one choice of training inventories for each size. They do not establish memorisation or an optimal number of inventories.

## Reproduction

Run from the repository root with the processed Milan and UdG data available.

```bash
uv run python scripts/stage9_diversity.py
```

The command writes telemetry, the row keys selected for every fit, paired test predictions, and metrics to `data/processed/stage9-diversity/`. Pass `--reuse-telemetry` to refit and score the saved telemetry. The three-inventory history matched the Stage 8 fitting data exactly, and its risk and p90 predictions on seeds 9–13 matched those from the saved Stage 8 model. A separate generation and refit reproduced the telemetry, training memberships, paired predictions and metrics. All per-network point scores and denominators were also checked independently against scikit-learn. In the metrics CSV, each delta subtracts the named reference from the row model, and each interval uses the same paired draws. [Metrics by model and test seed](etapa9-diversity.csv) · [Evaluation script](../scripts/stage9_diversity.py)
