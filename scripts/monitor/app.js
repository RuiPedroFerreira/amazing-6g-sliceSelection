const byId = (id) => document.getElementById(id);
const names = {
  mavt: "MAVT",
  create: "Criar sempre",
  reuse: "Reutilizar sempre",
  rules: "Regras",
  sonnet: "Sonnet",
  entropy: "MAVT + entropia",
};
const phases = {
  arrival: "Chegada",
  decision: "Decisão",
  observation: "Medição de referência",
  telemetry: "Amostra de SLA",
  reservation: "Reserva",
  finish: "Concluída",
  error: "Erro",
  interrupted: "Interrompida",
  running: "Em execução",
};
let historyRows = [],
  experts = [],
  lastRun = "",
  view = "live";
const escapeText = (value) =>
  String(value ?? "—").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const pct = (n, d) =>
  d
    ? ((100 * n) / d).toLocaleString("pt-PT", { maximumFractionDigits: 1 }) +
      "%"
    : "—";
const shortTime = (iso) =>
  iso
    ? iso.substring(8, 10) +
      "/" +
      iso.substring(5, 7) +
      " " +
      iso.substring(11, 16)
    : "—";
const contractTime = (iso) => iso ? iso.replace("T", " ") : "—";
const option = (value, label) =>
  '<option value="' +
  escapeText(value) +
  '">' +
  escapeText(label) +
  "</option>";
const table = (heads, rows) =>
  '<div class="tablewrap"><table><thead><tr>' +
  heads.map((h) => "<th>" + escapeText(h) + "</th>").join("") +
  "</tr></thead><tbody>" +
  rows
    .map(
      (r) =>
        "<tr>" +
        r.map((v) => "<td>" + escapeText(v) + "</td>").join("") +
        "</tr>",
    )
    .join("") +
  "</tbody></table></div>";
const metrics = (items) =>
  items
    .map(
      ([value, label]) =>
        '<div class="metric"><strong>' +
        escapeText(value) +
        "</strong><small>" +
        escapeText(label) +
        "</small></div>",
    )
    .join("");
