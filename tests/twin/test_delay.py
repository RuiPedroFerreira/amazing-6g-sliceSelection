import math

import pytest
from scipy import stats

from slicesel.twin.delay import lognormal_from_percentiles, mixture_quantile


def test_mixture_of_one_is_the_component():
    d = stats.expon(scale=2.0)
    assert mixture_quantile([(1.0, d)], 0.9) == pytest.approx(d.ppf(0.9))


def test_mixture_quantile_solves_weighted_cdf():
    a, b = stats.expon(scale=1.0), stats.expon(scale=4.0)
    x = mixture_quantile([(1.0, a), (3.0, b)], 0.9)  # pesos normalizados
    assert 0.25 * a.cdf(x) + 0.75 * b.cdf(x) == pytest.approx(0.9)
    assert a.ppf(0.9) < x < b.ppf(0.9)


def test_infinite_component_only_matters_above_its_weight():
    a = stats.expon(scale=1.0)
    assert math.isinf(mixture_quantile([(0.85, a), (0.15, None)], 0.9))
    x = mixture_quantile([(0.95, a), (0.05, None)], 0.9)
    assert 0.95 * a.cdf(x) == pytest.approx(0.9)


def test_zero_weight_components_are_ignored():
    a = stats.expon(scale=1.0)
    assert mixture_quantile([(1.0, a), (0.0, None)], 0.9) == pytest.approx(a.ppf(0.9))


def test_lognormal_passes_through_p50_and_p90():
    d = lognormal_from_percentiles(2.0, 3.0)
    assert d.ppf(0.5) == pytest.approx(2.0) and d.ppf(0.9) == pytest.approx(3.0)


def test_lognormal_with_p90_equal_to_p50_is_almost_a_point():
    d = lognormal_from_percentiles(2.0, 2.0)
    assert d.ppf(0.99) == pytest.approx(2.0, rel=1e-6)


def test_identical_components_give_their_own_quantile():
    d = lognormal_from_percentiles(2.5, 2.7)
    assert mixture_quantile([(1.0, d)] * 9, 0.9) == pytest.approx(2.7)


def test_exactly_ten_percent_infinite_mass_gives_an_infinite_p90():
    from scipy import stats

    comps = [(1.0, stats.expon(scale=1.0 + k / 10)) for k in range(18)] + [(1.0, None)] * 2
    assert mixture_quantile(comps, 0.9) == math.inf
    assert math.isfinite(mixture_quantile(comps[:-1], 0.9))


def test_end_to_end_p90_with_one_busy_cell_and_a_shared_transport():
    from slicesel.twin.delay import end_to_end_p90

    radio = [(1, stats.expon(loc=6, scale=r / (1 - r))) for r in [0.05] * 8 + [0.8]]
    transport = [(1, lognormal_from_percentiles(2.12662125, 5.0))] * 9
    q = end_to_end_p90(radio, transport)
    assert q == pytest.approx(12.13828, abs=1e-4)
    assert q == pytest.approx(end_to_end_p90(radio, transport, order=1024), abs=1e-5)
    assert mixture_quantile(radio, .9) + 5 < 12 < q


def test_end_to_end_keeps_cell_pairing_and_accounts_for_combined_infinite_mass():
    from slicesel.twin.delay import end_to_end_p90

    radio = [(1, stats.gamma(.5, loc=f, scale=.01)) for f in (2, 20)]
    transport = [(1, lognormal_from_percentiles(t, t)) for t in (20, 2)]
    assert end_to_end_p90(radio, transport) == pytest.approx(22 + stats.gamma(.5, scale=.01).ppf(.9))
    assert end_to_end_p90(radio, transport[::-1]) > 40
    r = [(1, None)] + radio * 9 + radio[:1]
    t = transport * 9 + transport[:1] + [(1, None)]
    assert end_to_end_p90(r, t) == math.inf
