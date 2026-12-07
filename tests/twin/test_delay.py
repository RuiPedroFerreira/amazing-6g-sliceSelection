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