const empty = (text) => '<p class="empty">' + escapeText(text) + "</p>";
async function json(url, options) {
  const res = await fetch(url, options);
  const data = await res.json();
  if (!res.ok) throw Error(data.error || res.statusText);
  return data;
}
function showPage(page) {
  view = page;
  for (const item of ["live", "history", "expert", "operator"])
    byId(item).hidden = item !== page;
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.page === page)
      button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (page === "history") refreshArchive().catch(showError);
  if (page === "operator") operatorResume().catch(showError);
}
function showError(error) {
  byId("notice").textContent = error.message;
}
function formatDecision(row) {
  if (row.accepted) return row.choice;
  if (row.reason === "absent target") return "Recusado · alvo ausente";
  if (row.reason === "infeasible choice")
    return "Escolha inviável · " + row.choice;
  if (!row.feasible?.length) return "Recusado · sem ação viável";
  return "Recusado pela política";
}
const bookingStates = {scheduled: "Agendada", active: "Ativa", expired: "Expirada", rejected: "Recusada"};
function comparable(row) {
  const x = row?.comparison;
  if (!x || !row.service_class || row.scenario === "reservations") return [];
  const distance = (h) => {
    const y = h.comparison;
    return Math.abs(row.load - h.load)
      + Math.abs(Math.log((1 + row.devices) / (1 + h.devices)))
      + Math.abs(Math.log((1 + row.cells) / (1 + h.cells)))
      + Math.abs((x.best_headroom ?? 0) - (y.best_headroom ?? 0))
      + Math.abs(Math.log((1 + (x.deadline_min ?? 0)) / (1 + (y.deadline_min ?? 0))));
  };
  return historyRows.filter(h => h.seed !== row.seed && h.a3_min === row.a3_min
    && h.policy === row.policy && h.kind === row.kind && h.service_class === row.service_class
    && h.comparison?.isolation === x.isolation && h.comparison.actions.join() === x.actions.join()
    && Date.parse(h.time) + 7200000 < Date.parse(row.time)).sort((a,b) => distance(a) - distance(b));
}
function similarTable(row) {
  if (!row?.comparison) return empty("A aguardar a avaliação das alternativas.");
  const cases = comparable(row);
  if (!cases.length) return empty("0 casos anteriores com estas condições.");
  return "<p>" + cases.length + " casos comparáveis · até três mais próximos</p>" + table(
    ["Inventário / pedido", "Escolha", "Folga QoS", "Prazo (min)", "SLA às 2 h"],
    cases.slice(0,3).map(h => [h.seed + " / " + h.step, formatDecision(h), number(h.comparison.best_headroom),
      number(h.comparison.deadline_min), h.target_violation == null ? "Sem medição" : h.target_violation ? "Violação" : "Cumprido"]));
}
function eventTable(events) {
  const visible = events
    .filter((e) => e.step)
    .slice()
    .reverse();
  if (!visible.length) return empty("A aguardar o primeiro pedido.");
  return table(
    ["Pedido", "Hora", "Evento", "Resultado"],
    visible.map((e) => [
      e.step,
      shortTime(e.time),
      phases[e.phase],
      e.phase === "reservation" ? e.target + " · " + bookingStates[e.reservation_status]
        : e.phase === "telemetry" ? Object.keys(e.services).length + " serviços medidos"
        : e.phase === "observation"
        ? e.violations + " violações / " + e.services + " serviços"
        : e.phase === "decision"
          ? formatDecision(e)
          : (e.kind === "new" ? "Novo serviço" : "Modificação") +
            " · " +
            e.target,
    ]),
  );
}
function hourlySla(samples) {
  if (!samples.length) return "—";
  let violations = 0, observations = 0;
  for (const sample of samples) {
    for (const service of Object.values(sample.services)) {
      if (typeof service.violation !== "boolean") continue;
      observations++;
      if (service.violation) violations++;
    }
  }
  return violations + " / " + observations;
}
function referenceSla(rows) {
  if (!rows.length) return "—";
  return rows.reduce((sum, r) => sum + r.violations, 0) + " / " + rows.reduce((sum, r) => sum + r.services, 0);
}
function slaMetrics(events) {
  return [
    [hourlySla(events.filter(e => e.phase === "telemetry")), "Violações / observações de serviço horárias"],
    [referenceSla(events.filter(e => e.phase === "observation")), "Violações / observações de serviço às +2 h"],
  ];
}
function drawLive(run) {
  const events = run?.events || [];
  const decisions = events.filter((e) => e.phase === "decision"),
    obs = events.filter((e) => e.phase === "observation");
  const arrivals = events.filter((e) => e.phase === "arrival"),
    current = arrivals.at(-1);
  byId("status").textContent = run
    ? (phases[run.status] || run.status) +
      " · " +
      names[run.meta.policy] +
      " · " +
      (run.meta.scenario === "reservations" ? "célula 5060" : "inventário " + run.meta.seed)
    : "Em espera";
  if (run?.meta.scenario === "reservations")
    byId("status").textContent += " · reservas · 10 min simulados/s";
  if (run?.meta.policy === "sonnet")
    byId("status").textContent +=
      run.meta.sonnet_mode === "api" ? " · API" : " · resposta guardada";
  byId("status").classList.toggle("running", run?.status === "running");
  byId("liveStats").innerHTML = metrics([
    [arrivals.length + " / " + (run?.meta.steps || 12), "Pedidos recebidos"],
    [decisions.filter((e) => e.accepted).length, "Pedidos aceites"],
    ...slaMetrics(events),
  ]);
  byId("trend").innerHTML = obs.length
    ? '<figure><figcaption>Violações de SLA às +2 h por pedido</figcaption><div class="trend">' +
      obs
        .map(
          (e) =>
            '<span title="' +
            escapeText(shortTime(e.time)) +
            '"><b>' +
            e.violations +
            '</b><i style="height:' +
            Math.round(
              (45 * e.violations) /
                Math.max(1, ...obs.map((o) => o.violations)),
            ) +
            'px"></i><small>' +
            e.step +
            "</small></span>",
        )
        .join("") +
      "</div></figure>"
    : "";
  inspectEvents("live", run);
  byId("events").innerHTML = run
    ? eventTable(events)
    : empty("Inicia uma simulação para acompanhar os eventos.");
  byId("current").innerHTML = current
    ? table(
        ["Campo", "Valor"],
        [
          ["Identidade", current.target],
          ["Classe", current.service_class],
          ["Dispositivos", current.devices],
          ["Células", current.cells],
          ["Ocupação média de fundo", pct(current.load, 1)],
        ],
      )
    : empty("Sem pedido em curso.");
  const decision = decisions.find(e => e.step === current?.step);
  byId("similar").innerHTML = similarTable(decision && {...current, ...decision, ...run.meta});

}
function drawHistory() {
  const policies = ["mavt", "create", "reuse", "rules", "sonnet"];
  const rows = policies.map((p) => {
    const d = historyRows.filter((e) => e.policy === p && e.a3_min === 15);
    const sum = (k) => d.reduce((s, e) => s + Number(e[k]), 0);
    return [
      names[p],
      sum("accepted") + " / " + d.length,
      sum("created"),
      sum("reconfigured"),
      d.every(e => e.telemetry?.length) ? hourlySla(d.flatMap(e => e.telemetry)) : "—",
      referenceSla(d),
      pct(sum("violations"), sum("services")),
    ];
  });
  byId("compare").innerHTML = table(
    [
      "Política",
      "Aceites",
      "Slices criados",
      "Reconfigurações",
      "Violações / observações horárias",
      "Violações / observações às +2 h",
      "Taxa às +2 h",
    ],
    rows,
  );
  const keys = [
    ...new Set(historyRows.map((e) => [e.policy, e.seed, e.a3_min].join("/"))),
  ];
  byId("series").innerHTML = keys
    .map((k) => {
      const [p, s, m] = k.split("/");
      return option(k, names[p] + " · inventário " + s + " · A3 " + m + " min");
    })
    .join("");
  byId("series").value = "mavt/14/15";
  drawSeries();
}
function drawSeries() {
  const rows = historyRows.filter(
    (e) => [e.policy, e.seed, e.a3_min].join("/") === byId("series").value,
  );
  bindInspection("past", rows, byId("series").value);
  byId("sequence").innerHTML = table(
    [
      "Pedido",
      "Hora",
      "Alvo",
      "Opções viáveis",
      "Decisão",
      "Slices ativos",
      "Violações / observações horárias",
      "Violações / serviços às +2 h",
    ],
    rows.map((e) => [
      e.step,
      shortTime(e.time),
      e.target,
      e.feasible.join(", ") || "Nenhuma",
      formatDecision(e),
      e.slices,
      hourlySla(e.telemetry || []),
      e.violations + " / " + e.services,
    ]),
  );
}
const inspection = {};
const labels = {
  qos_fit: "Folga QoS",
  resource_cost: "Custo PRB",
  isolation: "Isolamento",
  sla_risk: "Risco para terceiros",
  deployment_time: "Tempo",
};
const number = (v) =>
  typeof v === "number"
    ? v.toLocaleString("pt-PT", { maximumFractionDigits: 4 })
    : (v ?? "—");
