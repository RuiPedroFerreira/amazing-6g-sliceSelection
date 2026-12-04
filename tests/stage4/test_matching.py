from factories import make_nest, make_slice, make_state

from slicesel.matching import candidate, covers, match
from slicesel.nest.schema import NEST, TimeWindow
from slicesel.twin.inventory import Tenant


def _nest(**kw):
    base = make_nest(**{k: v for k, v in kw.items() if k in {"slice_type", "cells", "latency", "isolation"}})
    extra = {k: v for k, v in kw.items() if k in {"availability_pct", "time_window"}}
    return NEST.model_validate({**dict(base), **extra}) if extra else base


def test_compatibility_is_by_requirements_not_by_type():
    request = _nest(slice_type="eMBB", latency=20, isolation="shared")
    urllc_host = make_slice(slice_type="URLLC", latency=10, isolation="logical")
    assert candidate(request, urllc_host).compatible  # mais exigente em tudo: serve


def test_each_requirement_gap_is_reported():
    request = _nest(latency=10, isolation="logical", availability_pct=99.999)
    host = make_slice(latency=20, isolation="shared")  # disponibilidade 99,9
    gaps = candidate(request, host).incompatible
    assert len(gaps) == 3
    assert any("latência" in g for g in gaps) and any("disponibilidade" in g for g in gaps)
    assert any("isolamento" in g for g in gaps)


def test_window_must_cover_the_request():
    w = TimeWindow(start="2013-11-04T10:00:00+00:00", end="2013-11-04T12:00:00+00:00")
    assert covers(TimeWindow(start="2013-11-04T09:00:00+00:00"), w)
    assert not covers(TimeWindow(start="2013-11-04T11:00:00+00:00"), w)
    assert not covers(w, TimeWindow(start="2013-11-04T10:00:00+00:00"))  # pedido sem fim
    late = _nest(time_window={"start": "2013-11-04T09:00:00+00:00"})
    assert not candidate(late, make_slice()).compatible


def test_area_coverage_uses_the_footprint_with_tenants():
    host = make_slice(cells=(1, 2))
    request = _nest(cells=(2, 3))
    assert candidate(request, host).missing_cells == (3,)
    guest = Tenant(tenant_id="t", nest=make_nest(cells=(3,)), sizing=host.sizing)
    assert candidate(request, host.model_copy(update={"tenants": (guest,)})).covers_area


def test_match_skips_excluded_slices():
    state = make_state([make_slice("a"), make_slice("b")])
    assert [c.slice_id for c in match(make_nest(), state, exclude=("a",))] == ["b"]
