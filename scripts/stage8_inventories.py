"""Evaluate the frozen Stage 8 predictors on four additional simulated inventories."""
import argparse
import pickle
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from slicesel.datasets import data_dir
from stage8_report import END, LAG, NEW_SEED, SEEDS, TEST, metrics, paired_finite, telemetry

ADDITIONAL = (5, 6, 7, 8)
RISK_METRICS = ("brier", "auc")


def bootstrap_differences(rows, hours, weights):
    """Use the same whole-hour multiplicities for both engines and every inventory."""
    hour = hours.get_indexer(rows.time)
    if (hour < 0).any():
        raise ValueError("Observation outside the test hours")
    n = len(hours)
    y = rows.true_violation.to_numpy(dtype=bool)
    analytic = rows.analytic_risk.to_numpy()
    learned = rows.learned_risk.to_numpy()

    def ratio(a, b):
        return np.divide(a, b, out=np.full(len(b), np.nan), where=b > 0)

    error_change = (learned - y) ** 2 - (analytic - y) ** 2
    totals = np.bincount(hour, weights=error_change, minlength=n)
    counts = np.bincount(hour, minlength=n)
    brier = ratio(weights @ totals, weights @ counts)

    # AUC is the fraction of positive-negative pairs ordered correctly, with
    # half credit for ties. Tabulating by the hours of both rows lets a draw
    # weight each pair exactly as if both sampled hours had been expanded.
    pos, neg = hour[y], hour[~y]
    hour_pair = (pos[:, None] * n + neg).ravel()
    def wins_by_hour(score):
        delta = score[y, None] - score[~y]
        credit = (delta > 0) + 0.5 * (delta == 0)
        return np.bincount(hour_pair, weights=credit.ravel(), minlength=n * n).reshape(n, n)

    change = wins_by_hour(learned) - wins_by_hour(analytic)
    wins = ((weights @ change) * weights).sum(axis=1)
    pairs = (weights @ np.bincount(pos, minlength=n)) * (weights @ np.bincount(neg, minlength=n))
    return np.column_stack((brier, ratio(wins, pairs)))


def interval_fields(samples):
    result = {}
    for i, metric in enumerate(RISK_METRICS):
        valid = samples[np.isfinite(samples[:, i]), i]
        bounds = np.quantile(valid, [.025, .975]) if len(valid) else (np.nan, np.nan)
        result.update({metric + "_lo": bounds[0], metric + "_hi": bounds[1],
                       metric + "_valid_draws": len(valid)})
    return result


def summarize(original, extra, fit_rate):
    hours = pd.Index(sorted(original.time.unique()))
    weights = np.random.default_rng(8).multinomial(len(hours), np.full(len(hours), 1 / len(hours)), 10000)
    held_out = pd.concat([original[original.seed == NEW_SEED], extra], ignore_index=True)
    groups = {"known": original[original.seed.isin(SEEDS)]}
    groups.update({str(seed): group for seed, group in held_out.groupby("seed")})
    results, delay, mae_draws = [], [], {}
    members = [str(seed) for seed in ADDITIONAL]
    for cohort, group in groups.items():
        finite = group.loc[paired_finite(group)]
        delta = (finite.learned_p90 - finite.true_p90).abs() - (finite.analytic_p90 - finite.true_p90).abs()
        totals = delta.groupby(finite.time).agg(["sum", "count"]).reindex(hours, fill_value=0)
        counts = weights @ totals["count"]
        mae_draws[cohort] = np.divide(weights @ totals["sum"], counts, where=counts > 0,
                                      out=np.full(len(weights), np.nan))
        lo, hi = np.nanquantile(mae_draws[cohort], [.025, .975])
        delay.extend(dict(cohort=cohort, delta_mae_lo=lo, delta_mae_hi=hi, **row) for row in metrics(group))
    mean_delay = pd.DataFrame(delay)
    lo, hi = np.nanquantile(np.mean([mae_draws[s] for s in members], axis=0), [.025, .975])
    for engine, rows in mean_delay[mean_delay.cohort.isin(members)].groupby("engine"):
        counts = rows[["n", "finite_pairs", "true_violations", "missed", "false_alarms", "losses", "saturation"]].sum()
        delay.append(dict(cohort="mean_5_8", engine=engine, mae_ms=rows.mae_ms.mean(),
                          delta_mae_lo=lo, delta_mae_hi=hi, **counts.to_dict()))
    for population in ("all", "finite"):
        by_group, draws = {}, {}
        for cohort, group in groups.items():
            sample = group if population == "all" else group[group.outcome == "finite"]
            y = sample.true_violation
            row = dict(cohort=cohort, population=population, n=len(y), violations=int(y.sum()),
                       baseline_brier=((fit_rate - y) ** 2).mean())
            for engine in ("analytic", "learned"):
                score = sample[engine + "_risk"]
                row[engine + "_brier"] = ((score - y) ** 2).mean()
                row[engine + "_auc"] = roc_auc_score(y, score) if y.nunique() == 2 else np.nan
            draws[cohort] = bootstrap_differences(sample, hours, weights)
            by_group[cohort] = row
            results.append({**row, **interval_fields(draws[cohort])})

        # Seed 4 informed the decision to run the extension. Keep 5–8 separate.
        means = dict(cohort="mean_5_8", population=population)
        for key in ("n", "violations"):
            means[key] = sum(by_group[s][key] for s in members)
        for key in ("baseline_brier", "analytic_brier", "learned_brier", "analytic_auc", "learned_auc"):
            means[key] = np.mean([by_group[s][key] for s in members])
        results.append({**means, **interval_fields(np.mean([draws[s] for s in members], axis=0))})
    return pd.DataFrame(results), pd.DataFrame(delay)


