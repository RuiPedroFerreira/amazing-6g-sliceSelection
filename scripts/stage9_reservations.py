"""Reproducible, three-request operator exercise on one Milan cell."""

from datetime import timedelta

from slicesel import constraints
from slicesel.intent.request import IntentRequest
from slicesel.nest.schema import PartialNEST
from slicesel.nest.templates import complete_nest
from slicesel.twin.inventory import TwinState


def exercise(twin, now):
    from stage9_sequence import actuation_preview, decision_profile, delay_value

    state = TwinState(time=now, slices=(), cells=(5060,), background={5060: 0.02})
    reservations = [
        ("reserva-1", 0, 30, 90),
        ("concorrente", 10, 10, 60),
        ("seguinte", 20, 90, 150),
    ]
    for step, (name, arrival, start, end) in enumerate(reservations, 1):
        instant = now + timedelta(minutes=arrival)
        state = state.at(instant, keep_scheduled=True)
        window = {"start": now + timedelta(minutes=start), "end": now + timedelta(minutes=end)}
        nest = complete_nest(PartialNEST(slice_type="eMBB", area=state.cells, max_devices=1,
                                          isolation="dedicated", dl_throughput_mbps=300,
                                          ul_throughput_mbps=0, time_window=window))
        req = IntentRequest(kind="new", nest=nest)
        context = dict(step=step, time=instant.isoformat(), target=name, kind="new", cells=1, devices=1,
                       service_class="eMBB", load=0.02)
        yield "arrival", dict(**context, offered=req.model_dump_json(exclude_none=True))
        result = constraints.assess_new(nest, state, twin, request_id=name, counterproposal=False)
        # Each booking is disjoint from any eligible host, so only creation can win.
        alt = next((a for a in result.alternatives.alternatives if a.alt_id == result.choice), None)
        yield "decision", dict(**context, feasible=list(result.feasible), choice=result.choice or "reject",
                               accepted=bool(alt), reason="accepted" if alt else "no feasible action",
                               comparison=decision_profile(result), criteria=result.criteria, eliminated=result.eliminated,
                               skipped={a.alt_id: a.reason for a in result.alternatives.not_generated},
                               target_ms=nest.latency_ms, preview=actuation_preview(alt) if alt else None,
                               reservation_status="scheduled" if alt else "rejected",
                               predicted_p90={name: delay_value(twin.predict(alt.after.at(window["start"]))[name])}
                               if alt else {})
        if alt:
            state = alt.after
    for minutes in (30, 90, 150):
        instant = now + timedelta(minutes=minutes)
        ledger = state.at(instant, keep_scheduled=True)
        active = ledger.at(instant).service_names
        for step, (name, _, start, end) in enumerate(reservations, 1):
            if name in state.service_names and minutes in (start, end):
                yield "reservation", dict(step=step, time=instant.isoformat(), target=name,
                                          reservation_status="active" if name in active else "expired")
