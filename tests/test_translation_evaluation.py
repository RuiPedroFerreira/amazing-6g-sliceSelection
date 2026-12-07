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
