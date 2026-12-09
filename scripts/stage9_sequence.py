"""Frozen sequential workload, policy comparison and paired simulator observations."""

import argparse
import hashlib
import json
import os
import time as clock
from uuid import uuid4
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from slicesel import constraints
from slicesel.actuation.area import booking_area
from slicesel.actuation.preview import mock_actuation
from slicesel.datasets.milan import load_grid
from slicesel.alternatives import Kind, SETTINGS
from slicesel.datasets import data_dir
from slicesel.intent.request import Criterion, IntentRequest
from slicesel.mcdm.rank import rank
from slicesel.nest.schema import PartialNEST, SliceType
from slicesel.nest.templates import complete_nest
from slicesel.twin import periods, scenarios
from slicesel.twin.analytic import AnalyticTwin
from slicesel.twin.transport import TransportShape
from slicesel.twin.truth import BIASED_RADIO_BASE, HiddenParams, TruthModel
from stage8_report import LAG, TRAIN, TEST

ROOT = Path(__file__).resolve().parents[1]
OUT = data_dir() / "processed/stage9-sequence"
# Current review packets. Earlier packets (etapa9-experts, etapa9-tradeoffs) stay as history:
# each ballot belongs to the exact version of the cases its reviewer received.
EXPERTS_PACKET = "etapa9-experts-dez"
TRADEOFFS_PACKET = "etapa9-tradeoffs-dez"
POLICIES = ("mavt", "create", "reuse", "rules", "sonnet")
SEEDS = (14, 15, 16)
ARRIVAL_HOURS = 6  # hours between arrivals; hourly samples stay in [arrival, next arrival)
STEPS = 12
# Protocol: arrivals on Friday to Sunday inside the Stage 8 test period (6-8 Dec 2013, Milan time).
ARRIVALS_START = pd.Timestamp("2013-12-06", tz=periods.ZONE)


class Network:
    def __init__(self, seed):
        milan, city = scenarios.load_processed()
        self.shape = TransportShape.load(data_dir() / "processed/udg_transport.csv.gz")
        self.twin = AnalyticTwin(self.shape)
        # As in stage8_report: scenarios takes scale and baselines from periods.CALIBRATION.
        self.base = scenarios.generate_scenario(
            milan, "medium", seed, TRAIN - LAG, self.shape
        )
        self.hours = city.index
        self.background = (
            milan.pivot(index="time", columns="cell_id", values="internet")
            .reindex(index=city.index, columns=self.base.cells)
            .fillna(0)
            .mul(self.base.calibration.scale)
            .clip(upper=1)
        )
        self.traffic = {
            typ: milan.pivot(index="time", columns="cell_id", values=col)
            .reindex(index=city.index, columns=self.base.cells)
            .fillna(0)
            for typ, col in scenarios.ACTIVITY_COLUMN.items()
        }

        self.profile = lru_cache(maxsize=256)(self._profile)

    def _profile(self, typ, area):
        total = self.traffic[typ][list(area)].sum(axis=1)
        scale = total[periods.CALIBRATION.mask(total.index)].mean()
        return total / scale if scale else total * 0

    def snapshot(self, state, time, feature):
        state = state.at(time, keep_scheduled=True)

        def refresh(service):
            return float(
                self.profile(service.nest.slice_type, service.nest.area).at[feature]
            )

        hosts = []
        for host in state.slices:
            tenants = tuple(
                t.model_copy(update={"profile": refresh(t)})
                for t in host.tenants
            )
            hosts.append(host.model_copy(update={"tenants": tenants, "profile": refresh(host)}))
        return state.model_copy(
            update={
                "time": time,
                "slices": tuple(hosts),
                "background": self.background.loc[feature].to_dict(),
            }
        )


