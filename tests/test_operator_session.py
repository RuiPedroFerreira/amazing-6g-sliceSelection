import csv
import io
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def sessions(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import operator_session
    from stage9_sequence import TRADEOFFS_PACKET

    packet = operator_session.Packet(ROOT / "reports" / TRADEOFFS_PACKET)
    return operator_session.Sessions(packet, tmp_path)


def answer(s, sid, case, choice=None):
    return s.answer(sid, case, choice or s.packet.choices(case)[0],
                    decisive_constraint="isolamento crítico", tradeoff="PRB contra isolamento",
                    missing_info="valor de um PRB")


LEAKS = ("mavt", "opus", "paired", "reveal", "results", "target_p90")


def assert_blind(payload):
    text = json.dumps(payload, ensure_ascii=False).lower()
    assert not any(word in text for word in LEAKS), text


def test_nothing_is_revealed_until_the_last_answer_even_when_resuming(sessions):
    sid = sessions.start("op-1")
    shown = sessions.show(sid)
    assert shown["case"]["case"] == "T21-8" and (shown["position"], shown["total"]) == (1, 5)
    assert_blind(shown)
    for position, case in enumerate(sessions.packet.order[:4], start=1):
        if position > 1:
            assert_blind(sessions.show(sid))
        progress = answer(sessions, sid, case, "A3" if case == "T21-8" else None)
        assert_blind(progress)
        assert progress["answered"] == position and progress["next"] == sessions.packet.order[position]
        # Resuming mid-session (a new Sessions object reads the same file) shows only progress.
        resumed = type(sessions)(sessions.packet, sessions.directory)
        assert_blind(resumed.state(sid))
        assert resumed.state(sid)["answered"] == position
    last = sessions.packet.order[4]
    assert sessions.show(sid)["case"]["case"] == last
    final = answer(sessions, sid, last)
    assert final["next"] is None and [r["answer"]["case"] for r in final["results"]] == list(sessions.packet.order)
    first = final["results"][0]
    assert first["answer"]["choice"] == "A3"
    assert first["reveal"]["mavt_firsts"] == ["A1:s02"] and first["reveal"]["opus"]["choice"] == "A3"
    assert set(first["reveal"]["paired"]) == set(sessions.packet.choices("T21-8"))
    assert sessions.state(sid)["results"] == final["results"]


def test_answers_follow_the_order_once_and_only_after_showing(sessions):
    sid = sessions.start()
    with pytest.raises(ValueError, match="apresentado"):
        answer(sessions, sid, "T21-8")
    sessions.show(sid)
    with pytest.raises(ValueError, match="apresentado"):
        answer(sessions, sid, "T22-4")
    with pytest.raises(ValueError, match="fora das opções"):
        answer(sessions, sid, "T21-8", "A9")
    with pytest.raises(ValueError, match="restrição decisiva"):
        sessions.answer(sid, "T21-8", "reject", decisive_constraint=" ", tradeoff="x")
    answer(sessions, sid, "T21-8")
    with pytest.raises(ValueError, match="uma vez"):
        answer(sessions, sid, "T21-8")
    assert sessions.show(sid)["case"]["case"] == "T22-4"


def test_full_session_exports_a_ballot_tied_to_the_packet_version(sessions):
    sid = sessions.start()
    for case in sessions.packet.order:
        assert sessions.show(sid)["case"]["case"] == case
        answer(sessions, sid, case)
    assert sessions.show(sid) is None and sessions.state(sid)["next"] is None
    rows = list(csv.DictReader(io.StringIO(sessions.ballot_csv(sid))))
    assert [r["case"] for r in rows] == list(sessions.packet.order)
    assert {r["packet_sha256"] for r in rows} == {sessions.packet.sha256}
    assert all(r["shown_at"] <= r["answered_at"] for r in rows)


def test_session_refuses_a_changed_packet(sessions):
    sid = sessions.start()
    sessions.packet.sha256 = "0" * 64
    with pytest.raises(ValueError, match="outra versão"):
        sessions.state(sid)


def test_unknown_or_malformed_session_ids(sessions):
    for sid in ("../x", "0" * 32):
        with pytest.raises(KeyError):
            sessions.state(sid)
