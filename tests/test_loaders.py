"""Carregadores, com amostras sintéticas (nenhum dado real vai para o Git)."""

import io
import json
import tarfile
import zipfile
from datetime import timedelta

import pandas as pd
import pytest

from slicesel.datasets import caif, milan, milan_post, orion, udg
from slicesel.intent.request import ChangeType, IntentRequest, Metric
from slicesel.nest.schema import SliceType


def test_orion_maps_urrlc_label_to_urllc(tmp_path):
    path = tmp_path / "orion.csv"
    path.write_text(
        "intent_id;slice_type;intent\n1;eMBB;Create a, b.\n2;uRRLC;Deploy c.\n3;mMTC;Set d.\n",
        encoding="utf-8",
    )
    df = orion.load_orion(path)
    assert list(df.columns) == ["intent_id", "slice_type", "raw_label", "text"]
    assert list(df.slice_type) == [SliceType.EMBB, SliceType.URLLC, SliceType.MMTC]
    assert df.raw_label[1] == "uRRLC"
    assert df.text[0] == "Create a, b."


def test_orion_rejects_unknown_label(tmp_path):
    path = tmp_path / "orion.csv"
    path.write_text("intent_id;slice_type;intent\n1;V2X;x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="V2X"):
        orion.load_orion(path)


def _caif_case(condition="IncreasePercent", period="30 minutes", turns=("a", "b")):
    return {
        "id": "sla_slice_01",
        "conversation": list(turns),
        "expected_intent": {
            "IntentSpecification": "slaSliceSpec",
            "characteristics": {
                "TargetCondition": condition,
                "TargetValue": "5%",
                "Period": period,
                "TargetScope": "Cell_1_Slice_2",
                "ServiceExperience": "dlThroughput",
            },
        },
    }


def test_caif_normalises_expected_intent_into_intent_request_fields(tmp_path):
    # os ids repetem-se entre ficheiros: o uid distingue-os
    for shots, period in ((1, "10 minutes"), (2, "30 minutes")):
        case = _caif_case(period=period, turns=["t"] * shots)
        (tmp_path / f"INFOCOM_TestCase_{shots}Shot.json").write_text(json.dumps([case]))
    df = caif.load_caif(tmp_path)
    assert list(df.uid) == ["1shot/sla_slice_01", "2shot/sla_slice_01"]
    assert list(df.shots) == [1, 2]
    assert df.conversation[1] == ("t", "t")
    row = df.iloc[0]
    request = IntentRequest(
        kind="modify",
        target_slice_id=row.target_slice_id,
        target_cell_id=row.target_cell_id,
        metric=row.metric,
        change_type=row.change_type,
        value=row.value,
        deadline=row.deadline,
    )
    assert (request.target_slice_id, request.target_cell_id) == ("2", 1)
    assert request.metric is Metric.DL_THROUGHPUT_MBPS
    assert request.change_type is ChangeType.INCREASE_PERCENT
    assert request.value == 5.0
    assert request.deadline == timedelta(minutes=10)


def test_caif_rejects_unknown_condition(tmp_path):
    (tmp_path / "INFOCOM_TestCase_1Shot.json").write_text(json.dumps([_caif_case("Double")]))
    with pytest.raises(ValueError, match="Double"):
        caif.load_caif(tmp_path)


def test_caif_without_files_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        caif.load_caif(tmp_path)


def test_milan_sums_country_codes_per_cell_and_time(tmp_path):
    t0 = 1383519600000  # 2013-11-03 23:00 UTC
    rows = [
        (1, t0, 0, "", "", "", "", ""),
        (1, t0, 39, "1.0", "2.0", "", "", "10.0"),
        (1, t0, 33, "0.5", "", "", "", "2.5"),
        (2, t0, 39, "", "", "3.0", "4.0", ""),
        (1, t0 + 600000, 39, "", "", "", "", "7.0"),
    ]
    path = tmp_path / "sms-call-internet-mi-2013-11-04.txt"
    path.write_text("".join("\t".join(map(str, r)) + "\n" for r in rows))
    # chunksize=2 parte o mesmo (célula, instante) por blocos diferentes
    df = milan.load_milan(tmp_path, chunksize=2)
    assert list(df.columns) == [
        "cell_id", "time", "sms_in", "sms_out", "call_in", "call_out", "internet",
    ]
    assert len(df) == 3
    first = df.iloc[0]
    assert (first.cell_id, first.sms_in, first.sms_out, first.internet) == (1, 1.5, 2.0, 12.5)
    assert first.time == pd.Timestamp("2013-11-03T23:00:00Z")
    assert first.call_in == 0.0  # sem registo = sem atividade
    only = milan.load_milan(tmp_path, cells=[2])
    assert list(only.cell_id) == [2] and only.call_out.iloc[0] == 4.0


def test_milan_parallel_read_equals_serial(tmp_path):
    t0 = 1383519600000
    for day, offset in (("04", 0), ("05", 86_400_000)):
        rows = [(c, t0 + offset + 600000 * k, cc, "0.1", "", "1.5", "", f"{c * k + 0.3}")
                for c in (1, 2, 3) for k in range(3) for cc in (39, 33)]
        (tmp_path / f"sms-call-internet-mi-2013-11-{day}.txt").write_text(
            "".join("\t".join(map(str, r)) + "\n" for r in rows))
    serial = milan.load_milan(tmp_path, chunksize=4)
    pd.testing.assert_frame_equal(milan.load_milan(tmp_path, chunksize=4, workers=2), serial)
    assert len(serial) == 18


def test_milan_without_files_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        milan.load_milan(tmp_path)


def test_grid_gives_centroid_per_cell(tmp_path):
    ring = [[9.0, 45.0], [9.002, 45.0], [9.002, 45.001], [9.0, 45.001], [9.0, 45.0]]
    path = tmp_path / "milano-grid.geojson"
    path.write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "properties": {"cellId": 7},
            "geometry": {"type": "Polygon", "coordinates": [ring]},
        }],
    }))
    df = milan.load_grid(path)
    assert list(df.cell_id) == [7]
    assert df.lon[0] == pytest.approx(9.001) and df.lat[0] == pytest.approx(45.0005)
    assert len(df.polygon[0]) == 5


