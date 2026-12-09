# Stage 9 sensitivity · Training inventory diversity

With 2,232 fitting observations per model, expanding from three to six inventories increased mean ROC AUC from 0.882 to 0.897 on five unseen networks. The paired difference was +0.0156 [95% interval +0.0070, +0.0268]. Adding two more inventories gave an AUC of 0.897, with a six-to-eight difference of −0.0008 [−0.0177, +0.0169]. The result suggests a small contribution from training diversity for these networks, but it is sensitive to which rows are sampled. Of the six equal-volume samples (draws 19, 29 and 39 with six and eight inventories), only the primary six-inventory draw has a 95% interval for the AUC gain over three inventories that excludes zero. The other gains range from −0.0007 to +0.0129, and eight inventories never improve on six. It provides no basis for changing the operational predictor.

## Experiment design

The question is whether training on more simulated inventories improves risk predictions on unseen networks when the number of training observations is held fixed. Seeds 1–3, 1–6 and 1–8 define nested training sets. Seeds 9–13 were specified before evaluation and reserved exclusively for testing. All arms use the Stage 8 simulated telemetry generator, calibration on 4 November 2013, ten-minute feature lag and identical calendar hours in Europe/Rome. Each model fits observations from 5–7 November and forecasts 8–10 November. The tree depths (2 for delay and outcome, 1 for risk), 80 trees and estimator random state come from Stage 8. This sensitivity makes no further hyperparameter selections.

The full-history arms use every fitting row from their assigned inventories. Each matched arm samples without replacement from the corresponding full history, preserving the three-inventory reference count in **every hour and service type**. Selection uses only the row keys, type and prespecified random draw. Draw 19 is the primary comparison. Draws 29 and 39 test sensitivity to which rows were selected. The three-inventory full history is also the matched baseline. At equal volume, a model sees more distinct services and fewer observations per service as the inventory count increases.

Scores are computed separately on each test inventory. The reported mean gives each of the five networks equal weight. Brier and ROC AUC use all service-hours, and a second evaluation uses observed finite delays without loss. Delay MAE uses a single intersection of finite observed delays without loss and finite point predictions across all evaluated models. Every contrast uses 10,000 paired bootstrap draws of whole test hours with replacement (seed 8). Each draw is shared by every model and network. AUC draws without both observed classes in any network are excluded from the mean interval. The CSV records each valid draw count. The intervals condition on the inventories, fitted models and selected rows. They do not quantify uncertainty across new weeks or randomly selected training networks.

## Results on test inventories 9–13

The test covered 47 services over 72 hours. Of 3,384 observations, 358 violated the SLA: 245 saturations and 113 finite delays, with zero observed total losses. The finite-delay risk analysis uses all 3,139 observed finite delays. The MAE comparison uses 3,080 rows with finite predictions from every model. All 10,000 hourly draws yielded a defined mean AUC on both populations.

| Predictor | Fitting rows | Distinct fitting services | AUC all ↑ | Brier all ↓ | AUC finite ↑ | Brier finite ↓ | MAE (ms) ↓ |
|---|---:|---:|---:|---:|---:|---:|---:|
| Analytic | — | — | 0.8830 | 0.03968 | 0.8001 | 0.03499 | 7.145 |
| Three inventories | 2,232 | 31 | 0.8818 | 0.03732 | 0.7469 | 0.03504 | 7.217 |
| Six, matched | 2,232 | 61 | 0.8974 | 0.03654 | 0.7757 | 0.03568 | 7.157 |
| Six, full | 4,392 | 61 | 0.8963 | 0.03675 | 0.7761 | 0.03535 | 7.125 |
| Eight, matched | 2,232 | 84 | 0.8966 | 0.03753 | 0.7778 | 0.03577 | 7.206 |
| Eight, full | 6,048 | 84 | 0.8943 | 0.03763 | 0.7731 | 0.03594 | 7.142 |

**Diversity at equal volume.** The primary six-inventory fit raised all-event AUC in four of the five test inventories. The mean finite-delay AUC also improved over three inventories, by +0.0288 [+0.0131, +0.0464]. The change in overall Brier was −0.00078 [−0.00210, +0.00046]. MAE decreased by 0.060 ms [difference −0.122, −0.002]. For eight versus three inventories, the primary all-event AUC difference was +0.0148 [−0.0072, +0.0400]. These intervals condition on the primary sample.

**More rows from the same networks.** Full history versus the primary matched sample changed all-event AUC by −0.0011 [−0.0076, +0.0053] with six inventories and −0.0023 [−0.0165, +0.0113] with eight. With eight inventories, full history reduced MAE by 0.0650 ms [difference −0.1076, −0.0225]. Across full histories, eight versus six slightly increased overall Brier, by +0.00089 [+0.00021, +0.00167].

**Sensitivity to the selected rows.** For draws 19, 29 and 39 the six-inventory all-event AUCs were 0.8974, 0.8909 and 0.8886, all above the three-inventory value of 0.8818. With eight inventories they were 0.8966, 0.8947 and 0.8811. The last draw also had a higher Brier score of 0.05054. On test seeds 10, 12 and 13 its mean risk on observed saturations fell to 0.53–0.59, compared with 0.83–0.86 under the primary draw. The three draws describe variation under this sampling rule.

**Operational interpretation.** The six-inventory full-history model had lower overall Brier than the analytic predictor (difference −0.00293 [−0.00561, −0.00044]). Its overall AUC difference of +0.0133 [−0.0116, +0.0367] includes zero. On finite-delay rows the analytic predictor had the highest observed AUC of all models. For the primary matched six-inventory model the difference from analytic was −0.0244 [−0.0505, +0.0052]. The five test networks and the three nested training sets share one week of traffic. Their results describe one choice of training inventories for each size. They do not establish memorisation or an optimal number of inventories.

## Reproduction

Run from the repository root with the processed Milan and UdG data available.

```bash
uv run python scripts/stage9_diversity.py
```

The command writes telemetry, the row keys selected for every fit, paired test predictions, and metrics to `data/processed/stage9-diversity/`. Pass `--reuse-telemetry` to refit and score the saved telemetry. The three-inventory history matched the Stage 8 fitting data exactly, and its risk and p90 predictions on seeds 9–13 matched those from the saved Stage 8 model. A separate generation and refit reproduced the telemetry, training memberships, paired predictions and metrics. All per-network point scores and denominators were also checked independently against scikit-learn. In the metrics CSV, each delta subtracts the named reference from the row model, and each interval uses the same paired draws. [Metrics by model and test seed](etapa9-diversity.csv) · [Evaluation script](../scripts/stage9_diversity.py)