def arrival(base, step, *, independent=False):
    """Use only the initial inventory to construct the offered request."""
    seed = base.seed
    rng = np.random.default_rng([9, seed, step])
    time = ARRIVALS_START + pd.Timedelta(hours=ARRIVAL_HOURS * step)
    host = base.slices[rng.integers(len(base.slices))]
    name = f"n{step:02d}"
    priorities = {list(Criterion)[step % len(Criterion)].value: "critical"}
    if step % 3 == 2:
        target = host.slice_id if independent or step % 2 == 0 else f"n{step - 1:02d}"
        return (
            time,
            name,
            IntentRequest(
                kind="modify",
                priorities=priorities,
                target_slice_id=target,
                metric="dl_throughput_mbps",
                change_type="increase_percent",
                value=(5, 15, 30)[step % 4 % 3],
                deadline="PT10M" if step % 2 == 0 else "PT30M",
            ),
        )
    typ = list(SliceType)[(step + seed) % 3]
    window = {
        "start": time,
        "end": time + pd.Timedelta(hours=12 * (1 + step % 3 + step % 2)),
    }
    template = complete_nest(
        PartialNEST(slice_type=typ, area=host.nest.area, time_window=window)
    )
    nest = complete_nest(
        PartialNEST(
            slice_type=typ,
            area=host.nest.area,
            time_window=window,
            max_devices=max(1, round(template.max_devices * rng.uniform(0.25, 1))),
        )
    )
    return time, name, IntentRequest(kind="new", priorities=priorities, nest=nest)


def assess(network, state, req, name, settings):
    kw = dict(settings=settings, counterproposal=False)
    if req.kind == "new":
        kw["counterproposal"] = req.nest.time_window.start_required
        if set(req.nest.area).issubset(state.cells):
            kw["profile"] = network.profile(req.nest.slice_type, req.nest.area).at[state.time - LAG]
        return constraints.assess_new(req.nest, state, network.twin, request_id=name, **kw)
    return constraints.assess_modification(req, state, network.twin, **kw)


def view(req, assessment, *, blind):
    nest = assessment.alternatives.request_nest
    request = req.model_dump(
        mode="json", exclude_none=True, exclude={"assumed", "nest"}
    )
    if nest is not None:
        request["requested_service"] = nest.model_dump(mode="json", exclude={"assumed"})
    options = []
    for alt in sorted(assessment.alternatives.alternatives, key=lambda a: a.alt_id):
        if blind and alt.alt_id not in assessment.feasible:
            continue
        option = dict(
            id=alt.alt_id,
            kind=alt.kind.value,
            host=alt.host_id,
            deployment_min=alt.deployment_min,
            isolation=alt.isolation.value,
            own_slice=alt.own_slice,
        )
        if alt.service_nest.time_window.start_required:
            option.update(requested_start=alt.requested_start.isoformat(), expected_start=alt.expected_start.isoformat())
        if blind:
            option.update(assessment.criteria[alt.alt_id])
        options.append(option)
    return {"request": request, "options": options}


SONNET_PROMPT = (
    "Choose a network slice placement for the stated service and priorities. "
    "A1 reuses a host, A2 adjusts one, and A3 instantiates one. Consider capacity, "
    "latency, isolation, effect on other services and deployment time. "
    "Return the exact option ID or reject. Load and free capacity describe the current forecast."
)


def sonnet_choice(req, assessment, cache, live):
    from slicesel.intent.anthropic_translator import EFFORT, MODEL, client
    from slicesel.twin.inventory import cell_usage

    case = view(req, assessment, blind=False)
    alts = assessment.alternatives.alternatives
    if not alts:
        return "reject"
    before = alts[0].before.at(assessment.alternatives.request_nest.time_window.start)
    case["hosts"] = [
        dict(
            id=h.slice_id,
            services=len(h.services),
            isolation=h.nest.isolation.value,
            p90_target_ms=h.nest.latency_ms,
            cells=list(h.footprint),
        )
        for h in before.slices
    ]
    case["capacity_mbps"] = {}
    for c in sorted(
        set(assessment.alternatives.request_nest.area)
        | {c for a in alts for c in a.changed_cells}
    ):
        u = cell_usage(before, c)
        case["capacity_mbps"][str(c)] = [round(u.free_dl, 3), round(u.free_ul, 3)]
    payload = json.dumps(case, sort_keys=True, ensure_ascii=False, allow_nan=False)
    digest = hashlib.sha256(
        json.dumps([MODEL, EFFORT, SONNET_PROMPT, payload]).encode()
    ).hexdigest()
    path = cache / f"{digest}.json"
    if path.exists():
        return json.loads(path.read_text())["decision"]
    archive = ROOT / "reports" / "etapa9-sonnet.json"
    if not live and archive.is_file():
        recorded = json.loads(archive.read_text()).get(digest)
        if recorded:
            return recorded["decision"]
    if not live:
        raise RuntimeError(
            f"Missing recorded Sonnet decision {digest}. Use --live to collect it."
        )
    schema = {
        "type": "object",
        "properties": {"choice": {"type": "string"}},
        "required": ["choice"],
        "additionalProperties": False,
    }
    msg = client().beta.messages.create(
        model=MODEL,
        max_tokens=4096,
        system=SONNET_PROMPT,
        messages=[{"role": "user", "content": payload}],
        output_config={
            "effort": EFFORT,
            "format": {"type": "json_schema", "schema": schema},
        },
    )
    if msg.model != MODEL or msg.stop_reason != "end_turn":
        raise RuntimeError(f"Incomplete Sonnet decision: {msg.model} {msg.stop_reason}")
    raw = next(x.text for x in msg.content if x.type == "text")
    decision = json.loads(raw)["choice"]
    cache.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(
            dict(
                model=MODEL,
                effort=EFFORT,
                prompt=SONNET_PROMPT,
                case=case,
                response=raw,
                decision=decision,
                response_id=msg.id,
            ),
            ensure_ascii=False,
        )
    )
    tmp.replace(path)
    return decision


