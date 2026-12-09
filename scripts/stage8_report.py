"""Generate simulated telemetry, select the model on validation and compare twins on held-out time."""
import argparse
import pickle
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, roc_auc_score, roc_curve

from slicesel.datasets import data_dir
from slicesel.nest.schema import SliceType
from slicesel.twin import periods, scenarios
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.learned import FEATURES, LearnedTwin, features
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel

ZONE = periods.ZONE
# Calibration and training share 4-24 November (twin/periods.py): scale, activity
# baselines and load bands come only from those weeks. Stress is evaluated apart.
START = TRAIN = periods.CALIBRATION.start
VALID, TEST, END = periods.VALIDATION.start, periods.TEST.start, periods.TEST.end
STRESS_END = periods.STRESS.end
SPLITS = (("train", periods.CALIBRATION), ("validation", periods.VALIDATION),
          ("test", periods.TEST), ("stress", periods.STRESS))
EVALUATION = ("test", "stress")
LAG = pd.Timedelta(minutes=10)
SEEDS = (1, 2, 3)
NEW_SEED = 4
DEPTHS = (1, 2, 3)


def split_at(time):
    for name, period in SPLITS:
        if period.start <= time < period.end:
            return name
    raise ValueError(f"Outside the evaluation period: {time}")


def telemetry(seed, *, start=None, end=STRESS_END):
    milan, city = scenarios.load_processed()
    cutoffs = city[periods.CALIBRATION.mask(city.index)].quantile([1/3, 2/3]).to_numpy()
    shape = TransportShape.load(data_dir() / "processed/udg_transport.csv.gz")
    # One physical network per seed throughout. Only the calibration weeks set the
    # scale, the activity baselines and the load bands (scenarios uses periods.CALIBRATION).
    base = scenarios.generate_scenario(milan, "medium", seed, TRAIN - LAG, shape)
    analytic = AnalyticTwin(shape)
    truth = TruthModel(HiddenParams.draw(base.cells, seed), shape)
    background = milan.pivot(index="time", columns="cell_id", values="internet").reindex(columns=base.cells)
    background = (background.fillna(0.) * base.calibration.scale).clip(upper=1.)
    profiles = {}
    for host in base.slices:
        group = milan[milan.cell_id.isin(host.nest.area)].groupby("time")[scenarios.ACTIVITY_COLUMN[host.nest.slice_type]].sum()
        # Missing cell-time activity in the trace is zero.
        series = group.reindex(city.index, fill_value=0.)
        scale = series[periods.CALIBRATION.mask(series.index)].mean()
        profiles[host.slice_id] = series / scale if scale else series * 0.

    def snapshot(time, demand_time, level):
        hosts = tuple(h.model_copy(update={"profile": float(profiles[h.slice_id].at[demand_time])})
                      for h in base.slices)
        return base.model_copy(update={"time": time.to_pydatetime(), "slices": hosts,
                                       "background": background.loc[demand_time].to_dict(), "load_level": level})

    rows = []
    if start is None:
        start = TRAIN if seed in SEEDS else TEST
    for step, time in enumerate(pd.date_range(TRAIN, end, freq="h", inclusive="left")):
        if time < start:
            continue
        previous = time - LAG
        level = ("low", "medium", "high")[np.searchsorted(cutoffs, city.at[previous])]
        forecast = snapshot(time, previous, level)
        x = features(forecast)
        baseline = analytic.predict(forecast)
        observed = truth.observe(snapshot(time, time, level), np.random.default_rng([8, seed, step]))
        for host in forecast.slices:
            for service in host.services:
                name = service.service_id
                actual, prediction = observed[name], baseline[name]
                if np.isnan(actual.latency_p90_ms):
                    raise ValueError(f"Undefined p90 for {name} at {time}")
                outcome = "loss" if actual.lost else "saturation" if np.isinf(actual.latency_p90_ms) else "finite"
                rows.append(dict(time=time.isoformat(), feature_time=previous.isoformat(), split=split_at(time),
                                 seed=seed, service=name, slice_type=service.nest.slice_type.value, load=level,
                                 **x.loc[name].to_dict(), target_ms=service.nest.latency_ms, outcome=outcome,
                                 true_p90=actual.latency_p90_ms, true_violation=actual.violation,
                                 analytic_risk=prediction.p_violation, analytic_p90=prediction.latency_p90_ms,
                                 analytic_violation=prediction.violation))
    return pd.DataFrame(rows)


