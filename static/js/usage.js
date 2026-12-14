// Stage 7: per-call token usage and response time, averages, and browser/test times.

import { api } from "./api.js";
import { chip, formatMs, formatTime, h, mount } from "./dom.js";
import { state } from "./state.js";

const PURPOSE = { analysis: "Element analysis", test_design: "Test design", test_revision: "Plan revision" };

export async function renderUsage() {
  const body = document.getElementById("usage-body");
  const sourceUrl = state.suite?.suite.source_url || state.inspection?.source_url || "";
  const data = await api("GET", `/api/telemetry${sourceUrl ? `?source_url=${encodeURIComponent(sourceUrl)}` : ""}`).catch(() => null);
  if (!data) return;
  const a = data.averages;
  const runs = state.suite?.runs || [];

  mount(body,
    h("div", { class: "grid-2" },
      h("div", { class: "panel stack" },
        h("h3", {}, "Model response time"),
        h("div", { class: "timing" },
          metric("Session average", formatMs(a.session_avg_model_ms), `${a.session_fresh_calls} fresh of ${a.session_total_calls} calls`),
          metric("This page average", formatMs(a.page_avg_model_ms), sourceUrl ? `${a.page_fresh_calls} fresh of ${a.page_total_calls} calls` : "open a page or suite")),
        h("p", { class: "muted small" }, "Averages use fresh calls only. Reused results are listed but cost 0 ms and no tokens.")),
      h("div", { class: "panel stack" },
        h("h3", {}, "Browser and test execution time"),
        h("div", { class: "timing" },
          metric("Last inspection", formatMs(state.inspection?.browser_duration_ms), state.inspection ? state.inspection.inspection_id : "none yet"),
          metric("Last test run", formatMs(runs[0]?.test_duration_ms), runs[0] ? `${runs[0].results.length} tests` : "none yet")),
        h("p", { class: "muted small" }, "Measured in the runner process, separately from model time."))),
    h("div", { class: "panel stack" },
      h("div", { class: "panel-head", style: "margin: 0" },
        h("h3", {}, "Every model call"),
        h("span", { class: "muted small" }, `${data.setup.provider}, model ${data.setup.configured_model}`)),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {},
          h("th", {}, "When"), h("th", {}, "Purpose"), h("th", {}, "Model version"),
          h("th", { class: "num" }, "Prompt"), h("th", { class: "num" }, "Output"), h("th", { class: "num" }, "Total"),
          h("th", {}, "Tokens"), h("th", { class: "num" }, "Response time"), h("th", {}, "Call"))),
        h("tbody", { id: "usage-tbody" }, data.calls.map(({ telemetry: t, testing_goal }) => h("tr", {},
          h("td", { class: "small" }, formatTime(t.created_at)),
          h("td", {}, PURPOSE[t.purpose] || t.purpose, h("div", { class: "sub" }, String(testing_goal || "").slice(0, 60))),
          h("td", { class: "mono small" }, t.model_version),
          h("td", { class: "num" }, String(t.prompt_tokens)),
          h("td", { class: "num" }, String(t.output_tokens)),
          h("td", { class: "num" }, String(t.total_tokens)),
          h("td", {}, chip(t.token_source === "provider" ? "provider count" : "estimate", t.token_source === "provider" ? "pass" : "warn")),
          h("td", { class: "num" }, t.is_reused ? "0 ms" : formatMs(t.model_response_ms)),
          h("td", {}, chip(t.is_reused ? "reused" : "fresh", t.is_reused ? "info" : "")))))))));
}

function metric(label, value, sub) {
  return h("div", { class: "metric" }, h("span", {}, label), h("b", {}, value), sub ? h("span", {}, sub) : null);
}
