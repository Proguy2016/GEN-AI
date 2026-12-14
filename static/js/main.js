// Entry point: builds the workflow rail, switches stages, and redraws on state changes.

import { api } from "./api.js";
import { renderCode } from "./code.js";
import { renderDesign } from "./design.js";
import { h, mount, toast } from "./dom.js";
import { renderHistory } from "./history.js";
import { initInspect, renderAnalysis, showInspection } from "./inspect.js";
import { renderMaintain } from "./maintain.js";
import { renderRun } from "./run.js";
import { onChange, setSuite, state } from "./state.js";
import { renderUsage } from "./usage.js";

const STAGES = [
  { id: "inspect", label: "Inspect page" },
  { id: "design", label: "Design tests", gateAfter: "Gate 1", gateWhat: "plan" },
  { id: "code", label: "Review code", gateAfter: "Gate 2", gateWhat: "code" },
  { id: "run", label: "Run tests" },
  { id: "maintain", label: "Rescan and repair" },
  { id: "history", label: "Versions" },
  { id: "usage", label: "Model usage" },
];
let current = "inspect";

function stageStatus(id) {
  const s = state.suite;
  switch (id) {
    case "inspect": return { done: Boolean(state.inspection), sub: state.inspection ? `${state.inspection.elements.length} elements` : "" };
    case "design": return { done: Boolean(s?.plan?.version.approved_at), sub: s?.plan ? `plan v${s.plan.version.number}` : "" };
    case "code": return { done: Boolean(s?.code?.version.approved_at), sub: s?.code ? `code v${s.code.version.number}` : "" };
    case "run": return { done: s?.runs?.[0]?.status === "passed", sub: s?.runs?.[0] ? `last run ${s.runs[0].status}` : "" };
    case "maintain": return { done: Boolean(s?.reports?.[0]?.applied_at), sub: s?.reports?.[0] ? (s.reports[0].applied_at ? "repair applied" : "report waiting") : "" };
    case "history": return { done: false, sub: "" };
    default: return { done: false, sub: "" };
  }
}

function gateOpen(stageId) {
  if (stageId === "design") return Boolean(state.suite?.plan?.version.approved_at);
  if (stageId === "code") return Boolean(state.suite?.code?.version.approved_at);
  return false;
}

/** The workflow rail is drawn as a rail line: one stop per stage, a signal at each gate. */
function renderRail() {
  const items = [];
  STAGES.forEach((stage) => {
    const status = stageStatus(stage.id);
    const here = stage.id === current;
    items.push(h("li", { class: `stop ${status.done ? "done" : ""} ${here ? "here" : ""}` },
      h("button", {
        type: "button",
        class: "stage-link",
        "aria-current": here ? "step" : null,
        onclick: () => goTo(stage.id),
      },
        h("span", { class: "dot", "aria-hidden": "true" }),
        h("span", { class: "label" }, stage.label),
        status.sub ? h("span", { class: "sub" }, status.sub) : null)));
    if (stage.gateAfter) {
      const open = gateOpen(stage.id);
      const text = `${stage.gateAfter}: ${stage.gateWhat} ${open ? "approved" : "not approved yet"}`;
      const short = `${stage.gateAfter}: ${open ? `${stage.gateWhat} approved` : "waiting"}`;
      items.push(h("li", { class: `gate ${open ? "open" : "locked"}`, title: text }, h("span", {}, short)));
    }
  });
  mount(document.getElementById("rail"), items);
  // On small screens the line scrolls sideways: keep the current stop in view.
  document.querySelector(".stop.here")?.scrollIntoView({ block: "nearest", inline: "center" });
}

/** The rail only says something about setup when it is broken: a missing API key. */
function renderStatus() {
  const cfg = state.config;
  if (!cfg) return;
  mount(document.getElementById("status-line"),
    cfg.api_key_configured ? null : h("span", { class: "key missing" }, "Set GEMINI_API_KEY in .env to use the model"));
}

const RENDERERS = {
  design: renderDesign, code: renderCode, run: renderRun,
  maintain: renderMaintain, history: renderHistory, usage: renderUsage,
};

function goTo(stageId, moveFocus = true) {
  current = stageId;
  document.querySelectorAll(".stage").forEach((section) => section.classList.toggle("hidden", section.dataset.stage !== stageId));
  renderRail();
  RENDERERS[stageId]?.();
  document.getElementById("stage-area").scrollTop = 0;
  // Switching stage is like a page change: update the tab title and move focus to the new heading.
  const heading = document.querySelector(`#stage-${stageId} h2`);
  document.title = `${heading.textContent} - Web Testing Assistant`;
  if (moveFocus) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
}

async function refreshSuiteList() {
  const suites = await api("GET", "/api/suites").catch(() => []);
  const select = document.getElementById("suite-select");
  mount(select, h("option", { value: "" }, "No suite open"),
    suites.map((s) => h("option", { value: s.suite_id, selected: s.suite_id === state.suite?.suite.suite_id }, s.name)));
}

async function openSuite(suiteId) {
  if (!suiteId) { setSuite(null); return; }
  const suite = await api("GET", `/api/suites/${suiteId}`);
  if (suite.plan && (!state.inspection || state.inspection.inspection_id !== suite.plan.version.inspection_id)) {
    showInspection(await api("GET", `/api/inspections/${suite.plan.version.inspection_id}`));
  }
  setSuite(suite);
}

async function start() {
  initInspect();
  onChange(() => {
    renderRail();
    if (current !== "inspect") RENDERERS[current]?.();
  });
  document.addEventListener("go-stage", (event) => goTo(event.detail));
  document.addEventListener("suites-changed", refreshSuiteList);
  document.getElementById("suite-select").addEventListener("change", (event) =>
    openSuite(event.target.value).catch((err) => toast(err.message, "error")));

  try {
    state.config = (await api("GET", "/api/config")).config;
    renderStatus();
  } catch (err) {
    toast(`Could not load settings: ${err.message}`, "error");
  }
  await refreshSuiteList();
  goTo("inspect", false);
}

// Hooks used by the UI regression test (tests/test_ui_escaping.py) and handy in the console.
window.app = { showInspection, renderAnalysis, setSuite, goTo };

start();