def test_milan_post_reads_all_columns(tmp_path):
    path = tmp_path / "output-step-bsId_1-x.csv"
    path.write_text("bsId,episode,step,loadInt,schedInt,bsCap,rejectRate\n1,0,0,9.4,4.9,33.9,0\n")
    df = milan_post.load_milan_post(path)
    assert df.bsCap[0] == 33.9 and len(df) == 1


def test_milan_post_requires_expected_columns(tmp_path):
    path = tmp_path / "x.csv"
    path.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError, match="bsCap"):
        milan_post.load_milan_post(path)


def _udg_zip(path, stability, flow=None):
    """2 nós, 3 amostras; um fluxo eMBB de 0 para 1."""
    empty = "0,0,0,-1,-1,-1,-1,-1,-1,-1,-1"
    flow = flow or "18000,1500,2,0.025,-3.7,0.021,0.023,0.025,0.027,0.028,0.000007"
    result = f"1500,2,0.025|{empty};{flow};{empty};{empty};\n"
    root = "results_x_0_2"
    members = {
        "input_files.txt": "".join(f"{i};graph_{i}.txt;routing_{i}.txt;slices_{i}.json;\n" for i in range(3)),
        "linkUsage.txt": "-1;\n" * 3,
        "simulationResults.txt": result * 3,
        "stability.txt": "".join(f"5000;0.0007;{s};Mem(KB):1;Time(s):1\n" for s in stability),
        "traffic.txt": "x\n" * 3,
    }
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode="w:gz") as tar:
        for name, text in members.items():
            info = tarfile.TarInfo(f"{root}/{name}")
            info.size = len(text.encode())
            tar.addfile(info, io.BytesIO(text.encode()))
    slices = [{
        "number": 0, "type": "eMBB", "delta": 0.4,
        "flows": [{"origin_node": 0, "destination": 1, "origin_node_antenna": 1,
                   "path": "[0, 1]", "bandwidth": 18000000, "traffic_string": "0"}],
    }]
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(f"p/{root}.tar.gz", tar_bytes.getvalue())
        for i in range(3):
            z.writestr(f"p/slices/slices_{i}.json", json.dumps(slices))


def test_udg_yields_one_row_per_slice_flow_and_skips_unstable_samples(tmp_path):
    path = tmp_path / "s.zip"
    _udg_zip(path, ["OK", "MEM_ERR", "OK"])
    samples = list(udg.iter_udg_samples(path))
    assert [s.sample_id for s in samples] == ["results_x_0_2/0", "results_x_0_2/2"]
    sample = samples[0]
    assert sample.n_nodes == 2
    row = sample.flows.iloc[0]
    assert (row.slice_id, row.slice_type, row.src, row.dst) == (0, SliceType.EMBB, 0, 1)
    assert row.path == (0, 1)
    assert row.bandwidth_bps == 18_000_000 and row.delta == 0.4
    assert (row.pkts_gen, row.pkts_drop) == (1500, 2)
    assert (row.delay_avg_s, row.delay_p50_s, row.delay_p90_s) == (0.025, 0.025, 0.028)
    assert row.jitter_s2 == 0.000007


def test_udg_limit(tmp_path):
    path = tmp_path / "s.zip"
    _udg_zip(path, ["OK", "OK", "OK"])
    assert len(list(udg.iter_udg_samples(path, limit=2))) == 2


def test_udg_flow_without_result_is_an_error(tmp_path):
    path = tmp_path / "s.zip"
    _udg_zip(path, ["OK", "OK", "OK"])
    with zipfile.ZipFile(path) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    bad = json.loads(entries["p/slices/slices_0.json"])
    bad[0]["flows"][0].update(origin_node=1, destination=0)
    entries["p/slices/slices_0.json"] = json.dumps(bad).encode()
    with zipfile.ZipFile(path, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    with pytest.raises(ValueError, match="sem resultado"):
        list(udg.iter_udg_samples(path))


def test_udg_flow_with_total_loss_is_kept_without_delay(tmp_path):
    path = tmp_path / "s.zip"
    lost = "18000,1500.29,1500.28,-1,-1,-1,-1,-1,-1,-1,-1"
    _udg_zip(path, ["OK", "OK", "OK"], flow=lost)
    row = next(udg.iter_udg_samples(path)).flows.iloc[0]
    assert (row.pkts_gen, row.pkts_drop) == (1500.29, 1500.28)
    assert row[["delay_avg_s", "delay_p50_s", "delay_p90_s", "jitter_s2"]].isna().all()
