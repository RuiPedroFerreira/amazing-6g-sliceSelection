"""Measure the effect of training inventory diversity on held-out simulated networks."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from slicesel.datasets import data_dir
from slicesel.twin.learned import LearnedTwin
from stage8_inventories import bootstrap_differences, check_hours
from stage8_report import END, LAG, TEST, TRAIN, split_at, telemetry

TRAIN_SIZES = (3, 6, 8)
TEST_SEEDS = (9, 10, 11, 12, 13)
MATCH_SEEDS = (19, 29, 39)
# Depths selected on validation by stage8_report.py (delay by MAE, risk by Brier); no new selection here.
DELAY_DEPTH, RISK_DEPTH = 1, 1
KEY = ["time", "seed", "service"]


def generate(seed):
    if seed in TEST_SEEDS:
        return telemetry(seed, start=TEST, end=END)
    return telemetry(seed, start=TRAIN, end=TEST)


def generate_history(output, jobs):
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        frame = pd.concat(pool.map(generate, (*range(1, 9), *TEST_SEEDS)), ignore_index=True)
    frame.to_csv(output / "telemetry.csv.gz", index=False)
    return frame


def split_history(history):
    times = pd.to_datetime(history.time, utc=True)
    if not (times - pd.to_datetime(history.feature_time, utc=True)).eq(LAG).all():
        raise ValueError("Features must precede observations by ten minutes")
    if history.duplicated(KEY).any() or not history.split.eq(times.map(split_at)).all():
        raise ValueError("Repeated observations or incorrect temporal split")
    fit = history.loc[times < TEST]
    test = history.loc[times >= TEST]
    if set(fit.seed) != set(range(1, 9)):
        raise ValueError("Only inventories 1 through 8 may appear in fitting")
    fit_hours = pd.date_range(TRAIN, TEST, freq="h", inclusive="left").tz_convert("UTC")
    if not times.loc[fit.index].isin(fit_hours).all() or not fit.groupby(["seed", "service"]).size().eq(len(fit_hours)).all():
        raise ValueError("Incomplete fitting hours")
    check_hours(test, TEST_SEEDS)
    # Replicate the reference fit order (training rows, then validation rows).
    return pd.concat([fit[fit.split == s] for s in ("train", "validation")]), test.copy()


def training_sets(fit):
    strata = ["time", "slice_type"]
    baseline = fit[fit.seed <= 3]
    quotas = baseline.groupby(strata).size()
    for size in TRAIN_SIZES:
        eligible = fit[fit.seed <= size]
        yield f"full_{size}", eligible
        if size == 3:
            continue
        for draw in MATCH_SEEDS:
            shuffled = eligible.sample(frac=1, random_state=draw)
            available = shuffled.set_index(strata).index.map(quotas).fillna(0)
            take = shuffled.groupby(strata).cumcount().to_numpy() < available.to_numpy()
            selected = eligible.loc[eligible.index.isin(shuffled.index[take])]
            yield f"matched_{size}_{draw}", selected


def make_predictions(fit, test, output):
    predictions, selections = {}, []
    for arm, training in training_sets(fit):
        selections.append(training[KEY + ["split", "slice_type"]].assign(arm=arm))
        model = LearnedTwin.fit(training, depth=DELAY_DEPTH, risk_depth=RISK_DEPTH)
        predictions[arm] = model.predict_rows(test, test.target_ms)
    pd.concat(selections).to_csv(output / "fit-rows.csv.gz", index=False)
    paired = test[KEY + ["outcome", "true_violation", "true_p90", "analytic_risk", "analytic_p90"]].copy()
    for arm, pred in predictions.items():
        paired[arm + "_risk"] = pred.learned_risk
        paired[arm + "_p90"] = pred.learned_p90
    paired.to_csv(output / "test-pairs.csv.gz", index=False)
    return paired, list(predictions)


def score(paired, arms):
    hours = pd.Index(sorted(paired.time.unique()))
    weights = np.random.default_rng(8).multinomial(len(hours), np.full(len(hours), 1 / len(hours)), 10000)
    engines = ["analytic", *arms]
    common = paired.outcome.eq("finite") & np.isfinite(paired[[e + "_p90" for e in engines]]).all(axis=1)
    results, estimates, draws, counts = [], {}, {}, {}

    def record(seed, population, metric, engine, value, samples, n, events):
        key = (seed, population, metric)
        estimates[(*key, engine)] = value
        draws[(*key, engine)] = samples
        counts[key] = (n, events)

    for seed, group in paired.groupby("seed"):
        for population, rows in (("all", group), ("finite", group[group.outcome == "finite"])):
            y = rows.true_violation
            for engine in engines:
                risk = rows[engine + "_risk"]
                # Shared draws against the analytic reference also give paired
                # differences between any two training arms by subtraction.
                boot = bootstrap_differences(rows.assign(learned_risk=risk), hours, weights)
                auc = roc_auc_score(y, risk) if y.nunique() == 2 else np.nan
                record(seed, population, "auc", engine, auc, boot[:, 1], len(y), int(y.sum()))
                record(seed, population, "brier", engine, ((risk - y)**2).mean(), boot[:, 0], len(y), int(y.sum()))
        rows = group.loc[common.loc[group.index]]
        for engine in engines:
            err = (rows[engine + "_p90"] - rows.true_p90).abs()
            delta = err - (rows.analytic_p90 - rows.true_p90).abs()
            per_hour = delta.groupby(rows.time).agg(["sum", "count"]).reindex(hours, fill_value=0)
            n = weights @ per_hour["count"]
            boot = np.divide(weights @ per_hour["sum"], n, where=n > 0, out=np.full(len(weights), np.nan))
            record(seed, "common_finite", "mae_ms", engine, err.mean(), boot, len(rows), int(rows.true_violation.sum()))

    for population, metric in dict.fromkeys((p, m) for _, p, m in counts):
        for engine in engines:
            keys = [(s, population, metric, engine) for s in TEST_SEEDS]
            num, events = np.sum([counts[k[:3]] for k in keys], axis=0)
            record("mean", population, metric, engine, np.mean([estimates[k] for k in keys]),
                   np.mean([draws[k] for k in keys], axis=0), num, events)
    for (seed, pop, metric, engine), value in estimates.items():
        key = (seed, pop, metric)
        n, events = counts[key]
        row = dict(seed=seed, population=pop, metric=metric, model=engine, n=n, violations=events, value=value)
        refs = ["analytic", "full_3"]
        if engine in ("full_6", "full_8"):
            refs.append(f"matched_{engine.split('_')[1]}_{MATCH_SEEDS[0]}")
        if engine == "full_8":
            refs.append("full_6")
        if engine.startswith("matched_8_"):
            refs.append(engine.replace("matched_8_", "matched_6_"))
        for ref in refs:
            contrast = draws[(*key, engine)] - draws[(*key, ref)]
            valid = contrast[np.isfinite(contrast)]
            lo, hi = np.quantile(valid, [.025, .975]) if len(valid) else (np.nan, np.nan)
            row.update({f"delta_{ref}": value - estimates[(*key, ref)], f"lo_{ref}": lo,
                        f"hi_{ref}": hi, f"valid_{ref}": len(valid)})
        results.append(row)
    return pd.DataFrame(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=data_dir() / "processed/stage9-diversity")
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--reuse-telemetry", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.reuse_telemetry:
        history = pd.read_csv(args.output / "telemetry.csv.gz")
    else:
        history = generate_history(args.output, args.jobs)
    fit, test = split_history(history)
    paired, arms = make_predictions(fit, test, args.output)
    results = score(paired, arms)
    results.to_csv(args.output / "metrics.csv", index=False)
    print(results[(results.seed == "mean") & (results.population == "all")].to_string(index=False))