function inspectEvents(prefix, run) {
  const steps = new Map();
  for (const event of run?.events || []) {
    if (!event.step) continue;
    const prev = steps.get(event.step) || {telemetry: []};
    if (event.phase === "telemetry") {
      prev.telemetry.push(event);
      continue;
    }
    steps.set(event.step, {
      ...prev, ...event, time: prev.time || event.time, scenario: run.meta.scenario,
      policy: run.meta.policy, seed: run.meta.seed, a3_min: run.meta.a3_min,
    });
  }
  bindInspection(prefix, [...steps.values()], run?.id || "");
}
function bindInspection(prefix, rows, key) {
  const select = byId(prefix + "Step"),
    detail = byId(prefix + "Detail");
  const tag = key + "/" + rows.map(r => [r.step, r.phase, r.telemetry?.length, r.reservation_status].join(":")).join("/");
  if (inspection[prefix] === tag) return;
  const previous = select.value,
    sameSeries = select.dataset.series === key;
  inspection[prefix] = tag;
  select.dataset.series = key;
  select.innerHTML =
    (prefix === "live" ? option("latest", "Último pedido") : "") +
    rows.map((e) => option(e.step, e.step + " · " + e.target)).join("");
  if (sameSeries && [...select.options].some((o) => o.value === previous))
    select.value = previous;
  function paint() {
    const row =
      select.value === "latest"
        ? rows.at(-1)
        : rows.find((x) => String(x.step) === select.value);
    detail.innerHTML = row
      ? decisionDetail(row, rows)
      : empty("Sem pedido disponível.");
  }
  select.onchange = paint;
  paint();
}
function decisionDetail(row, rows) {
  const req = row.offered ? JSON.parse(row.offered) : {},
    useful = Object.entries(req.priorities || {}).filter(
      ([, v]) => v !== "normal",
    );
  const priorities = useful.map(([k, v]) => labels[k] + " · " + v).join(", ");
  let html =
    "<p>" +
    escapeText(
      row.kind === "modify"
        ? "Modificar " +
            row.target +
            " · " +
            req.metric +
            " · " +
            req.change_type +
            " " +
            req.value
        : "Novo serviço " + row.target,
    ) +
    "</p>";
  html +=
    '<p class="hint">' +
    escapeText(
      (priorities || "Prioridades normais") +
        (req.deadline ? " · Prazo " + req.deadline : ""),
    ) +
    "</p>";
  html += '<p class="hint">Pedido estruturado do simulador · sem tradução de linguagem natural.</p>';
  if (!row.choice) return html + empty("Em avaliação.");
  const scores = row.ranking?.scores || {},
    ids = Object.keys(row.criteria || {});
  const overview =
    row.reason === "absent target"
      ? "O serviço alvo está ausente no inventário."
      : row.policy === "sonnet"
        ? "Escolha devolvida pelo Sonnet: " +
          row.choice +
          (ids.length ? ". A admissão verifica a ação proposta." : ". Nenhuma ação disponível cumpre os requisitos.")
        : !ids.length
          ? "A admissão eliminou as opções disponíveis."
          : row.policy === "rules"
            ? "A regra testa reutilizar, ajustar e criar, por esta ordem."
            : row.policy === "create"
              ? "A política requer uma criação viável."
              : row.policy === "reuse"
                ? "A política requer uma reutilização viável."
                : ids.length === 1
                  ? "Há uma única opção viável."
                  : "O MAVT soma os valores de cada critério ponderados pelas prioridades do pedido.";
  html +=
    "<h3>" +
    escapeText(formatDecision(row)) +
    "</h3><p>" +
    escapeText(overview) +
    "</p>";
  if (ids.length)
    html += table(
      [
        "Alternativa",
        "Folga QoS",
        "Δ PRB",
        "Isol.",
        "Δ risco",
        "Min.",
        "Score",
      ],
      ids.map((k) => [
        k,
        ...Object.keys(labels).map((c) => number(row.criteria[k][c])),
        number(scores[k]),
      ]),
    );
  if (Object.keys(scores).length) {
    const runner = Object.keys(scores)
      .filter((id) => id !== row.choice)
      .sort((a, b) => scores[b] - scores[a])[0];
    const c = row.ranking.contributions;
    html += table(
      [
        "Critério",
        "Peso",
        "Contribuição · " + row.choice,
        "Contribuição · " + runner,
      ],
      Object.keys(labels).map((k) => [
        labels[k],
        pct(row.ranking.weights[k], 1),
        number(c[row.choice][k]),
        number(c[runner][k]),
      ]),
    );
    if (row.ranking.firsts.length > 1)
      html +=
        "<p>Empate entre " +
        escapeText(row.ranking.firsts.join(", ")) +
        ". Desempate pelo identificador.</p>";
  }
  if (row.saturated?.length)
    html +=
      '<p class="warn">Saturação prevista no instante · ' +
      escapeText(row.saturated.join(", ")) +
      "</p>";
  if (row.admission_error)
    html += '<p class="warn">' + escapeText(row.admission_error) + "</p>";
  if (row.proposed_start) {
    html += "<p><b>Contraproposta de início · " + escapeText(contractTime(row.proposed_start.time))
      + "</b><br>Opções viáveis nessa hora · " + escapeText(row.proposed_start.feasible.join(", "))
      + "<br>Fim contratual preservado. Aguarda aceitação de um novo pedido.</p>";
  }
  const rejected = Object.entries({ ...row.skipped, ...row.eliminated });
  if (rejected.length)
    html +=
      "<details><summary>Restrições e opções excluídas (" +
      rejected.length +
      ")</summary>" +
      table(
        ["Opção", "Motivo"],
        rejected.map(([k, v]) => [k, Array.isArray(v) ? v.join(" · ") : v]),
      ) +
      "</details>";
  if (row.reservation_status)
    html += "<p><b>Reserva · " + escapeText(bookingStates[row.reservation_status]) + "</b></p>";
  if (req.nest?.time_window) {
    const w = req.nest.time_window;
    html += "<p>Janela pedida · " + escapeText(contractTime(w.start)) + " a " + escapeText(w.end ? contractTime(w.end) : "fim em aberto") + "</p>";
  }
  if (row.preview) {
    const timing = row.preview.activation;
    if (timing) {
      html += table(["Instante", "Hora"], [
        [row.kind === "modify" ? "Início do contrato original" : "Início pedido", contractTime(timing.requested)],
        ["Ativação prevista", contractTime(timing.expected)],
        ["Ativação confirmada pelo controlador", timing.confirmed ? contractTime(timing.confirmed) : "Sem confirmação"],
      ]);
    }
    const c = row.preview.camara;
    const status = c?.status === "representable" ? "Campos da reserva representáveis"
      : c?.warnings?.length || row.preview.warning ? "Pedido requer adaptação" : "Validação indisponível neste histórico";
    html += "<p><b>CAMARA · " + status + "</b></p>";
    if (row.accepted && !(row.kind === "new" && row.choice === "A3"))
      html += "<p>A operação selecionada requer atuação no anfitrião. O corpo CAMARA descreve a reserva do serviço.</p>";
    for (const warning of c?.warnings || []) html += '<p class="warn">' + escapeText(warning) + '</p>';
  }
  if (row.preview)
    html +=
      "<details><summary>Atuação simulada · TMF921 / CAMARA</summary>" +
      "<pre>" +
      escapeText(JSON.stringify(row.preview, null, 2)) +
      "</pre></details>";
  if (row.target_violation != null)
    html +=
      "<p><b>SLA observado · " +
      (row.target_violation ? "Violação" : "Cumprido") +
      "</b><br>p90 " +
      escapeText(number(row.observed_p90)) +
      " ms · alvo " +
      escapeText(number(row.target_ms)) +
      " ms" +
      (row.lost ? " · perda total" : "") +
      "</p>";
  if (row.accepted && row.predicted_p90) {
    const target = row.target.split("/").at(-1);
    html += "<h3>Acompanhamento do SLA</h3><p>p90 previsto para " + escapeText(target) + " · "
      + escapeText(number(row.predicted_p90[target])) + " ms</p>";
    const measured = [], affected = [];
    for (const later of rows.filter(other => other.step >= row.step)) {
      for (const sample of later.telemetry || []) {
        const value = sample.services[target];
        if (value) measured.push([shortTime(sample.time), number(value.p90),
          value.violation ? "Violação" : "Cumprido", later.step === row.step ? number(value.without_action) : "—"]);
        if (later.step === row.step) for (const [id, obs] of Object.entries(sample.services)) {
          if (id !== target && Object.hasOwn(row.predicted_p90, id))
            affected.push([shortTime(sample.time), id, number(row.predicted_p90[id]), number(obs.p90), number(obs.without_action)]);
        }
      }
    }
    html += measured.length ? table(["Hora", "p90 (ms)", "SLA", "Sem esta ação (ms)"], measured) : empty("Sem amostra do serviço nesta janela.");
    if (affected.length) html += "<details><summary>Serviços nas células afetadas</summary>"
      + table(["Hora", "Serviço", "Previsto (ms)", "Observado (ms)", "Sem esta ação (ms)"], affected) + "</details>";
  }
  if (row.comparison && row.scenario !== "reservations")
    html += "<details><summary>Histórico comparável</summary>" + similarTable(row) + "</details>";
  return html;
}
function drawExpert() {
  const multi = experts.filter((e) => e.viable >= 2),
    agree = experts.filter((e) => e.exact).length;
  byId("expertStats").innerHTML = metrics([
    [agree + " / " + experts.length, "Acordo exato com MAVT"],
    [
      multi.filter((e) => e.exact).length + " / " + multi.length,
      "Acordo com duas ou mais opções",
    ],
  ]);
  byId("expertTable").innerHTML = table(
    [
      "Cenário",
      "Viáveis",
      "Escolha da IA",
      "Escolha MAVT",
      "Justificação da IA",
    ],
    experts
      .filter((e) => byId("agreement").value === "all" || !e.exact)
      .map((e) => [e.case, e.viable, e.choice, e.mavt, e.reason]),
  );
}
async function refreshArchive() {
  const runs = await json("/api/runs");
  const select = byId("archive"),
    saved = select.value;
  select.innerHTML = runs
    .map((r) =>
      option(
        r.id,
        names[r.meta.policy] +
          " · " +
          (r.meta.scenario === "reservations" ? "reservas concorrentes" : "inventário " + r.meta.seed) +
          " · " +
          new Date(r.meta.recorded_at * 1000).toLocaleString("pt-PT") +
          " · " +
          phases[r.status],
      ),
    )
    .join("");
  if (runs.some((r) => r.id === saved)) select.value = saved;
  await drawArchive();
}
async function drawArchive() {
  const id = byId("archive").value;
  if (!id) {
    byId("archived").innerHTML = empty("Sem execuções locais.");
    return;
  }
  const r = await json("/api/runs/" + id);
  if (byId("archive").value === id) {
    byId("archived").innerHTML = metrics(slaMetrics(r.events)) + eventTable(r.events);
    inspectEvents("archive", r);
  }
}
const clockTime = (iso) => (iso ? new Date(iso).toLocaleTimeString("pt-PT") : "—");
function slaCell(row) {
  if (row.telemetry === "sem serviço") return "Sem serviço instalado";
  if (row.telemetry === "sem medição") return "Sem medição";
  const last = row.sla.at(-1);
  if (!last) return "A aguardar telemetria";
  return "p90 " + number(last.p90) + " ms · " + (last.violation ? "Viola" : "Cumpre") +
    " · medida " + shortTime(last.measured_at) + " · disponível " + (last.available_at ? clockTime(last.available_at) : "desconhecida") +
    " · registada " + clockTime(last.received_at) +
    " · fonte " + last.source + " · " + row.sla.length + (row.sla.length === 1 ? " medição" : " medições") +
    (row.telemetry === "a aguardar" ? " · a aguardar telemetria" : "");
}
function drawOperations(data) {
  if (!data) {
    byId("operations").innerHTML = empty("Sem execução.");
    return;
  }
  byId("operationsHint").textContent = "Recomendação, ação efetivamente tomada e SLA observado de cada pedido. " +
    "Telemetria: fonte " + data.source + ", atraso de " + number(data.delay_s) + " s. " +
    "A hora da medição é simulada. Disponível e registada usam o relógio do monitor: " +
    "a diferença é o tempo que a medição esperou pela consulta.";
  byId("operations").innerHTML = data.rows.length
    ? table(
        ["Pedido", "Hora simulada", "Recomendação", "Recomendada por", "Ação tomada", "Escolhida por", "SLA observado"],
        data.rows.map((r) => [
          r.step + " · " + (r.request || "—"),
          shortTime(r.simulated_time),
          r.recommendation,
          r.recommended_by,
          r.action === "reject" ? "Recusa" : r.action,
          r.chosen_by,
          slaCell(r),
        ]),
      )
    : empty("Ainda sem decisões.");
}
async function poll() {
  try {
    if (view === "live") {
      const runs = await json("/api/runs");
      const active = runs.find((r) => r.status === "running");
      const picked =
        runs.find((r) => r.id === lastRun && r.status === "running") ||
        active ||
        runs.find((r) => r.id === lastRun);
      if (picked) lastRun = picked.id;
      drawLive(picked ? await json("/api/runs/" + picked.id) : null);
      drawOperations(picked ? await json("/api/runs/" + picked.id + "/operations") : null);
      byId("start").disabled = Boolean(active);
      byId("notice").textContent = "";
    }
  } catch (e) {
    showError(e);
  }
  setTimeout(poll, 700);
}
byId("start").onclick = async () => {
  byId("start").disabled = true;
  try {
    const started = await json("/api/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        policy: byId("policy").value,
        scenario: byId("scenario").value,
        seed: Number(byId("seed").value),
        sonnet_mode: byId("mode").value,
      }),
    });
    lastRun = started.id;
  } catch (e) {
    showError(e);
    byId("start").disabled = false;
  }
};
const criteriaNames = {
  qos_fit: "Folga de latência",
  resource_cost: "Custo em recursos",
  isolation: "Isolamento",
  sla_risk: "Risco de SLA para outros",
  deployment_time: "Tempo de implementação",
};
const priorityNames = { normal: "normal", high: "alta", critical: "crítica" };
const num = (v, digits = 3) =>
  typeof v === "number" ? v.toLocaleString("pt-PT", { maximumFractionDigits: digits }) : v;
