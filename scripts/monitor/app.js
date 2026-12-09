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
  observation: "Medição",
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
  for (const item of ["live", "history", "expert"])
    byId(item).hidden = item !== page;
  for (const button of document.querySelectorAll("nav button")) {
    if (button.dataset.page === page)
      button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (page === "history") refreshArchive().catch(showError);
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
      e.phase === "observation"
        ? e.violations + " violações / " + e.services + " serviços"
        : e.phase === "decision"
          ? formatDecision(e)
          : (e.kind === "new" ? "Novo serviço" : "Modificação") +
            " · " +
            e.target,
    ]),
  );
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
      run.meta.seed
    : "Em espera";
  if (run?.meta.policy === "sonnet")
    byId("status").textContent +=
      run.meta.sonnet_mode === "api" ? " · API" : " · resposta guardada";
  byId("status").classList.toggle("running", run?.status === "running");
  byId("liveStats").innerHTML = metrics([
    [arrivals.length + " / 12", "Pedidos recebidos"],
    [decisions.filter((e) => e.accepted).length, "Pedidos aceites"],
    [obs.reduce((s, e) => s + e.violations, 0), "Violações acumuladas"],
    [obs.at(-1)?.services ?? "—", "Serviços na última medição"],
  ]);
  byId("trend").innerHTML = obs.length
    ? '<figure><figcaption>Violações de SLA por medição</figcaption><div class="trend">' +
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
  const similar = current?.service_class
    ? historyRows.filter(
        (h) =>
          h.seed !== run.meta.seed &&
          h.a3_min === 15 &&
          h.policy === run.meta.policy &&
          h.kind === current.kind &&
          h.service_class === current.service_class &&
          Date.parse(h.time) + 7200000 < Date.parse(current.time),
      )
    : [];
  function distance(h) {
    return (
      Math.abs(h.load - current.load) +
      Math.abs(Math.log((1 + h.devices) / (1 + current.devices))) +
      Math.abs(Math.log((1 + h.cells) / (1 + current.cells)))
    );
  }
  similar.sort((a, b) => distance(a) - distance(b));
  byId("similar").innerHTML = similar.length
    ? table(
        ["Rede / pedido", "Escolha", "SLA do pedido"],
        similar
          .slice(0, 3)
          .map((h) => [
            h.seed + " / " + h.step,
            formatDecision(h),
            h.target_violation == null
              ? "Sem medição"
              : h.target_violation
                ? "Violação"
                : "Cumprido",
          ]),
      )
    : empty("Ainda não há medições anteriores comparáveis.");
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
      sum("violations") + " / " + sum("services"),
      pct(sum("violations"), sum("services")),
    ];
  });
  byId("compare").innerHTML = table(
    [
      "Política",
      "Aceites",
      "Slices criados",
      "Reconfigurações",
      "Violações / observações",
      "Taxa",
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
      "Violações / serviços",
    ],
    rows.map((e) => [
      e.step,
      shortTime(e.time),
      e.target,
      e.feasible.join(", ") || "Nenhuma",
      formatDecision(e),
      e.slices,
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
    if (event.step)
      steps.set(event.step, {
        ...steps.get(event.step),
        ...event,
        policy: run.meta.policy,
        decisionSeen:
          event.phase === "decision" || steps.get(event.step)?.decisionSeen,
      });
  }
  bindInspection(prefix, [...steps.values()], run?.id || "");
}
function bindInspection(prefix, rows, key) {
  const select = byId(prefix + "Step"),
    detail = byId(prefix + "Detail");
  const tag = key + "/" + rows.length + "/" + (rows.at(-1)?.phase || "");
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
      ? decisionDetail(row)
      : empty("Sem pedido disponível.");
  }
  select.onchange = paint;
  paint();
}
function decisionDetail(row) {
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
  if (row.preview)
    html +=
      "<details><summary>Atuação simulada · TMF921 / CAMARA</summary>" +
      (row.preview.camara?.warnings || [])
        .map((w) => '<p class="warn">' + escapeText(w) + "</p>")
        .join("") +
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
          r.meta.seed +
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
    byId("archived").innerHTML = eventTable(r.events);
    inspectEvents("archive", r);
  }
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
