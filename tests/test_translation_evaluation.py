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


def test_independent_family_preserves_labels_and_fingerprints_original_bytes(monkeypatch):
    import hashlib
    import json
    from pathlib import Path

    import pytest

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from stage6_freeze import Corpus, fingerprint, reference

    labels = [
        {"kind": "new", "nest": {"slice_type": "eMBB", "max_devices": 100}, "zone": "stadium"},
        {"kind": "modify", "target_slice_id": "s1", "metric": "latency_ms",
         "change_type": "set_absolute", "value": 4},
        {"kind": "clarify", "reason": "The target is ambiguous."},
    ]
    cases = [{"id": str(i), "turns": ["Format check."], "expected": label} for i, label in enumerate(labels)]
    data = json.dumps({"cases": cases}).encode()
    assert fingerprint(data) == (hashlib.sha256(data).hexdigest(), {"new": 1, "modify": 1, "clarify": 1})
    assert fingerprint(data + b"\n")[0] != fingerprint(data)[0]
    new, modify, clarify = [reference(case.expected) for case in Corpus.model_validate_json(data).cases]
    assert {a.field for a in new.nest.assumed}.isdisjoint({"area", "max_devices"})
    assert "time_window" in {a.field for a in new.nest.assumed}
    assert modify.deadline is None
    assert clarify.reason == labels[2]["reason"]
    with pytest.raises(ValueError, match="unique ID"):
        fingerprint(json.dumps({"cases": [cases[0], cases[0]]}).encode())
