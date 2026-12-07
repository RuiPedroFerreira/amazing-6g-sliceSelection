def test_benchmark_counts_rejections_and_separates_template_families(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from stage6_cases import generated
    from stage6_report import evaluate

    dev, test = list(generated("dev")), list(generated("test"))
    assert not {c.family for c in dev} & {c.family for c in test}
    assert not {c.turns for c in dev} & {c.turns for c in test}
    assert len({(c.source, c.uid) for c in test}) == 24

    def reject(turns, *, now):
        raise ValueError("Missing metric")

    result, = evaluate(reject, test[:1])
    assert not result["exact"] and not any(result["fields"].values())


def test_admission_split_scores_defaults_and_equal_but_explicit_values(monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from stage6_cases import cases

    briefs = list(cases("admission"))
    assert len(briefs) == len({case.uid for case in briefs}) == 12
    assert {case.family for case in briefs} == {"admission-briefs-v1"}
    assert all(case.expected["kind"] == "new" for case in briefs)
    by_id = {case.uid: case.expected for case in briefs}
    for uid, explicit in (("brief-03", {"area", "availability_pct", "max_devices"}),
                          ("brief-10", {"area", "availability_pct", "priority", "isolation"})):
        assumed = {a["field"] for a in by_id[uid]["nest.assumed"]}
        assert assumed.isdisjoint(explicit)
        assert "time_window" in assumed
    assert "area" in {a["field"] for a in by_id["brief-12"]["nest.assumed"]}
    assert by_id["brief-09"]["nest.area"] == [601, 602]