def choose(policy, req, a, r, cache, live):
    if a is None:
        return "reject"
    if policy == "sonnet":
        return sonnet_choice(req, a, cache, live)
    valid = [x for x in a.alternatives.alternatives if x.alt_id in a.feasible]
    if policy in ("entropy", "mavt"):
        if r is None:
            return a.choice or "reject"
        methods = r.entropy if policy == "entropy" and r.entropy else r.reference
        return min(methods["mavt"].firsts)
    order = {
        "reuse": [Kind.REUSE],
        "create": [Kind.CREATE],
        "rules": [Kind.REUSE, Kind.ADJUST, Kind.CREATE],
    }[policy]
    eligible = [x for x in valid if x.kind in order]
    return (
        min(eligible, key=lambda x: (order.index(x.kind), x.alt_id)).alt_id
        if eligible
        else "reject"
    )


@lru_cache(maxsize=1)
def cell_polygons():
    path = data_dir() / "raw/milan/milano-grid.geojson"
    return (
        load_grid(path).set_index("cell_id").polygon.to_dict() if path.exists() else {}
    )


def actuation_preview(alt):
    area, issue = booking_area(alt.service_nest.area, cell_polygons())
    return mock_actuation(alt, area, area_issue=issue)


def ranking_trace(ranking, policy):
    if ranking is None:
        return {}
    weights = dict(ranking.weights)
    methods = ranking.reference
    if policy == "entropy" and ranking.entropy:
        methods = ranking.entropy
        weights = {c: (w + ranking.entropy_weights[c]) / 2 for c, w in weights.items()}
    mavt = methods["mavt"]
    return dict(
        weights=weights,
        scores=dict(zip(ranking.ids, mavt.scores)),
        contributions=ranking.values.mul(weights).to_dict(orient="index"),
        firsts=list(mavt.firsts),
    )


def delay_value(kpi):
    return float(kpi.latency_p90_ms) if np.isfinite(kpi.latency_p90_ms) else "∞"


def sla_sample(network, truth, before, alt, time, seed, step, hour):
    """One paired observation while the action is the latest intervention."""
    instant = time + pd.Timedelta(hours=hour)
    installed = alt and instant >= time + pd.Timedelta(minutes=alt.deployment_min)
    actual = network.snapshot(alt.after if installed else before, instant, instant)
    key = (seed, step) if hour == 2 else (seed, step, hour)
    def observe(state):
        return truth.observe(state, np.random.default_rng(0), paired_key=key)
    observed = observe(actual)
    control = observe(network.snapshot(before, instant, instant)) if installed else observed
    by_name = {sid.split("/")[-1]: kpi for sid, kpi in control.items()}
    services = {}
    for sid, kpi in observed.items():
        name = sid.split("/")[-1]
        baseline = by_name.get(name)
        services[name] = dict(p90=delay_value(kpi), violation=bool(kpi.violation),
                              without_action=delay_value(baseline) if baseline else None,
                              without_violation=bool(baseline.violation) if baseline else None)
    return actual, observed, dict(time=instant.isoformat(), services=services)


def decision_profile(assessment):
    nest = assessment.alternatives.request_nest
    feasible = set(assessment.feasible)
    return dict(
        isolation=nest.isolation.value if nest else None,
        deadline_min=assessment.deadline.total_seconds() / 60 if assessment.deadline else None,
        best_headroom=max((v[Criterion.QOS_FIT] for v in assessment.criteria.values()), default=None),
        actions=sorted({alt.action for alt in assessment.alternatives.alternatives if alt.alt_id in feasible}),
    )