def select_model(train, validation):
    healthy = validation.outcome.eq("finite")
    delay_scores, risk_scores = {}, {}
    for depth in DEPTHS:
        model = LearnedTwin.fit(train, depth)
        conditional = model.delay.predict(validation.loc[healthy, FEATURES])
        delay_scores[depth] = float(np.mean(np.abs(conditional - validation.loc[healthy, "true_p90"])))
        probabilities = model.violation_probability(validation, validation.target_ms)
        risk_scores[depth] = brier_score_loss(validation.true_violation, probabilities, pos_label=True)
    depth = min(delay_scores, key=delay_scores.get)
    risk_depth = min(risk_scores, key=risk_scores.get)
    print("Validation MAE by depth:", delay_scores, "selected:", depth)
    print("Validation Brier score by depth:", risk_scores, "selected:", risk_depth)
    return LearnedTwin.fit(pd.concat([train, validation]), depth, risk_depth)


def paired_finite(rows):
    return rows.outcome.eq("finite") & np.isfinite(rows.analytic_p90) & np.isfinite(rows.learned_p90)


def mae_difference(rows):
    """Paired percentile bootstrap. Draw hours with replacement, retaining all services in each hour."""
    data = rows.loc[paired_finite(rows)]
    delta = (data.learned_p90 - data.true_p90).abs() - (data.analytic_p90 - data.true_p90).abs()
    hours = delta.groupby(data.time).agg(["sum", "count"]).reindex(rows.time.unique(), fill_value=0)
    if not hours["count"].sum():
        return (np.nan,) * 3
    draws = np.random.default_rng(8).integers(len(hours), size=(10000, len(hours)))
    counts = hours["count"].to_numpy()[draws].sum(axis=1)
    sums = hours["sum"].to_numpy()[draws].sum(axis=1)
    return delta.mean(), *np.quantile(sums[counts > 0] / counts[counts > 0], [.025, .975])


def risk_results(rows, cohort):
    summaries, curves = [], []
    for population, sample in (("all", rows), ("finite", rows[rows.outcome.eq("finite")])):
        y = sample.true_violation
        for engine in ("analytic", "learned"):
            p = sample[engine + "_risk"]
            key = dict(cohort=cohort, population=population, engine=engine)
            auc = np.nan
            if y.nunique() == 2:
                auc = roc_auc_score(y, p)
                fpr, tpr, cut = roc_curve(y, p)
                curves.extend(dict(**key, threshold=c, fpr=f, tpr=t)
                              for c, f, t in zip(cut, fpr, tpr, strict=True))
            summaries.append(dict(**key, n=len(y), violations=int(y.sum()), roc_auc=auc,
                                  brier=brier_score_loss(y, p, pos_label=True) if len(y) else np.nan))
    return summaries, curves


def plot_roc(curves, output):
    from matplotlib.figure import Figure

    fig = Figure(figsize=(8, 6), layout="constrained")
    axes = fig.subplots(2, 2, sharex=True, sharey=True)
    for row, cohort in enumerate(("known", "new")):
        for col, population in enumerate(("all", "finite")):
            ax = axes[row, col]
            ax.plot([0, 1], [0, 1], color="0.7", linestyle=":", linewidth=1)
            part = curves[(curves.cohort == cohort) & (curves.population == population)]
            for name, points in part.groupby("engine"):
                ax.plot(points.fpr, points.tpr, label=name.capitalize())
            ax.set_title(("Training inventories" if cohort == "known" else "New inventory")
                         + (" · all events" if population == "all" else " · finite delay"))
            if col == 0:
                ax.set_ylabel("True positive rate")
            if row == 1:
                ax.set_xlabel("False positive rate")
            ax.set(xlim=(0, 1), ylim=(0, 1.02))
    axes[0, 0].legend(loc="lower right")
    fig.savefig(output / "roc.png", dpi=150)


