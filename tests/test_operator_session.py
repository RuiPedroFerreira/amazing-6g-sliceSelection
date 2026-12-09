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


def test_case_is_blind_until_the_answer_is_recorded(sessions):
    sid = sessions.start("op-1")
    shown = sessions.show(sid)
    case = shown["case"]
    assert case["case"] == "T21-8" and (shown["position"], shown["total"]) == (1, 5)
    text = json.dumps(shown, ensure_ascii=False)
    assert "mavt" not in text.lower() and "paired" not in text and "opus" not in text.lower()
    assert sessions.state(sid)["answered"] == []
    reveal = answer(sessions, sid, "T21-8", "A3")
    assert reveal["mavt_firsts"] == ["A1:s02"] and reveal["opus"]["choice"] == "A3"
    assert set(reveal["paired"]) == set(sessions.packet.choices("T21-8"))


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