def monitor_event(stream, phase, **fields):
    stream.write(
        json.dumps(
            dict(phase=phase, recorded_at=clock.time(), **fields), allow_nan=False
        )
        + "\n"
    )
    stream.flush()


def run(job, run_id=None, scenario="sequence"):
    seed, policy, minutes, output, live = job
    directory = output / "runs"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / f"{run_id or uuid4().hex}.jsonl").open(
        "x", encoding="utf-8"
    ) as events:
        monitor_event(
            events,
            "start",
            seed=seed,
            policy=policy,
            a3_min=minutes,
            pid=os.getpid(),
            scenario=scenario,
            steps=3 if scenario == "reservations" else STEPS,
            sonnet_mode=("api" if live else "recorded") if policy == "sonnet" else None,
        )
        try:
            if scenario == "reservations":
                from stage9_reservations import exercise
                shape = TransportShape.load(data_dir() / "processed/udg_transport.csv.gz")
                previous = ARRIVALS_START
                for phase, fields in exercise(AnalyticTwin(shape), ARRIVALS_START):
                    instant = pd.Timestamp(fields["time"])
                    if run_id:
                        clock.sleep((instant - previous).total_seconds() / 600)
                    previous = instant
                    monitor_event(events, phase, **fields)
            else:
                simulate(seed, policy, minutes, output, live, events, run_id)
        except Exception as exc:
            monitor_event(events, "error", message=type(exc).__name__)
            raise
        monitor_event(events, "finish")


