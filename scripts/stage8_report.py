"""Generate simulated telemetry, select the model on validation and compare twins on held-out time."""
import argparse
import pickle
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from slicesel.datasets import data_dir
from slicesel.nest.schema import SliceType
from slicesel.twin import scenarios
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.learned import FEATURES, LearnedTwin, features
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import HiddenParams, TruthModel

ZONE = "Europe/Rome"
START, TRAIN, VALID, TEST, END = (pd.Timestamp(f"2013-11-{day:02d}", tz=ZONE)
                                  for day in (4, 5, 8, 9, 11))
LAG = pd.Timedelta(minutes=10)
SEEDS = (1, 2, 3)
DEPTHS = (1, 2, 3)


def split_at(time):
    if TRAIN <= time < VALID:
        return "train"
    if VALID <= time < TEST:
        return "validation"
    if TEST <= time < END:
        return "test"
    raise ValueError(f"Outside the evaluation period: {time}")


def telemetry(seed):
    milan, city = scenarios.load_processed()
    warm = milan[milan.time.between(START, TRAIN, inclusive="left")]
    warm_city = city[(city.index >= START) & (city.index < TRAIN)]
    cutoffs = warm_city.quantile([1/3, 2/3]).to_numpy()
    shape = TransportShape.load(data_dir() / "processed/udg_transport.csv.gz")
    # Keep one physical network per seed throughout the week. No future rows
    # participate in the initial admission, activity baselines or calibration.
    base = scenarios.generate_scenario(warm, "medium", seed, TRAIN - LAG, shape)
    analytic = AnalyticTwin(shape)
    truth = TruthModel(HiddenParams.draw(base.cells, seed), shape)
    background = milan.pivot(index="time", columns="cell_id", values="internet").reindex(columns=base.cells)
    background = (background.fillna(0.) * base.calibration.scale).clip(upper=1.)
    profiles = {}
    for host in base.slices:
        group = milan[milan.cell_id.isin(host.nest.area)].groupby("time")[scenarios.ACTIVITY_COLUMN[host.nest.slice_type]].sum()
        # Missing cell-time activity in the trace is zero.
        series = group.reindex(city.index, fill_value=0.)
        scale = series[(series.index >= START) & (series.index < TRAIN)].mean()
        profiles[host.slice_id] = series / scale if scale else series * 0.

    def snapshot(time, demand_time, level):
        hosts = tuple(h.model_copy(update={"profile": float(profiles[h.slice_id].at[demand_time])})
                      for h in base.slices)
        return base.model_copy(update={"time": time.to_pydatetime(), "slices": hosts,
                                       "background": background.loc[demand_time].to_dict(), "load_level": level})

    rows = []
    for step, time in enumerate(pd.date_range(TRAIN, END, freq="h", inclusive="left")):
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
                                 analytic_p90=prediction.latency_p90_ms, analytic_violation=prediction.violation))
    return pd.DataFrame(rows)


def select_model(train, validation):
    healthy = validation.outcome.eq("finite")
    scores = {}
    for depth in DEPTHS:
        model = LearnedTwin.fit(train, depth)
        conditional = model.delay.predict(validation.loc[healthy, FEATURES])
        scores[depth] = float(np.mean(np.abs(conditional - validation.loc[healthy, "true_p90"])))
    depth = min(scores, key=scores.get)
    return LearnedTwin.fit(pd.concat([train, validation]), depth), depth, scores


def metrics(rows):
    # Both twins get the same denominator, even when only one predicts infinite latency.
    finite = rows.outcome.eq("finite") & np.isfinite(rows.analytic_p90) & np.isfinite(rows.learned_p90)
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
    train, validation, test = (history[history.split == s] for s in ("train", "validation", "test"))
    model, depth, scores = select_model(train, validation)
    with (output / "learned-twin.pkl").open("wb") as file:
        pickle.dump(model, file)
    test = test.join(model.predict_rows(test, test.target_ms))
    test.to_csv(output / "test-pairs.csv.gz", index=False)
    summary = []
    groups = [("all", test), *test.groupby("slice_type")]
    for load in scenarios.LEVELS:
        group = test[test.load == load]
        groups.append((load, group))
        for kind in SliceType:
            groups.append((f"{kind.value} / {load}", group[group.slice_type == kind.value]))
    for label, group in groups:
        summary.extend(dict(group=label, **row) for row in metrics(group))
    summary = pd.DataFrame(summary)
    summary.to_csv(output / "comparison.csv", index=False)
    print("Inventory observations by partition:\n", history.groupby("split").size().to_string())
    print("Validation MAE by tree depth:", scores, "selected:", depth)
    print(summary.to_string(index=False))
    print("Observed vs predicted outcome:\n", pd.crosstab(test.outcome, test.learned_outcome).to_string())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=data_dir() / "processed/stage8")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--reuse-telemetry", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    file = args.output / "telemetry.csv.gz"
    if args.reuse_telemetry:
        frame = pd.read_csv(file)
    else:
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            frame = pd.concat(pool.map(telemetry, SEEDS), ignore_index=True)
        frame.to_csv(file, index=False)
    compare(frame, args.output)
