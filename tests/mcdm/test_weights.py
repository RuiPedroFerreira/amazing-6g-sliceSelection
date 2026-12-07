"""AHP, multiplicadores do intent e entropia (decisões da etapa 5)."""

import math

import numpy as np
import pytest
from pymcdm.weights import entropy_weights as pymcdm_entropy
from pymcdm.weights.subjective import AHP

from slicesel.intent.request import Criterion, Priorities
from slicesel.mcdm.weights import (
    CRITERIA, REFERENCE_AHP, ahp_weights, entropy_information, entropy_weights, intent_weights, reference_weights,
)


def test_reference_ahp_is_equal_weights_with_zero_cr():
    w, cr = ahp_weights(REFERENCE_AHP)
    assert w == pytest.approx([0.2] * 5) and cr == pytest.approx(0.0, abs=1e-12)
    assert reference_weights() == pytest.approx({c: 0.2 for c in CRITERIA})


def test_non_uniform_reciprocal_matrix_matches_pymcdm():
    a = np.array([[1, 3, 5, 1, 2], [1 / 3, 1, 2, 1 / 2, 1], [1 / 5, 1 / 2, 1, 1 / 4, 1 / 2],
                  [1, 2, 4, 1, 2], [1 / 2, 1, 2, 1 / 2, 1]])
    w, cr = ahp_weights(a)
    ref = AHP(matrix=a)
    assert w == pytest.approx(ref(), rel=1e-9)
    assert cr == pytest.approx(ref.get_cr(), rel=1e-9)
    assert 0 < cr < 0.1 and w[0] > w[3] > w[1] > w[2]


def test_ahp_rejects_non_reciprocal_matrices():
    with pytest.raises(ValueError, match="recíproca"):
        ahp_weights([[1, 2], [2, 1]])


def test_intent_multipliers_and_renormalisation():
    w = intent_weights({c: 0.2 for c in CRITERIA}, Priorities(isolation="critical", sla_risk="high"))
    total = 4 * 1.0 + 1.5 + 1.25 - 1.0
    assert w[Criterion.ISOLATION] == pytest.approx(1.5 / total)
    assert w[Criterion.SLA_RISK] == pytest.approx(1.25 / total)
    assert w[Criterion.QOS_FIT] == pytest.approx(1.0 / total) and sum(w.values()) == pytest.approx(1)


def test_entropy_with_a_zero_uses_zero_log_zero():
    # [0, 0,5, 0,5]: E = ln 2 / ln 3; o pymcdm 1.4.1 dá E = 0 a uma coluna com um zero
    assert 1 - entropy_information([0, 0.5, 0.5], 1e-9) == pytest.approx(math.log(2) / math.log(3))
    m = np.array([[0.0, 1.0], [0.5, 2.0], [0.5, 3.0]])
    assert pymcdm_entropy(m)[0] == pytest.approx(0.926, abs=1e-3)  # a convenção que não seguimos
    assert entropy_weights(m, [1e-9, 1e-9])[0] < 0.9


def test_entropy_matches_pymcdm_on_strictly_positive_matrices():
    m = np.array([[0.2, 0.9, 0.5], [0.4, 0.8, 0.1], [0.9, 0.7, 0.3], [0.6, 0.95, 0.7]])
    assert entropy_weights(m, [1e-9] * 3) == pytest.approx(pymcdm_entropy(m), rel=1e-9)


def test_constant_columns_carry_no_information_and_all_constant_is_none():
    m = np.array([[0.0, 0.3, 0.5], [0.0, 0.7, 0.5]])
    w = entropy_weights(m, [1e-9] * 3)
    assert w[0] == 0 and w[2] == 0 and w[1] == pytest.approx(1)
    assert entropy_weights(np.array([[0.4, 0.5], [0.4, 0.5]]), [1e-9] * 2) is None
