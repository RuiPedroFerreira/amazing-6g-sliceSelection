const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function loadMonitor() {
  const elements = new Map();
  const document = {
    querySelectorAll: () => [],
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {classList: {toggle() {}}});
      return elements.get(id);
    },
  };
  const ctx = vm.createContext({document, fetch: () => new Promise(() => {})});
  vm.runInContext(fs.readFileSync(path.join(__dirname, "../scripts/monitor/app.js"), "utf8"), ctx);
  return {ctx, document};
}

test("live SLA counters use their respective samples and display missing telemetry", () => {
  const {ctx, document} = loadMonitor();
  vm.runInContext("inspectEvents = () => {};", ctx);
  const event = (phase, fields) => ({phase, step: 1, ...fields});
  const run = {meta: {policy: "mavt"}, events: []};
  function render() {
    ctx.drawLive(run);
    return document.getElementById("liveStats").innerHTML;
  }
  assert.match(render(), /<strong>—<\/strong><small>Violações \/ observações de serviço horárias/);
  run.events.push(event("observation", {services: 2, violations: 1}));
  assert.match(render(), /<strong>1 \/ 2<\/strong><small>Violações \/ observações de serviço às \+2 h/);
  assert.match(render(), /<strong>—<\/strong><small>Violações \/ observações de serviço horárias/);
  run.events.push(event("telemetry", {services: {s1: {violation: false}}}),
                  event("telemetry", {services: {s1: {violation: false}, s2: {violation: true}}}));
  assert.match(render(), /<strong>1 \/ 3<\/strong><small>Violações \/ observações de serviço horárias/);
});

test("an alternative start is presented as an unaccepted offer", () => {
  const {ctx} = loadMonitor();
  const row = {kind: "new", target: "test", choice: "reject", accepted: false,
    proposed_start: {time: "2026-12-09T10:04:24+01:00", feasible: ["A3"]}};
  const detail = ctx.decisionDetail(row, [row]);
  assert.match(detail, /Contraproposta de início · [^<]*10:04:24\+01:00/);
  assert.match(detail, /Opções viáveis nessa hora · A3/);
  assert.match(detail, /Aguarda aceitação/);
});
