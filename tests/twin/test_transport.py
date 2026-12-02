import math

import pandas as pd
import pytest

from slicesel.nest.schema import SliceType
from slicesel.twin.transport import TransportShape


def _flow(p50, drop=0.0, gen=1000.0, ratio=1.2):
    return {"slice_type": "eMBB", "delay_p50_s": p50, "delay_p90_s": p50 * ratio,
            "pkts_gen": gen, "pkts_drop": drop}


def _flows():
    rows = [_flow(d) for d in (1.0, 2.0, 3.0)]  # saudáveis: mediana p50 = 2 → p50n 0.5, 1, 1.5
    rows.append(_flow(500.0, drop=800.0))  # colapso: 80 % de perda, fica fora da forma
    rows.append(_flow(math.nan, drop=1000.0))  # perda total
    return pd.DataFrame(rows)


def test_shape_uses_only_healthy_flows_and_keeps_total_loss_probability():
    shape = TransportShape.from_flows(_flows())
    t = shape.healthy[shape.healthy.slice_type == "eMBB"]
    assert sorted(t.p50n) == pytest.approx([0.5, 1.0, 1.5])
    assert shape.p_lost["eMBB"] == pytest.approx(1 / 5)
    assert shape.healthy_fraction["eMBB"] == pytest.approx(3 / 5)


def test_healthy_threshold_is_one_percent_loss():
    shape = TransportShape.from_flows(pd.DataFrame([_flow(1.0, drop=10.0), _flow(1.0, drop=10.1)]))
    assert len(shape.healthy) == 1


def test_predicted_transport_median_is_half_the_budget():
    shape = TransportShape.from_flows(_flows())
    p50, p90 = shape.predict(SliceType.EMBB)
    assert p50 == pytest.approx(0.5 * 5.0)
    assert p90 == pytest.approx(0.5 * 5.0 * 1.2)


def test_sample_draws_healthy_flows_or_a_total_loss():
    import numpy as np

    shape = TransportShape.from_flows(_flows())
    draws = [shape.sample(SliceType.EMBB, np.random.default_rng(i)) for i in range(300)]
    lost = sum(math.isinf(p90) for _, p90 in draws) / len(draws)
    assert 0.12 < lost < 0.28  # p_lost = 0,2
    finite = {round(p50, 6) for p50, p90 in draws if math.isfinite(p90)}
    assert finite == {1.25, 2.5, 3.75}


def test_csv_round_trip(tmp_path):
    shape = TransportShape.from_flows(_flows())
    shape.save(tmp_path / "t.csv.gz")
    assert TransportShape.load(tmp_path / "t.csv.gz").predict(SliceType.EMBB) == shape.predict(SliceType.EMBB)


def test_flows_concatenated_from_several_samples_have_repeated_index():
    flows = pd.concat([_flows(), _flows()])  # índice 0..3 duas vezes
    shape = TransportShape.from_flows(flows)
    assert len(shape.healthy) == 6 and shape.predict(SliceType.EMBB)[0] == pytest.approx(2.5)
