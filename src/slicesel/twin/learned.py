"""Learned end-to-end delay predictor. Its only inference input is the estimated inventory."""
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor

from slicesel.nest.schema import SliceType
from slicesel.twin.inventory import NOMINAL_CELL, TwinState, cell_usage, exceeds, service_demand, utilizations

DIRECTIONS = ("dl", "ul")
FEATURES = (
    "cells", "devices", "hour_sin", "hour_cos",
    *(t.value for t in SliceType),
    *(f"{name}_{direction}" for direction in DIRECTIONS
      for name in ("demand_mbps_per_cell", "prb_mean", "prb_max", "rho_mean", "rho_max")),
)


def features(state: TwinState) -> pd.DataFrame:
    """One row per service. Use projected cell allocations, including reservations and background."""
    state = state.at(state.time)
    cells = {c for host in state.slices for c in host.footprint}
    usage = {c: cell_usage(state, c) for c in cells}
    rho = {c: utilizations(state, c) for c in cells}
    local = state.time.astimezone(ZoneInfo("Europe/Rome"))
    angle = 2 * np.pi * (local.hour + local.minute / 60) / 24
    rows = {}
    for host in state.slices:
        for service in host.services:
            nest = service.nest
            row = dict(cells=len(nest.area), devices=nest.max_devices,
                       hour_sin=np.sin(angle), hour_cos=np.cos(angle))
            row.update({t.value: int(nest.slice_type == t) for t in SliceType})
            demand = service_demand(nest, service.profile)
            for i, direction in enumerate(DIRECTIONS):
                # Include overload, with an upper bound for zero-capacity ratios.
                ratios = [min(2., rho[c][host.slice_id][i]) for c in nest.area]
                prb = [NOMINAL_CELL.prb * (1 - getattr(usage[c], f"free_{direction}")
                                           / getattr(usage[c], f"capacity_{direction}")) for c in nest.area]
                row.update({f"demand_mbps_per_cell_{direction}": demand[i],
                            f"rho_mean_{direction}": np.mean(ratios), f"rho_max_{direction}": max(ratios),
                            f"prb_mean_{direction}": np.mean(prb), f"prb_max_{direction}": max(prb)})
            rows[service.service_id] = row
    return pd.DataFrame.from_dict(rows, orient="index", columns=FEATURES).rename_axis("service")


@dataclass
class LearnedTwin:
    delay: GradientBoostingRegressor
    outcome: GradientBoostingClassifier | DummyClassifier
    risk: GradientBoostingClassifier | DummyClassifier

    @classmethod
    def fit(cls, history: pd.DataFrame, depth: int, risk_depth: int | None = None):
        x = history.loc[:, FEATURES]
        healthy = history.outcome.eq("finite")
        if not healthy.any():
            raise ValueError("Training requires finite delay observations without total loss.")
        delay = GradientBoostingRegressor(loss="absolute_error", max_depth=depth, n_estimators=80, random_state=8)
        delay.fit(x[healthy], history.loc[healthy, "true_p90"])
        # A rare event may be absent from an entire training block.
        def classifier(inputs, labels, tree_depth):
            estimator = (GradientBoostingClassifier(max_depth=tree_depth, n_estimators=80, random_state=8)
                         if labels.nunique() > 1 else DummyClassifier(strategy="prior"))
            return estimator.fit(inputs, labels)

        outcome = classifier(x, history.outcome, depth)
        risk = classifier(x.assign(target_ms=history.target_ms), history.true_violation, risk_depth or depth)
        return cls(delay, outcome, risk)

    def violation_probability(self, rows, targets):
        x = rows.loc[:, FEATURES].assign(target_ms=np.asarray(targets))
        if len(self.risk.classes_) == 1:
            return np.full(len(x), float(self.risk.classes_[0]))
        return self.risk.predict_proba(x)[:, list(self.risk.classes_).index(True)]

    def predict_rows(self, rows, targets):
        x = rows.loc[:, FEATURES]
        conditional = np.maximum(0., self.delay.predict(x))
        outcome = self.outcome.predict(x)
        # A lost backhaul violates availability even when the service p90 is finite.
        # The healthy-delay regressor has no latency estimate for that outcome.
        delay = np.where(outcome == "saturation", np.inf, conditional)
        delay[outcome == "loss"] = np.nan
        violations = [label == "loss" or exceeds(value, target)
                      for label, value, target in zip(outcome, delay, targets, strict=True)]
        return pd.DataFrame({"learned_p90": delay, "learned_outcome": outcome,
                             "learned_risk": self.violation_probability(rows, targets),
                             "learned_violation": violations},
                            index=rows.index)

    def predict(self, state: TwinState):
        x = features(state)
        targets = {s.service_id: s.nest.latency_ms for h in state.slices for s in h.services}
        if x.empty:
            return pd.DataFrame(columns=["learned_p90", "learned_outcome", "learned_risk", "learned_violation"], index=x.index)
        return self.predict_rows(x, [targets[s] for s in x.index])
