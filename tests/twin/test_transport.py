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


def test_predicted_transport_is_the_mixture_of_healthy_flows():
    # fluxos iguais: a mistura é o próprio fluxo, mediana = 0,5 × orçamento
    rows = pd.DataFrame([_flow(2.0) for _ in range(5)])
    p50, p90 = TransportShape.from_flows(rows).predict(SliceType.EMBB, 9)
    assert p50 == pytest.approx(0.5 * 5.0)
    assert p90 == pytest.approx(0.5 * 5.0 * 1.2)


def test_mixture_p90_sees_the_tail_that_the_median_ratio_ignores():
    # 1 fluxo em 5 com cauda longa: a razão mediana não o vê, a mistura de 9 células vê
    rows = [_flow(1.0, ratio=1.2) for _ in range(4)] + [_flow(1.0, ratio=20.0)]
    shape = TransportShape.from_flows(pd.DataFrame(rows))
    assert shape.ratios["eMBB"][1] == pytest.approx(1.2)
    p50, p90 = shape.predict(SliceType.EMBB, 9)
    assert p90 > 1.15 * 0.5 * 5.0 * 1.2
    assert shape.predict(SliceType.EMBB, 25)[1] != p90  # tamanhos calculados à parte


def test_mixture_quantiles_match_the_exact_mixture():
    import numpy as np

    from slicesel.twin.delay import lognormal_from_percentiles, mixture_quantile
    from slicesel.twin.transport import mixture_quantiles

    p50 = np.array([[1.0, 2.0, 3.0]])
    p90 = np.array([[1.5, 9.0, 3.3]])
    exact = mixture_quantile([(1, lognormal_from_percentiles(a, b)) for a, b in zip(p50[0], p90[0])], 0.9)
    assert mixture_quantiles(p50, p90, 0.9)[0] == pytest.approx(exact, rel=1e-9)


def test_predict_uses_the_real_number_of_cells():
    import numpy as np

    shape = TransportShape.from_flows(_flows())
    # uma célula: a mistura é um só fluxo; o p90 previsto é a mediana dos p90 dos fluxos
    p90s = np.sort(shape.healthy[shape.healthy.slice_type == "eMBB"].p90n.to_numpy())
    one = shape.predict(SliceType.EMBB, 1)
    assert one != shape.predict(SliceType.EMBB, 9)
    assert p90s[0] <= one[1] / shape.scale_rule(SliceType.EMBB)[0] <= p90s[-1]
    assert shape.predict(SliceType.EMBB, 131) != shape.predict(SliceType.EMBB, 25)
    assert 131 in shape.mixture["eMBB"]  # fica em cache


def test_extra_sizes_do_not_depend_on_the_order_of_requests():
    a, b = TransportShape.from_flows(_flows()), TransportShape.from_flows(_flows())
    first = a.predict(SliceType.EMBB, 4)
    b.predict(SliceType.EMBB, 2), b.predict(SliceType.EMBB, 7)
    assert b.predict(SliceType.EMBB, 4) == first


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
    loaded = TransportShape.load(tmp_path / "t.csv.gz")
    assert loaded.predict(SliceType.EMBB, 9) == pytest.approx(shape.predict(SliceType.EMBB, 9))


def test_flows_concatenated_from_several_samples_have_repeated_index():
    flows = pd.concat([_flows(), _flows()])  # índice 0..3 duas vezes
    shape = TransportShape.from_flows(flows)
    assert len(shape.healthy) == 6 and sorted(shape.healthy.p50n.unique()) == pytest.approx([0.5, 1.0, 1.5])


def test_p_exceed_is_the_fraction_of_replicates_above_the_threshold():
    import numpy as np

    rows = [_flow(1.0, ratio=1.2) for _ in range(4)] + [_flow(1.0, ratio=20.0)]
    shape = TransportShape.from_flows(pd.DataFrame(rows))
    replicates = np.array(shape.mixture["eMBB"][9][2]) * 0.5 * 5.0
    p50, p90 = shape.predict(SliceType.EMBB, 9)
    assert p90 == pytest.approx(np.median(replicates))  # estimativa pontual continua a mediana
    assert 0 < shape.p_exceed(SliceType.EMBB, 9, p90) <= 0.5  # estritamente acima da mediana
    threshold = float(np.quantile(replicates, 0.8))
    assert shape.p_exceed(SliceType.EMBB, 9, threshold) == pytest.approx(np.mean(replicates > threshold))
    assert shape.p_exceed(SliceType.EMBB, 9, 1e9) == 0.0
    assert shape.p_exceed(SliceType.EMBB, 9, 0.0) == 1.0  # o rádio já gastou a latência toda


def test_scale_keeps_the_median_rule_when_the_p90_fits_the_budget():
    # razão 1,2: com mediana = 0,5 × 5 ms, o p90 da mistura (3 ms) cabe nos 5 ms
    shape = TransportShape.from_flows(pd.DataFrame([_flow(2.0) for _ in range(5)]))
    assert shape.scale_rule(SliceType.EMBB) == (pytest.approx(0.5 * 5.0), "mediana")


def test_scale_caps_the_mixture_p90_at_the_budget():
    # cauda longa: pela mediana o p90 de 9 células passaria os 5 ms; a escala põe-no nos 5 ms
    rows = [_flow(1.0, ratio=1.2) for _ in range(3)] + [_flow(1.0, ratio=20.0) for _ in range(2)]
    shape = TransportShape.from_flows(pd.DataFrame(rows))
    scale, rule = shape.scale_rule(SliceType.EMBB)
    assert rule == "p90" and scale < 0.5 * 5.0
    assert shape.predict(SliceType.EMBB, 9)[1] == pytest.approx(5.0)
    assert shape.predict(SliceType.EMBB, 9)[0] < 0.5 * 5.0  # a mediana fica abaixo de metade do orçamento


def test_generator_and_predictor_share_the_scale():
    import numpy as np

    rows = [_flow(1.0, ratio=1.2) for _ in range(4)] + [_flow(1.0, ratio=20.0)]
    shape = TransportShape.from_flows(pd.DataFrame(rows))
    scale, _ = shape.scale_rule(SliceType.EMBB)
    drawn = {round(shape.sample(SliceType.EMBB, np.random.default_rng(i))[1], 9) for i in range(30)}
    assert drawn == {round(scale * 1.2, 9), round(scale * 20.0, 9)}


def test_transport_risk_combines_healthy_exceedance_with_independent_cell_losses():
    from unittest.mock import patch

    shape = TransportShape.from_flows(_flows()).with_p_lost({"eMBB": .1})
    with patch.object(TransportShape, "p_exceed", return_value=.2):
        assert shape.risk_index("eMBB", 3, 10) == pytest.approx(1 - .8 * .9**3)
