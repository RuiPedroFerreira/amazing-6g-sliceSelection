"""Sessão de operador: escolher primeiro, ver a recomendação depois.

O operador recebe cada caso de compromisso cego (pedido, prioridades e opções viáveis) e
regista a escolha, a restrição decisiva, o compromisso que pesou mais e a informação que lhe
falta. Gravada uma resposta, passa ao caso seguinte sem ver nada. A recomendação do MAVT, o
voto do Opus e a medição simulada a duas horas só se revelam, para os cinco casos de uma vez,
depois da última resposta: uma revelação a meio podia influenciar os casos seguintes. Cada sessão fica num ficheiro JSONL próprio, com o
SHA-256 da versão dos casos que o operador recebeu e o instante de cada evento.
"""

import csv
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

# T21-8 e T22-4: divergências entre o MAVT e o Opus. Os outros três: concordância com um
# critério crítico que decide de forma clara.
CASES = ("T21-8", "T22-4", "T20-11", "T21-7", "T22-7")
TEXT_FIELDS = ("decisive_constraint", "tradeoff", "missing_info")
MAX_TEXT = 2000
SESSION_ID = re.compile(r"[a-f0-9]{32}")


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Packet:
    """Casos cegos, resultados emparelhados e voto do Opus de uma versão do pacote."""

    def __init__(self, folder: Path, cases=CASES):
        raw = (folder / "cases.json").read_bytes()
        self.folder = folder
        self.sha256 = hashlib.sha256(raw).hexdigest()
        by_id = {c["case"]: c for c in json.loads(raw)}
        missing = [c for c in cases if c not in by_id]
        if missing:
            raise ValueError(f"Casos ausentes do pacote: {missing}")
        self.order = tuple(cases)
        self.cases = {c: by_id[c] for c in cases}
        outcomes = {o["case"]: o for o in json.loads((folder / "outcomes.json").read_text())}
        self.outcomes = {c: outcomes[c] for c in cases}
        with (folder / "ai-review" / "ai-ballot.csv").open(newline="") as stream:
            self.opus = {row["case"]: row for row in csv.DictReader(stream)}

    def choices(self, case_id):
        return [o["id"] for o in self.cases[case_id]["options"]] + ["reject"]

    def reveal(self, case_id):
        outcome = self.outcomes[case_id]
        opus = self.opus.get(case_id)
        return dict(
            case=case_id,
            mavt_firsts=outcome["mavt_firsts"],
            opus=dict(choice=opus["choice"], reason=opus["reason"],
                      missing_preference=opus.get("missing_preference", "")) if opus else None,
            paired=outcome["paired"],
        )


class Sessions:
    def __init__(self, packet: Packet, directory: Path):
        self.packet = packet
        self.directory = directory

    def _path(self, sid):
        if not SESSION_ID.fullmatch(sid or ""):
            raise KeyError(sid)
        path = self.directory / f"{sid}.jsonl"
        if not path.is_file():
            raise KeyError(sid)
        return path

    def _append(self, sid, event):
        with (self.directory / f"{sid}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")

    def events(self, sid):
        with self._path(sid).open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream if line.endswith("\n")]

    def start(self, alias=""):
        alias = str(alias).strip()[:80]
        self.directory.mkdir(parents=True, exist_ok=True)
        sid = uuid4().hex
        self._append(sid, dict(event="start", at=now(), alias=alias,
                               packet=self.packet.folder.name, packet_sha256=self.packet.sha256,
                               cases=list(self.packet.order)))
        return sid

    def state(self, sid):
        events = self.events(sid)
        start = events[0]
        if start["packet_sha256"] != self.packet.sha256:
            raise ValueError("A sessão foi iniciada com outra versão dos casos")
        answers = {e["case"]: e for e in events if e["event"] == "answer"}
        pending = [c for c in start["cases"] if c not in answers]
        state = dict(id=sid, alias=start["alias"], packet=start["packet"], started_at=start["at"],
                     total=len(start["cases"]), answered=len(answers),
                     next=pending[0] if pending else None)
        if not pending:
            state["results"] = [dict(answer=answers[c], reveal=self.packet.reveal(c)) for c in start["cases"]]
        return state

    def show(self, sid):
        """Devolve o caso seguinte, cego, e regista o instante em que foi mostrado."""
        state = self.state(sid)
        case_id = state["next"]
        if case_id is None:
            return None
        shown = any(e["event"] == "shown" and e["case"] == case_id for e in self.events(sid))
        if not shown:
            self._append(sid, dict(event="shown", at=now(), case=case_id))
        return dict(case=self.packet.cases[case_id], position=state["answered"] + 1,
                    total=state["total"])

    def answer(self, sid, case_id, choice, **fields):
        state = self.state(sid)
        if case_id != state["next"]:
            raise ValueError("Só se responde ao caso apresentado, uma vez")
        if not any(e["event"] == "shown" and e["case"] == case_id for e in self.events(sid)):
            raise ValueError("O caso ainda não foi apresentado")
        if choice not in self.packet.choices(case_id):
            raise ValueError("Escolha fora das opções do caso")
        texts = {k: str(fields.get(k, "")).strip() for k in TEXT_FIELDS}
        if not texts["decisive_constraint"] or not texts["tradeoff"]:
            raise ValueError("Indica a restrição decisiva e o compromisso")
        if any(len(v) > MAX_TEXT for v in texts.values()):
            raise ValueError("Texto demasiado longo")
        self._append(sid, dict(event="answer", at=now(), case=case_id, choice=choice, **texts))
        return self.state(sid)

    def ballot_csv(self, sid):
        start = self.events(sid)[0]
        out = io.StringIO()
        writer = csv.DictWriter(out, ("case", "choice", *TEXT_FIELDS, "shown_at", "answered_at",
                                      "packet", "packet_sha256"), lineterminator="\n")
        writer.writeheader()
        shown = {}
        for e in self.events(sid):
            if e["event"] == "shown":
                shown.setdefault(e["case"], e["at"])
            elif e["event"] == "answer":
                writer.writerow(dict(case=e["case"], choice=e["choice"],
                                     **{k: e[k] for k in TEXT_FIELDS}, shown_at=shown.get(e["case"]),
                                     answered_at=e["at"], packet=start["packet"],
                                     packet_sha256=start["packet_sha256"]))
        return out.getvalue()
