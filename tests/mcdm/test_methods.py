"""TOPSIS, VIKOR e conjunto de compromisso; comparação com pymcdm 1.4.1 nas convenções comuns."""

import numpy as np
import pytest
from pymcdm.methods import TOPSIS, VIKOR

from slicesel.mcdm.mavt import minmax
from slicesel.mcdm.topsis import topsis_scores
from slicesel.mcdm.vikor import compromise_set, vikor

M = np.array([[0.9, 0.2, 0.5, 0.7], [0.4, 0.8, 0.1, 0.3], [0.6, 0.5, 0.9, 0.1], [0.1, 0.9, 0.4, 0.8]])
W = np.array([0.4, 0.3, 0.2, 0.1])
TYPES = np.ones(4)


def test_topsis_matches_pymcdm_with_minmax():
    rel, active = minmax(M, [1e-9] * 4)
    assert active.all()
    assert topsis_scores(rel, W) == pytest.approx(TOPSIS()(M, W, TYPES), rel=1e-12)


def test_vikor_matches_pymcdm():
    assert vikor(M, W).q == pytest.approx(VIKOR()(M, W, TYPES), rel=1e-12)
    rel, _ = minmax(M, [1e-9] * 4)
    assert vikor(rel, W).q == pytest.approx(vikor(M, W).q)  # as perdas relativas já são min–max


def test_constant_criterion_contributes_zero_to_vikor():
    with_constant = np.column_stack([M, np.full(4, 0.3)])
    w = np.append(W * 0.8, 0.2)
    reduced = VIKOR()(M, W, TYPES)  # o pymcdm recusa a coluna constante; Q não depende da escala dos pesos
    assert vikor(with_constant, w).q == pytest.approx(reduced, rel=1e-12)


def test_two_candidates_with_the_same_winner_in_s_and_r():
    res = vikor(np.array([[1.0, 1.0], [0.0, 0.0]]), np.array([0.5, 0.5]))
    assert list(res.q) == [0.0, 1.0] and res.compromise == (0,) and "vantagem aceitável" in res.reason


def test_two_candidates_with_different_winners_in_s_and_r_are_both_kept():
    # a0 ganha em S (soma) e a1 em R (pior perda): com m = 2, Q = (0,5, 0,5)
    res = vikor(np.array([[1.0, 1.0, 0.0], [0.0, 0.0, 1.0]]), np.array([0.3, 0.3, 0.4]))
    assert res.s.argmin() != res.r.argmin()
    assert list(res.q) == [0.5, 0.5] and res.compromise == (0, 1) and "empate" in res.reason


def test_tie_at_minimum_q_includes_all_firsts():
    s, r = np.array([0.0, 0.0, 1.0]), np.array([0.0, 0.0, 1.0])
    members, reason = compromise_set(s, r, np.array([0.0, 0.0, 1.0]))
    assert members == (0, 1) and "empate" in reason


def test_without_stability_the_seconds_join_the_compromise():
    s = np.array([0.1, 0.0, 1.0, 1.0, 1.0])
    r = np.array([0.1, 1.0, 0.0, 1.0, 1.0])
    q = 0.5 * s + 0.5 * r  # S e R já em [0, 1]: Q = (0,1, 0,5, 0,5, 1, 1); DQ = 0,25
    members, reason = compromise_set(s, r, q)
    assert members == (0, 1, 2) and "estabilidade" in reason


def test_without_acceptable_advantage_keeps_those_within_dq():
    s = np.array([0.0, 0.2, 1.0])
    r = np.array([0.0, 0.4, 1.0])
    members, reason = compromise_set(s, r, 0.5 * s + 0.5 * r)  # DQ = 0,5; Q = (0, 0,3, 1)
    assert members == (0, 1) and "sem vantagem" in reason