def check_hours(rows, seeds):
    if set(rows.seed) != set(seeds) or not rows.split.eq("test").all():
        raise ValueError("Expected the specified inventories and only test observations")
    if rows.duplicated(["time", "seed", "service"]).any():
        raise ValueError("Repeated service observation")
    times = pd.to_datetime(rows.time, utc=True)
    if not (times - pd.to_datetime(rows.feature_time, utc=True)).eq(LAG).all():
        raise ValueError("Unexpected feature time")
    hours = pd.date_range(TEST, END, freq="h", inclusive="left").tz_convert("UTC")
    if not times.isin(hours).all() or not rows.groupby(["seed", "service"]).size().eq(len(hours)).all():
        raise ValueError("Each inventory and service must cover every test hour")


def evaluate(reference, extra, output):
    original = pd.read_csv(reference / "test-pairs.csv.gz")
    original = original[original.split == "test"].reset_index(drop=True)  # stress is reported by stage8_report
    check_hours(original, (*SEEDS, NEW_SEED))
    check_hours(extra, ADDITIONAL)
    # This pickle is produced locally by stage8_report.py.
    with (reference / "learned-twin.pkl").open("rb") as f:
        model = pickle.load(f)
    reproduced = model.predict_rows(original, original.target_ms)
    pd.testing.assert_frame_equal(reproduced, original[reproduced.columns], check_exact=True)
    extra = extra.join(model.predict_rows(extra, extra.target_ms))
    extra.to_csv(output / "test-pairs.csv.gz", index=False)
    history = pd.read_csv(reference / "telemetry.csv.gz", usecols=["seed", "split", "true_violation"])
    fit = history[history.split.isin(["train", "validation"])]
    if set(fit.seed) != set(SEEDS):
        raise ValueError("Unexpected inventory in the reference fit")
    risk, delay = summarize(original, extra, fit.true_violation.mean())
    risk.to_csv(output / "inventory-risk.csv", index=False)
    delay.to_csv(output / "inventory-delay.csv", index=False)
    print(risk.to_string(index=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, default=data_dir() / "processed/stage8-revised")
    parser.add_argument("--output", type=Path, default=data_dir() / "processed/stage8-inventories")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--reuse-telemetry", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    source = args.output / "telemetry.csv.gz"
    if args.reuse_telemetry:
        frame = pd.read_csv(source)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            frame = pd.concat(pool.map(partial(telemetry, end=END), ADDITIONAL), ignore_index=True)
        frame.to_csv(source, index=False)
    evaluate(args.reference, frame, args.output)
