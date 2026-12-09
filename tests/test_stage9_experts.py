from pathlib import Path

import pytest


@pytest.fixture
def experts(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import stage9_experts

    return stage9_experts


def test_agreement_summary_corrects_for_chance_with_case_specific_options(experts):
    rows = [
        dict(viable=0, exact=True, in_firsts=True),   # only "reject": chance 1
        dict(viable=1, exact=True, in_firsts=True),   # option or reject: chance 1/2
        dict(viable=3, exact=False, in_firsts=True),  # 3 options + reject: chance 1/4
        dict(viable=3, exact=True, in_firsts=True),
    ]
    s = experts.summarise(rows)
    assert s["all"]["cases"] == 4 and s["all"]["exact"] == 3
    assert s["all"]["chance"] == pytest.approx((1 + .5 + .25 + .25) / 4)
    assert s["all"]["kappa"] == pytest.approx((.75 - .5) / (1 - .5))
    assert s["two_or_more_viable"]["cases"] == 2
    assert s["two_or_more_viable"]["kappa"] == pytest.approx((.5 - .25) / .75)
    assert s["two_or_more_viable"]["in_firsts"] == 2


def test_agreement_summary_without_informative_cases(experts):
    s = experts.summarise([dict(viable=0, exact=True, in_firsts=True)])
    assert s["all"]["kappa"] is None and s["two_or_more_viable"]["cases"] == 0
