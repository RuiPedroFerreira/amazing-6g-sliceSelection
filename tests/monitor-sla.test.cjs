const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

test("live SLA counters use their respective samples and display missing telemetry", () => {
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