def metrics(rows):
    # Both twins get the same denominator, even when only one predicts infinite latency.
    finite = paired_finite(rows)
    result = []
    for engine in ("analytic", "learned"):
        errors = rows.loc[finite, engine + "_p90"] - rows.loc[finite, "true_p90"]
        truth, pred = rows.true_violation, rows[engine + "_violation"]
        result.append(dict(engine=engine, n=len(rows), finite_pairs=int(finite.sum()), mae_ms=errors.abs().mean(),
                           median_signed_ms=errors.median(), true_violations=int(truth.sum()),
                           missed=int((truth & ~pred).sum()), false_alarms=int((~truth & pred).sum()),
                           losses=int(rows.outcome.eq("loss").sum()), saturation=int(rows.outcome.eq("saturation").sum())))
    return result


def compare(history, output):
    if history.duplicated(["time", "seed", "service"]).any():
        raise ValueError("Duplicate service observation in an inventory at the same instant")
    times = pd.to_datetime(history.time, utc=True)
    if not (times - pd.to_datetime(history.feature_time, utc=True)).eq(LAG).all():
        raise ValueError("The demand estimate must come from the preceding ten-minute interval")
    if not history.split.eq(times.map(split_at)).all():
        raise ValueError("Every observation must belong to its predeclared time block")
    if "analytic_risk" not in history or set(history.seed) != {*SEEDS, NEW_SEED}:
        raise ValueError("Regenerate telemetry with analytic risk scores and the held-out inventory")
    if history.loc[history.seed.eq(NEW_SEED), "split"].isin(["train", "validation"]).any():
        raise ValueError("The held-out inventory may only appear at test or stress time")
    train, validation = (history[history.split == s] for s in ("train", "validation"))
    model = select_model(train, validation)
    with (output / "learned-twin.pkl").open("wb") as file:
        pickle.dump(model, file)
    held_out = history[history.split.isin(EVALUATION)]
    held_out = held_out.join(model.predict_rows(held_out, held_out.target_ms))
    held_out.to_csv(output / "test-pairs.csv.gz", index=False)
    summary, risks, curves, intervals = [], [], [], []
    for period in EVALUATION:
        part = held_out[held_out.split == period]
        for cohort, sample in (("known", part[part.seed.isin(SEEDS)]), ("new", part[part.seed == NEW_SEED])):
            risk, roc = risk_results(sample, cohort)
            risks.extend(dict(period=period, **r) for r in risk)
            curves.extend(dict(period=period, **r) for r in roc)
            delta, lo, hi = mae_difference(sample)
            intervals.append(dict(period=period, cohort=cohort, delta_mae_ms=delta, lower95=lo, upper95=hi))
            groups = [("all", sample), *sample.groupby("slice_type")]
            for load in scenarios.LEVELS:
                group = sample[sample.load == load]
                groups.append((load, group))
                for kind in SliceType:
                    groups.append((f"{kind.value} / {load}", group[group.slice_type == kind.value]))
            for label, group in groups:
                summary.extend(dict(period=period, cohort=cohort, group=label, **row) for row in metrics(group))
    pd.DataFrame(risks).to_csv(output / "risk.csv", index=False)
    curves = pd.DataFrame(curves, columns=["period", "cohort", "population", "engine", "threshold", "fpr", "tpr"])
    curves.to_csv(output / "roc.csv", index=False)
    plot_roc(curves[curves.period == "test"], output)
    test = held_out[held_out.split == "test"]
    pd.DataFrame(intervals).to_csv(output / "mae-intervals.csv", index=False)
    summary = pd.DataFrame(summary)
    summary.to_csv(output / "comparison.csv", index=False)
    print("Inventory observations by partition:\n", history.groupby("split").size().to_string())
    print(summary.to_string(index=False))
    print("Observed vs predicted outcome:\n", pd.crosstab(test.outcome, test.learned_outcome).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=data_dir() / "processed/stage8-revised")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--reuse-telemetry", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    file = args.output / "telemetry.csv.gz"
    if args.reuse_telemetry:
        frame = pd.read_csv(file)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            frame = pd.concat(pool.map(telemetry, (*SEEDS, NEW_SEED)), ignore_index=True)
        frame.to_csv(file, index=False)
    compare(frame, args.output)
