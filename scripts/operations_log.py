"""Registo de operação só de leitura: recomendação, ação tomada e SLA observado.

Para cada pedido de uma execução do monitor regista, separadamente:
- a recomendação e quem a fez (a política);
- a ação efetivamente tomada e quem a escolheu (nesta PoC, a política automática; uma
  ação recusada pela admissão fica como recusa);
- cada medição de SLA do serviço, com três instantes: quando foi medida (tempo simulado),
  quando ficou disponível na fonte e quando o monitor a consultou e registou. Os dois últimos
  usam o mesmo relógio; a diferença é o tempo que a medição esperou pela consulta (com a
  página fechada, pode ser muito maior que o atraso da fonte). Registos anteriores a esta
  distinção não têm a disponibilidade: fica desconhecida (``None``).

A telemetria chega por um adaptador de leitura. ``SimulatorTelemetry`` lê as medições que o
simulador grava e só as entrega ``delay_s`` segundos depois de gravadas, para imitar uma
fonte real com atraso. Outra fonte pode substituí-la, desde que tenha ``source`` e
``deliver(events, now)``. Nada aqui atua na rede.
"""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

POLICY_NAMES = {"mavt": "MAVT", "create": "Criar sempre", "reuse": "Reutilizar sempre",
                "rules": "Regras", "sonnet": "Sonnet", "entropy": "MAVT + entropia"}
MEASUREMENTS = ("telemetry", "observation")
LOCK = threading.Lock()  # the monitor serves concurrent polls of the same run


def wall(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


class SimulatorTelemetry:
    """Adaptador de leitura alimentado pelo simulador, com atraso configurável (segundos)."""

    source = "Simulador"

    def __init__(self, delay_s: float = 20.0):
        if delay_s < 0:
            raise ValueError("O atraso não pode ser negativo")
        self.delay_s = float(delay_s)

    def available_at(self, event):
        """Instante (relógio do monitor, s) em que a medição fica disponível."""
        return event["recorded_at"] + self.delay_s

    def available(self, event, now):
        return self.available_at(event) <= now

    def deliver(self, events, now):
        """Medições já disponíveis e passos com medições ainda em trânsito."""
        delivered, pending = [], set()
        for event in events:
            if event.get("phase") != "telemetry":
                continue
            if self.available(event, now):
                delivered.append(event)
            else:
                pending.add(event["step"])
        return delivered, pending

    def withhold(self, events, now):
        """A mesma regra para a vista bruta da execução: medições em trânsito não aparecem."""
        return [e for e in events if e.get("phase") not in MEASUREMENTS or self.available(e, now)]


class OperationsLog:
    def __init__(self, directory: Path, run_id: str, telemetry):
        self.path = directory / f"{run_id}.jsonl"
        self.telemetry = telemetry

    def records(self):
        if not self.path.is_file():
            return []
        with self.path.open(encoding="utf-8") as stream:
            return [json.loads(line) for line in stream if line.endswith("\n")]

    def _append(self, items):
        if not items:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as stream:
            for item in items:
                stream.write(json.dumps(item, ensure_ascii=False) + "\n")

    def sync(self, meta, events, now):
        """Acrescenta as decisões novas e as medições que já chegaram; devolve a vista."""
        with LOCK:
            return self._sync(meta, events, now)

    def _sync(self, meta, events, now):
        known = self.records()
        decided = {r["step"] for r in known if r["record"] == "decision"}
        measured = {(r["step"], r["measured_at"]) for r in known if r["record"] == "sla"}
        policy = meta.get("policy")
        targets, new = {}, []
        for event in events:
            if event.get("phase") != "decision":
                continue
            step = event["step"]
            service = (event.get("target") or "").split("/")[-1] or None
            targets[step] = service if event.get("accepted") else None
            if step not in decided:
                name = POLICY_NAMES.get(policy, policy)
                new.append(dict(record="decision", step=step, request=event.get("target"),
                                service=service, simulated_time=event.get("time"),
                                recommendation=event.get("choice"), recommended_by=name,
                                action=event.get("choice") if event.get("accepted") else "reject",
                                chosen_by=f"Política automática ({name})",
                                reason=event.get("reason"), decided_at=wall(event["recorded_at"])))
        delivered, pending = self.telemetry.deliver(events, now)
        for event in delivered:
            step, service = event["step"], targets.get(event["step"])
            if service is None or (step, event["time"]) in measured:
                continue
            value = (event.get("services") or {}).get(service)
            if value is None:
                continue
            measured.add((step, event["time"]))
            new.append(dict(record="sla", step=step, service=service, measured_at=event["time"],
                            available_at=wall(self.telemetry.available_at(event)),
                            received_at=wall(now), p90=value.get("p90"), violation=value.get("violation"),
                            source=self.telemetry.source))
        self._append(new)
        return self.view(pending, finished=meta.get("status") in ("finish", "error", "interrupted"))

    def view(self, pending=(), finished=False):
        rows = {}
        for r in self.records():
            if r["record"] == "decision":
                rows[r["step"]] = dict(r, sla=[])
        for r in self.records():
            if r["record"] == "sla" and r["step"] in rows:
                rows[r["step"]]["sla"].append(dict({"available_at": None}, **r))
        for step, row in rows.items():
            installed = row["action"] != "reject" and row["service"]
            if not installed:
                row["telemetry"] = "sem serviço"
            elif step in pending or (not row["sla"] and not finished):
                row["telemetry"] = "a aguardar"
            else:
                row["telemetry"] = "recebida" if row["sla"] else "sem medição"
        return [rows[s] for s in sorted(rows)]