def simulate(seed, policy, minutes, output, live, events, interactive_run):
    cache = (
        output / "runs" / interactive_run / "sonnet"
        if live and interactive_run
        else output / "sonnet"
    )
    network = Network(seed)
    settings = replace(
        SETTINGS,
        merge_equivalent=policy in ("mavt", "entropy"),
        deployment_min={**SETTINGS.deployment_min, Kind.CREATE: minutes},
    )
    state = network.base
    hidden = HiddenParams.draw(state.cells, seed)
    truth = TruthModel(hidden, network.shape)
    biased = TruthModel(
        HiddenParams.draw(state.cells, seed, BIASED_RADIO_BASE), network.shape
    )
    rows = []
    for step in range(STEPS):
        time, name, req = arrival(network.base, step)
        state = network.snapshot(state, time, time - LAG)
        target = req.target_slice_id or name
        nest = req.nest
        if nest is None:
            try:
                host, tenant = state.locate_service(target)
                nest = (tenant or host).nest
            except KeyError:
                pass
        context = dict(
            kind=req.kind.value,
            target=target,
            service_class=nest.slice_type.value if nest else None,
            cells=len(nest.area) if nest else None,
            devices=nest.max_devices if nest else None,
            load=float(np.mean([state.background[c] for c in nest.area]))
            if nest and set(nest.area).issubset(state.cells)
            else None,
        )
        monitor_event(
            events,
            "arrival",
            step=step + 1,
            time=time.isoformat(),
            offered=req.model_dump_json(exclude_none=True),
            **context,
        )
        a = assess(network, state, req, name, settings)
        r = (
            rank(a, network.twin, req.priorities)
            if policy in ("mavt", "entropy")
            else None
        )
        chosen = choose(policy, req, a, r, cache, live)
        alt = next(
            (x for x in a.alternatives.alternatives if x.alt_id == chosen and chosen in a.feasible), None
        )
        spearman = None
        if r:
            x, y = r.reference["topsis"].scores, -r.reference["vikor"].scores
            if np.ptp(x) > 1e-9 and np.ptp(y) > 1e-9:
                spearman = float(spearmanr(x, y).statistic)
        if alt:
            reason = "accepted"
        elif a.alternatives.request_nest is None:
            reason = "absent target"
        elif chosen != "reject":
            reason = "infeasible choice"
        elif not a.feasible:
            reason = "no feasible action"
        else:
            reason = "policy declined"
        details = dict(
            feasible=list(a.feasible),
            choice=chosen,
            accepted=bool(alt),
            reason=reason,
            criteria=a.criteria,
            comparison=decision_profile(a),
            ranking=ranking_trace(r, policy),
            admission_error=a.alternatives.error,
            skipped={x.alt_id: x.reason for x in a.alternatives.not_generated},
            saturated=list(a.saturated),
            target_ms=a.alternatives.request_nest.latency_ms if a.alternatives.request_nest else None,
            preview=actuation_preview(alt) if alt else None,
            eliminated=a.eliminated,
        )
        for proposal in a.counterproposal:
            if proposal.dimension == constraints.START_DIMENSION and proposal.proposed is not None:
                details["proposed_start"] = {"time": proposal.proposed.isoformat(), "feasible": list(proposal.feasible)}
        if alt:
            projected = alt.after.at(max(time, alt.service_nest.time_window.start))
            forecast = network.twin.predict(projected)
            touched = set(alt.changed_cells)
            details["predicted_p90"] = {
                service.service_id.split("/")[-1]: delay_value(forecast[service.service_id])
                for host in projected.slices for service in host.services if touched.intersection(service.nest.area)
            }
        monitor_event(
            events,
            "decision",
            step=step + 1,
            time=time.isoformat(),
            **context,
            **details,
        )
        before = state
        later = time + pd.Timedelta(hours=2)
        samples = []
        def sample(hour):
            sampled, obs, point = sla_sample(network, truth, before, alt, time, seed, step, hour)
            samples.append(point)
            monitor_event(events, "telemetry", step=step + 1, **point)
            return sampled, obs

        sample(1)
        state, reference_obs = sample(2)
        row = dict(
            seed=seed,
            policy=policy,
            a3_min=minutes,
            step=step + 1,
            time=time.isoformat(),
            request=name,
            **context,
            **details,
            offered=req.model_dump_json(exclude_none=True),
            created=int(bool(alt and alt.new_instance)),
            reconfigured=int(
                bool(alt and (alt.kind == Kind.ADJUST or req.kind == "modify"))
            ),
            services=len(state.at(later).service_names),
            slices=len(state.at(later).slices),
            spearman=spearman,
            telemetry=samples,
        )
        params = [("violations", truth, {})]
        if policy in POLICIES and minutes == 15:
            params += [
                ("overhead10", truth, {"overhead": 0.10}),
                ("overhead20", truth, {"overhead": 0.20}),
                ("wide_f", truth, {"wide_embb": True}),
                ("biased_base", biased, {}),
            ]
        for field, observer, kw in params:
            obs = reference_obs if field == "violations" else observer.observe(
                state, np.random.default_rng(0), paired_key=(seed, step), **kw
            )
            row[field] = sum(v.violation for v in obs.values())
            if field == "violations":
                actual = obs.get(alt.service_id) if alt else None
                row["target_violation"] = (
                    bool(actual.violation) if actual is not None else None
                )
                row["observed_p90"] = (
                    (
                        float(actual.latency_p90_ms)
                        if np.isfinite(actual.latency_p90_ms)
                        else "∞"
                    )
                    if actual
                    else None
                )
                row["lost"] = bool(actual.lost) if actual else None
                monitor_event(
                    events,
                    "observation",
                    observed_p90=row["observed_p90"],
                    lost=row["lost"],
                    step=step + 1,
                    time=later.isoformat(),
                    services=len(obs),
                    violations=row[field],
                    target_violation=row["target_violation"],
                    **context,
                )
            if field == "violations" and len(params) > 1:
                shocks = dict(
                    zip(
                        state.cells,
                        np.random.default_rng([9, seed, step, 91]).random(
                            len(state.cells)
                        ),
                    )
                )
                for pct in (10, 15):
                    row[f"collapse{pct}"] = sum(
                        k.violation
                        or any(shocks[c] < pct / 100 for c in k.per_cell_rho)
                        for k in obs.values()
                    )
        # The next arrival takes the instant at ARRIVAL_HOURS: half-open interval.
        for hour in range(3, ARRIVAL_HOURS):
            if time + pd.Timedelta(hours=hour) in network.hours:
                sample(hour)
        rows.append(row)
    if interactive_run:
        return
    path = output / f"{seed}-{policy}-{minutes:g}.json"
    tmp = path.with_suffix(f".{uuid4().hex}.tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, allow_nan=False))
    tmp.replace(path)
    print(path.name, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument(
        "--live",
        action="store_true",
        help="Collect missing Sonnet responses via the API",
    )
    parser.add_argument(
        "--policies",
        nargs="+",
        choices=(*POLICIES, "entropy"),
        default=(*POLICIES, "entropy"),
    )
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    jobs = [
        (s, p, m, args.output, args.live)
        for s in SEEDS
        for p in args.policies
        for m in ((15, 4.4, 9, 10, 90) if p == "mavt" else (15,))
    ]
    with ProcessPoolExecutor(args.jobs) as pool:
        list(pool.map(run, jobs))
