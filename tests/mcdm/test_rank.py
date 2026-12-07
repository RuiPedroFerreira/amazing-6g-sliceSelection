"""Ranking da etapa 5: dominância, invariância do MAVT fixo, colunas constantes, empates e entropia."""

import pandas as pd
import pytest

from slicesel.intent.request import Criterion
from slicesel.mcdm import scales
from slicesel.mcdm.rank import METHODS, rank_matrix
from slicesel.mcdm.weights import reference_weights

A = scales.Anchors(qos_headroom=0.3, resource_prb=1000.0)
COLS = list(Criterion)


def _raw(rows: dict) -> pd.DataFrame:
    return pd.DataFrame.from_dict(rows, orient="index", columns=COLS)


DOWNTOWN = _raw({  # matriz da etapa 4: eMBB downtown, carga média, seed 1
    "A1:s04": [0.2329, 858.5445, 4.0, 0.0, 0.0],
    "A2:s04": [0.2329, 2374.2324, 4.0, 0.0, 5.0],
    "A3": [0.23146, 1312.9461, 3.0, 0.0, 15.0],
})


def _rank(raw, anchors=A):
    return rank_matrix(raw, anchors, reference_weights(), n_scenario_cells=131)


def test_dominating_alternative_is_first_in_every_method():
    r = _rank(DOWNTOWN, scales.Anchors(qos_headroom=0.239, resource_prb=1667.9))
    assert r.nondominated == ("A1:s04",)
    for results in (r.reference, r.entropy, r.anchors_sensitivity):
        for m in results.values():
            assert m.firsts == ("A1:s04",)
    assert r.reference["vikor"].compromise == ("A1:s04",)
    assert r.outside == {"A2:s04": (Criterion.RESOURCE_COST,)}  # 2 374 PRB > B


def test_fixed_mavt_order_does_not_change_when_an_option_is_added():
    two = _raw({"x": [0.10, 200, 3.0, 0.0, 15.0], "y": [0.20, 600, 4.0, 0.01, 5.0]})
    three = pd.concat([two, _raw({"z": [0.29, 0.0, 7.0, -0.2, 0.0]})])
    s2, s3 = _rank(two).reference["mavt"].scores, _rank(three).reference["mavt"].scores
    assert s3[:2] == pytest.approx(s2)  # as âncoras não dependem das opções
    # a soma relativa (min–max no pedido) pode inverter a ordem: é o efeito que se quer medir
    assert _rank(two).reference["relativa"].scores.tolist() != pytest.approx(
        _rank(three).reference["relativa"].scores[:2].tolist())


def test_constant_columns_leave_the_relative_methods_and_weights_renormalise():
    raw = _raw({"x": [0.1, 100, 4.0, 0.0, 5.0], "y": [0.2, 300, 4.0, 0.0, 5.0]})
    r = _rank(raw)
    assert r.active == (Criterion.QOS_FIT, Criterion.RESOURCE_COST)
    # relativa: x é melhor em recursos (1, 0) e y em QoS (0, 1), com pesos 0,5/0,5
    assert r.reference["relativa"].scores == pytest.approx([0.5, 0.5])
    assert r.reference["relativa"].firsts == ("x", "y")  # empate preservado
    assert r.reference["mavt"].firsts in (("x",), ("y",))  # o MAVT fixo mantém os cinco pesos


def test_physically_equal_values_give_a_general_tie():
    raw = _raw({"x": [0.1, 100, 4.0, 0.0, 5.0], "y": [0.1, 100, 4.0, 0.0, 5.0]})
    r = _rank(raw)
    assert r.active == () and r.entropy is None
    for m in METHODS:
        assert r.reference[m].firsts == ("x", "y")
    assert r.reference["vikor"].compromise == ("x", "y") and "empate geral" in r.reference["vikor"].reason


def test_entropy_weights_are_mixed_half_and_half():
    raw = _raw({"x": [0.1, 100, 4.0, 0.0, 5.0], "y": [0.2, 300, 4.0, 0.0, 5.0]})
    r = _rank(raw)
    assert r.entropy_weights[Criterion.ISOLATION] == 0 and r.entropy_weights[Criterion.SLA_RISK] == 0
    assert sum(r.entropy_weights.values()) == pytest.approx(1)


def test_values_and_raw_are_both_kept():
    r = _rank(DOWNTOWN)
    assert r.raw.loc["A3", Criterion.DEPLOYMENT_TIME] == 15
    assert r.values.loc["A3", Criterion.DEPLOYMENT_TIME] == pytest.approx(1 - 15 / 90)
