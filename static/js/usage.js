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
          metric("This page average", formatMs(a.page_avg_model_ms), sourceUrl ? `${a.page_fresh_calls} fresh of ${a.page_total_calls} calls` : "open a page or suite"))),
      h("div", { class: "panel stack" },
        h("h3", {}, "Browser and test execution time"),
        h("div", { class: "timing" },
          metric("Last inspection", formatMs(state.inspection?.browser_duration_ms), state.inspection ? state.inspection.page_title || "page" : "none yet"),
          metric("Last test run", formatMs(runs[0]?.test_duration_ms), runs[0] ? `${runs[0].results.length} tests` : "none yet")))),
    h("div", { class: "panel stack" },
      h("div", { class: "panel-head", style: "margin: 0" },
        h("h3", {}, "Every model call"),
        h("span", { class: "muted small" }, `${data.setup.provider}, model ${data.setup.configured_model}`)),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {},
          h("th", {}, "When"), h("th", {}, "Purpose"), h("th", {}, "Model version"),
          h("th", { class: "num" }, "Tokens (in / out)"), h("th", { class: "num nowrap" }, "Response time"), h("th", {}, "Call"))),
        h("tbody", { id: "usage-tbody" }, data.calls.map(({ telemetry: t, testing_goal }) => h("tr", {},
          h("td", { class: "small nowrap" }, formatTime(t.created_at)),
          h("td", { class: "nowrap", title: String(testing_goal || "") }, PURPOSE[t.purpose] || t.purpose),
          h("td", { class: "mono small nowrap" }, t.model_version),
          h("td", { class: "num nowrap" }, `${t.total_tokens} (${t.prompt_tokens} / ${t.output_tokens})`,
            h("div", { class: "sub" }, t.token_source === "provider" ? "provider count" : "estimate")),
          h("td", { class: "num nowrap" }, t.is_reused ? "0 ms" : formatMs(t.model_response_ms)),
          h("td", {}, chip(t.is_reused ? "reused" : "fresh", t.is_reused ? "info" : "")))))))));
}

function metric(label, value, sub) {
  return h("div", { class: "metric" }, h("span", {}, label), h("b", {}, value), sub ? h("span", {}, sub) : null);
}
