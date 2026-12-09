# Stage 9 sensitivity · Training inventory diversity

With 20,832 fitting observations per model, training on more simulated inventories lowered the Brier score on five unseen networks but did not consistently improve the ranking of violations. All six equal-volume samples (draws 19, 29 and 39 with six and eight inventories) had a lower mean Brier score than three inventories, with intervals excluding zero (from −0.0009 to −0.0016). For ROC AUC, the primary six-inventory sample changed the mean from 0.824 to 0.827, a paired difference of +0.0028 [95% interval −0.0034, +0.0090]. Across the six samples, two eight-inventory draws gained AUC with intervals excluding zero (+0.0118 and +0.0057) and one six-inventory draw lost AUC (−0.0065). The analytic predictor kept the highest AUC of all models, and every learned model's AUC difference from it excluded zero. The experiment gives no basis for changing the operational predictor.

**Revision of 9 December 2026 (month of data).** The experiment now uses the Stage 8 month split: fitting on 4 November – 1 December (Stage 8 training and validation) and testing on 2–15 December. The tree depths follow the monthly Stage 8 validation: 2 for the delay regressor and its outcome classifier, 1 for the risk model. The previous version, kept at `6b4fa12`, fitted on 5–7 November and tested on 8–10 November with depths (1, 1). It found no AUC or Brier gain from diversity: the primary six-inventory AUC difference was +0.0022 [−0.0111, +0.0146], and three of the six samples lost AUC with intervals excluding zero. With 9.3 times more fitting rows per model and 4.7 times more test hours, the Brier score now favours more inventories in every sample, and the AUC effect remains mixed. The ranking gap between the analytic and the learned predictors is now clearer: every learned model's interval excludes zero, where in the weekly version most included it.

## Experiment design

The question is whether training on more simulated inventories improves risk predictions on unseen networks when the number of training observations is held fixed. Seeds 1–3, 1–6 and 1–8 define nested training sets. Seeds 9–13 were specified before evaluation and reserved exclusively for testing. All arms use the Stage 8 simulated telemetry generator, calibration on 4–24 November 2013, the ten-minute feature lag and identical calendar hours in Europe/Rome. Each model fits observations from 4 November to 1 December and forecasts 2–15 December. The tree depths (2 for delay and outcome, 1 for risk), 80 trees and the estimator random state come from the Stage 8 validation. This sensitivity makes no further hyperparameter selections. A test checks that the three-inventory reference fitted here reproduces the saved Stage 8 model's predictions exactly.

The full-history arms use every fitting row from their assigned inventories. Each matched arm samples without replacement from the corresponding full history, preserving the three-inventory reference count in **every hour and service type**. Selection uses only the row keys, type and prespecified random draw. Draw 19 is the primary comparison. Draws 29 and 39 test sensitivity to which rows were selected. The three-inventory full history is also the matched baseline. At equal volume, a model sees more distinct services and fewer observations per service as the inventory count increases.

Scores are computed separately on each test inventory. The reported mean gives each of the five networks equal weight. Brier and ROC AUC use all service-hours, and a second evaluation uses observed finite delays without loss. Delay MAE uses a single intersection of finite observed delays without loss and finite point predictions across all evaluated models. Every contrast uses 10,000 paired bootstrap draws of whole test hours with replacement (seed 8). Each draw is shared by every model and network. AUC draws without both observed classes in any network are excluded from the mean interval. The CSV records each valid draw count. The intervals condition on the inventories, fitted models and selected rows. They do not quantify uncertainty across new weeks or randomly selected training networks.

## Results on test inventories 9–13

The test covered 47 services over 336 hours. Of 15,792 observations, 1,016 violated the SLA: 477 saturations, 6 total losses and 533 finite delays above the target. The finite-delay risk analysis uses all 15,309 observed finite delays. The MAE comparison uses 12,326 rows with finite predictions from every model. All 10,000 hourly draws yielded a defined mean AUC on both populations.

| Predictor | Fitting rows | Distinct fitting services | AUC all ↑ | Brier all ↓ | AUC finite ↑ | Brier finite ↓ | MAE (ms) ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Analytic | — | — | 0.8486 | 0.04070 | 0.7892 | 0.03427 | 7.349 |
| Three inventories | 20,832 | 31 | 0.8241 | 0.03950 | 0.7474 | 0.03452 | 7.338 |
| Six, matched | 20,832 | 61 | 0.8269 | 0.03791 | 0.7498 | 0.03492 | 7.338 |
| Six, full | 40,992 | 61 | 0.8266 | 0.03811 | 0.7502 | 0.03474 | 7.338 |
| Eight, matched | 20,832 | 84 | 0.8236 | 0.03835 | 0.7475 | 0.03444 | 7.356 |
| Eight, full | 56,448 | 84 | 0.8352 | 0.03825 | 0.7621 | 0.03469 | 7.335 |

The matched rows are the primary draw (19).

**Diversity at equal volume.** Relative to three inventories, the primary six-inventory fit changed the mean all-event AUC by +0.0028 [−0.0034, +0.0090], the finite-delay AUC by +0.0024 [−0.0047, +0.0097], the overall Brier score by −0.00160 [−0.00229, −0.00088] and the MAE by −0.000 ms [−0.012, +0.012]. For eight versus three inventories, the primary all-event AUC difference was −0.0006 [−0.0059, +0.0049] and the Brier difference −0.00116 [−0.00175, −0.00055]. On finite-delay rows, the Brier differences of the matched samples were small and mostly included zero.

**More rows from the same networks.** Full history versus the primary matched sample changed the all-event AUC by −0.0003 [−0.0056, +0.0048] with six inventories and +0.0117 [+0.0067, +0.0167] with eight. Full history did not change the overall Brier score: +0.00020 [−0.00001, +0.00041] with six inventories and −0.00010 [−0.00029, +0.00008] with eight. Relative to three inventories, the eight-inventory full history gained AUC, +0.0111 [+0.0067, +0.0157].

**Sensitivity to the selected rows.** For draws 19, 29 and 39, the six-inventory all-event AUCs were 0.8269, 0.8176 and 0.8216, against the three-inventory value of 0.8241. With eight inventories they were 0.8236, 0.8359 and 0.8298. The Brier scores of the six matched samples ranged from 0.03791 to 0.03861, all below the three-inventory value of 0.03950. The three draws describe variation under this sampling rule.

**Operational interpretation.** The analytic predictor had the highest AUC on all rows and on finite-delay rows. Every learned model's difference from it excluded zero: from −0.0127 (eight inventories, draw 29) to −0.0310 (six inventories, draw 29) on all rows. On Brier score, every model trained on six or eight inventories beat the analytic predictor, with intervals excluding zero (for example, six-inventory full history −0.00259 [−0.00367, −0.00155]). The three-inventory model's difference was −0.00119 [−0.00249, +0.00003]. The learned models are better calibrated on average, and the analytic predictor ranks violations better. The five test networks and the three nested training sets share one month of traffic. Their results describe one choice of training inventories for each size. They do not establish memorisation or an optimal number of inventories.

## Reproduction

Run from the repository root with the processed Milan and UdG data available.

```bash
uv run python scripts/stage9_diversity.py
```

The command writes telemetry, the row keys selected for every fit, paired test predictions and metrics to `data/processed/stage9-diversity/`. It took about 10 minutes with 13 workers. Pass `--reuse-telemetry` to refit and score the saved telemetry. In the metrics CSV, each delta subtracts the named reference from the row model, and each interval uses the same paired draws. [Metrics by model and test seed](etapa9-diversity.csv) · [Evaluation script](../scripts/stage9_diversity.py)