let operatorId = localStorage.getItem("operatorSession") || "",
  operatorCase = null;
function operatorShow(part) {
  for (const id of ["operatorStart", "operatorCase", "operatorDone"])
    byId(id).hidden = id !== part;
}
function requestSummary(request) {
  const s = request.requested_service || request.nest || {};
  const rows = [
    ["Tipo de pedido", request.kind === "modify" ? "Modificação de um serviço existente" : "Serviço novo"],
  ];
  if (request.target_slice_id) rows.push(["Serviço alvo", request.target_slice_id]);
  if (request.metric)
    rows.push(["Alteração pedida", request.metric + " · " + request.change_type + " · " + request.value]);
  rows.push(
    ["Tipo de slice", s.slice_type],
    ["Débito por dispositivo (DL / UL)", num(s.dl_throughput_mbps) + " / " + num(s.ul_throughput_mbps) + " Mbps"],
    ["Latência alvo", num(s.latency_ms) + " ms"],
    ["Disponibilidade", num(s.availability_pct) + " %"],
    ["Dispositivos", num(s.max_devices, 0)],
    ["Área", (s.area || []).length + " células"],
    ["Janela", s.time_window ? contractTime(s.time_window.start) + " → " + contractTime(s.time_window.end) : "—"],
    ["Isolamento pedido", s.isolation],
  );
  return table(["Campo", "Valor"], rows);
}
function prioritiesTable(priorities) {
  return '<div class="tablewrap"><table><thead><tr><th>Critério</th><th>Importância para o cliente</th></tr></thead><tbody>' +
    Object.entries(priorities || {})
      .map(([k, v]) => '<tr><td>' + escapeText(criteriaNames[k] || k) + '</td><td class="' +
        (v === "critical" ? "critical" : "") + '">' + escapeText(priorityNames[v] || v) + "</td></tr>")
      .join("") + "</tbody></table></div>";
}
function optionsTable(options) {
  return table(
    ["Opção", "Ação", "Folga de latência", "PRB adicionais", "Isolamento (2–7)", "Δ risco de outros", "Minutos"],
    options.map((o) => [o.id, o.kind, num(o.qos_fit), num(o.resource_cost, 1), num(o.isolation, 0),
      num(o.sla_risk, 4), num(o.deployment_time, 1)]),
  );
}
function drawOperatorCase(shown) {
  const c = shown.case;
  operatorCase = c.case;
  byId("operatorProgress").textContent = "Caso " + shown.position + " de " + shown.total;
  const choices = c.options.map((o) => o.id).concat(["reject"]);
  byId("operatorCase").innerHTML =
    "<h2>Caso " + escapeText(c.case) + "</h2>" +
    '<p class="hint">Todas as opções cumprem as restrições rígidas. Folga de latência: (alvo − p90 previsto) / alvo. ' +
    "Isolamento: 2 shared inquilino, 3 shared próprio, 4 logical inquilino, 5 logical próprio, 6 dedicated inquilino, 7 dedicated próprio. " +
    "A1 reutiliza, A2 ajusta, A3 cria; numa modificação, ajustar, migrar ou criar.</p>" +
    "<h3>Pedido</h3>" + requestSummary(c.request) +
    "<h3>Prioridades do cliente</h3>" + prioritiesTable(c.request.priorities) +
    "<h3>Opções viáveis</h3>" + (c.options.length ? optionsTable(c.options) : empty("Nenhuma opção viável.")) +
    '<h3>A tua decisão</h3><div class="choices">' +
    choices.map((id) => '<label><input type="radio" name="operatorChoice" value="' + escapeText(id) + '" />' +
      escapeText(id === "reject" ? "Recusar o pedido" : id) + "</label>").join("") +
    "</div>" +
    '<label class="field">Restrição ou critério que decidiu a escolha<textarea id="opConstraint" maxlength="2000"></textarea></label>' +
    '<label class="field">Compromisso que pesou mais (o que ganhas e o que perdes)<textarea id="opTradeoff" maxlength="2000"></textarea></label>' +
    '<label class="field">Informação que te faltou para decidir (deixa vazio se nenhuma)<textarea id="opMissing" maxlength="2000"></textarea></label>' +
    '<button id="operatorSubmit" class="primary">Gravar e passar ao caso seguinte</button>';
  byId("operatorSubmit").onclick = () => operatorSubmit().catch(showError);
  operatorShow("operatorCase");
}
function revealHtml(answer, reveal) {
  const firsts = reveal.mavt_firsts || [];
  const pairedRows = Object.entries(reveal.paired).map(([action, r]) => [
    action === "reject" ? "Recusar" : action,
    r.target_p90 === null ? "—" : num(r.target_p90, 2),
    r.target_violation === null ? "—" : r.target_violation ? "Viola" : "Cumpre",
    r.other_violations + " / " + r.other_services,
  ]);
  return "<h3>Caso " + escapeText(reveal.case) + " · recomendação</h3>" +
    metrics([
      [answer.choice, "A tua escolha"],
      [firsts.join(" ou "), "MAVT"],
      [reveal.opus ? reveal.opus.choice : "—", "Revisor de IA (Opus)"],
    ]) +
    (firsts.includes(answer.choice) ? '<p class="ok">Coincide com o MAVT.</p>' : '<p class="warn">Diverge do MAVT.</p>') +
    (reveal.opus ? "<h3>Justificação do revisor de IA</h3><p>" + escapeText(reveal.opus.reason) + "</p>" +
      (reveal.opus.missing_preference ? "<p class=\"hint\">Preferência em falta indicada: " + escapeText(reveal.opus.missing_preference) + "</p>" : "") : "") +
    "<h3>Medição simulada às +2 h (mesmo estado e sorteios)</h3>" +
    table(["Ação", "p90 do serviço (ms)", "SLA do serviço", "Violações / outros serviços"], pairedRows);
}
async function operatorResume() {
  if (!operatorId) {
    byId("operatorProgress").textContent = "";
    byId("operatorResume").textContent = "";
    return operatorShow("operatorStart");
  }
  let state;
  try {
    state = await json("/api/operator/" + operatorId);
  } catch (e) {
    localStorage.removeItem("operatorSession");
    operatorId = "";
    return operatorResume();
  }
  if (!state.next) return drawOperatorDone(state);
  const { shown } = await json("/api/operator/" + operatorId + "/next");
  drawOperatorCase(shown);
}
async function operatorSubmit() {
  const picked = document.querySelector('input[name="operatorChoice"]:checked');
  if (!picked) throw Error("Escolhe uma opção ou a recusa.");
  const answer = {
    case: operatorCase,
    choice: picked.value,
    decisive_constraint: byId("opConstraint").value,
    tradeoff: byId("opTradeoff").value,
    missing_info: byId("opMissing").value,
  };
  byId("operatorSubmit").disabled = true;
  try {
    // The server returns only progress until the last answer; no recommendation before that.
    const state = await json("/api/operator/" + operatorId + "/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(answer),
    });
    byId("notice").textContent = state.next
      ? "Resposta gravada (" + state.answered + " de " + state.total + "). As recomendações aparecem depois do último caso."
      : "";
    if (state.next) await operatorResume();
    else drawOperatorDone(state);
  } finally {
    if (byId("operatorSubmit")) byId("operatorSubmit").disabled = false;
  }
}
function drawOperatorDone(state) {
  byId("operatorProgress").textContent = "Concluída";
  const results = state.results || [];
  const rows = results.map(({ answer, reveal }) => [
    answer.case, answer.choice, reveal.mavt_firsts.join(" ou "), reveal.opus ? reveal.opus.choice : "—",
    reveal.mavt_firsts.includes(answer.choice) ? "sim" : "não", answer.missing_info || "—",
  ]);
  byId("operatorDone").innerHTML = "<h2>Sessão concluída</h2>" +
    table(["Caso", "Tua escolha", "MAVT", "Opus", "Coincide com MAVT", "Informação em falta"], rows) +
    results.map(({ answer, reveal }) => "<details><summary>" + escapeText(reveal.case) + " · detalhe</summary>" +
      revealHtml(answer, reveal) + "</details>").join("") +
    '<p><a href="/api/operator/' + escapeText(state.id) + '.csv" download="sessao-operador.csv">Descarregar o boletim desta sessão</a></p>' +
    '<button id="operatorNew">Nova sessão</button>';
  byId("operatorNew").onclick = () => {
    localStorage.removeItem("operatorSession");
    operatorId = "";
    operatorResume().catch(showError);
  };
  operatorShow("operatorDone");
}
byId("operatorBegin").onclick = async () => {
  try {
    const started = await json("/api/operator/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ alias: byId("operatorAlias").value }),
    });
    operatorId = started.id;
    localStorage.setItem("operatorSession", operatorId);
    await operatorResume();
  } catch (e) {
    showError(e);
  }
};
document
  .querySelectorAll("nav button")
  .forEach((button) => (button.onclick = () => showPage(button.dataset.page)));
byId("policy").innerHTML = ["mavt", "rules", "create", "reuse", "sonnet"]
  .map((k) => option(k, names[k]))
  .join("");
byId("policy").value = "sonnet";
byId("policy").onchange = () => {
  byId("modeLabel").hidden = byId("policy").value !== "sonnet";
};
byId("scenario").onchange = () => {
  const demo = byId("scenario").value === "reservations";
  byId("policy").disabled = byId("seed").disabled = demo;
  byId("policy").value = demo ? "mavt" : "sonnet";
  byId("policy").onchange();
};
byId("series").onchange = drawSeries;
byId("archive").onchange = () => drawArchive().catch(showError);
byId("agreement").onchange = drawExpert;
(async () => {
  try {
    [historyRows, experts] = await Promise.all([
      json("/api/history"),
      json("/api/experts"),
    ]);
    drawHistory();
    drawExpert();
  } catch (e) {
    showError(e);
  }
  poll();
})();
