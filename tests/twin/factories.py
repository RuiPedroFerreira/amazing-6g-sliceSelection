
from slicesel.nest.schema import NEST
from slicesel.twin.inventory import ActiveSlice, ReservationSizing, TwinState

# dimensionamento fixo para os testes (o real sai de twin/reservation.py)
SIZING = ReservationSizing(rho_max=0.7, factor=1 / 0.7)
URLLC_FACTOR = SIZING.factor


def make_nest(slice_type="eMBB", cells=(1,), devices=10, dl=10.0, ul=5.0, latency=20.0,
              isolation="shared"):
    return NEST(
        slice_type=slice_type,
        dl_throughput_mbps=dl,
        ul_throughput_mbps=ul,
        latency_ms=latency,
        availability_pct=99.9,
        max_devices=devices,
        area=list(cells),
        time_window={"start": "2013-11-04T10:00:00+00:00"},
        isolation=isolation,
        priority=3,
    )


def make_slice(slice_id="s01", profile=1.0, sizing=SIZING, **nest):
    return ActiveSlice(slice_id=slice_id, nest=make_nest(**nest), profile=profile, sizing=sizing)


def make_state(slices=(), cells=(1,), background=0.0):
    return TwinState(
        time="2013-11-04T10:00:00+00:00",
        cells=list(cells),
        background={c: background for c in cells},
        slices=list(slices),
    )


