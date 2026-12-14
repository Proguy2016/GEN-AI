// Stage 4: run approved tests in the isolated runner, inspect results, send feedback.

import { api } from "./api.js";
import { chip, formatMs, formatTime, h, icons, mount, toast, withBusy } from "./dom.js";
import { setSuite, state } from "./state.js";

let chosenCases = null; // Set of case ids the tester ticked (null = all)
let shownRunId = null;

/** Called after a rerun started elsewhere (stage 5): tick its cases and show the newest run. */
export function preselectCases(caseIds) {
  chosenCases = new Set(caseIds);
  shownRunId = null;
}

export function renderRun() {
  const body = document.getElementById("run-body");
  const suite = state.suite;
  if (!suite || !suite.code) {
    mount(body, h("div", { class: "empty" }, h("strong", {}, "Nothing to run yet"), "Generate and approve code first."));
    return;
  }
  const code = suite.code;
  const cases = code.cases; // cases of the plan version this code was generated from
  if (chosenCases === null) chosenCases = new Set(cases.map((c) => c.case_id));

  const approved = Boolean(code.version.approved_at);
  const runButton = h("button", {
    class: "primary", type: "button",
    disabled: !approved,
    "data-busy": "Running tests in the browser…",
    onclick: () => withBusy(runButton, async () => {
      if (chosenCases.size === 0) throw new Error("Tick at least one test case.");
      toast("Running tests in a visible browser. Watch the new window.");
      const next = await api("POST", `/api/suites/${suite.suite.suite_id}/runs`, { case_ids: [...chosenCases] });
      shownRunId = next.runs[0]?.run_id || null;
      setSuite(next);
      const run = next.runs[0];
      toast(`Run finished: ${run.status}.`, run.status === "passed" ? "" : "error");
    }),
  }, `Run ${chosenCases.size} approved test${chosenCases.size === 1 ? "" : "s"}`);

  const runs = suite.runs;
  const shown = runs.find((r) => r.run_id === shownRunId) || runs[0];

  mount(body,
    h("div", { class: "panel stack" },
      h("div", { class: "panel-head", style: "margin: 0" },
        h("h3", {}, "Tests to run"),
        approved ? h("span", { class: "stamp" }, icons.check(), "Approved for execution")
          : h("span", { class: "stamp pending" }, icons.lock(), "Approve the code first (Gate 2)")),
      h("div", { class: "row" }, cases.map((c) => h("label", { class: "check", style: "min-width: 220px" },
        h("input", { type: "checkbox", checked: chosenCases.has(c.case_id), onchange: (event) => {
          if (event.target.checked) chosenCases.add(c.case_id); else chosenCases.delete(c.case_id);
          renderRun();
        } }),
        h("span", { class: "mono" }, c.case_id), c.title))),
      h("div", { class: "row" }, runButton,
        h("button", { type: "button", class: "ghost", onclick: () => { chosenCases = new Set(cases.map((c) => c.case_id)); renderRun(); } }, "Select all"))),
    shown ? runResults(shown) : h("div", { class: "empty" }, h("strong", {}, "No runs yet")),
    runs.length > 1 ? runHistory(runs, shown) : null,
  );
}

// "incomplete" (something was skipped) is a warning, not a failure and not a pass.
const statusKind = (status) => (status === "passed" ? "pass" : status === "incomplete" ? "warn" : "fail");

function runResults(run) {
  const suiteId = state.suite.suite.suite_id;
  const passed = run.results.filter((r) => r.outcome === "passed").length;
  return h("div", { class: "panel stack" },
    h("div", { class: "panel-head", style: "margin: 0" },
      h("h3", {}, run === state.suite.runs[0] ? "Latest run" : `Run from ${formatTime(run.created_at)}`),
      chip(run.status, statusKind(run.status))),
    h("div", { class: "timing" },
      metric("Passed", `${passed} of ${run.results.length}`),
      metric("Test execution time", formatMs(run.test_duration_ms)),
      metric("Started", formatTime(run.created_at))),
    h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Result"), h("th", {}, "Test case"), h("th", { class: "num" }, "Time"), h("th", {}, ""))),
      h("tbody", {}, run.results.map((r) => resultRows(r, run, suiteId))))),
    run.runner_output ? h("details", {}, h("summary", { class: "small" }, "pytest output"), h("pre", { class: "small", style: "max-height: 260px; overflow: auto" }, run.runner_output)) : null);
}

function resultRows(result, run, suiteId) {
  const ok = result.outcome === "passed";
  const title = state.suite.code.cases.find((c) => c.case_id === result.case_id)?.title || result.test_name;
  const detail = h("tr", { class: "detail hidden" }, h("td", { colspan: "4" },
    h("div", { class: "grid-2" },
      h("div", { class: "stack" },
        result.outcome === "skipped"
          ? h("div", { class: "notice warn small" }, `Skipped, so nothing was checked${result.failure_message ? `: ${result.failure_message}` : "."}`)
          : result.failure_message ? h("div", { class: "notice error small" }, result.failure_message) : h("div", { class: "notice ok small" }, "All expected results held."),
        result.failure_details ? h("pre", {}, result.failure_details) : null,
        feedbackBox(result, run)),
      result.screenshot
        ? h("a", { href: `/api/suites/${suiteId}/runs/${run.run_id}/screenshots/${result.screenshot}`, target: "_blank", rel: "noopener" },
            h("img", { class: "thumb", loading: "lazy", alt: `Screenshot at the end of ${result.test_name}`, src: `/api/suites/${suiteId}/runs/${run.run_id}/screenshots/${result.screenshot}` }))
        : h("span", { class: "muted" }, "No screenshot"))));
  const toggle = h("button", { type: "button", class: "ghost", onclick: () => detail.classList.toggle("hidden") }, ok ? "Details" : result.outcome === "skipped" ? "Why it was skipped" : "Why it failed");
  return [
    h("tr", { class: "result-row" },
      h("td", {}, chip(result.outcome, ok ? "pass" : "fail")),
      h("td", {}, h("span", { class: "case-id" }, result.case_id || "?"), " ", title),
      h("td", { class: "num" }, durationBar(result, run)),
      h("td", {}, toggle)),
    detail,
  ];
}

/** The bar's length is the test's duration, on one scale for the whole run. */
function durationBar(result, run) {
  const longest = Math.max(...run.results.map((r) => r.duration_ms), 1);
  const width = `${Math.max(2, Math.round((result.duration_ms / longest) * 100))}%`;
  return h("div", { class: "duration" },
    h("span", { class: "track" }, h("span", { class: `bar ${result.outcome}`, style: `width: ${width}` })),
    formatMs(result.duration_ms));
}

function feedbackBox(result, run) {
  const text = h("textarea", { rows: 2, placeholder: "Tell the model what to change in this case, e.g. the expected message is really …" });
  return h("div", { class: "stack" },
    h("label", { class: "field" }, `Feedback on ${result.case_id || result.test_name}`, text),
    h("div", {}, h("button", {
      type: "button", title: "The model is told never to weaken an assertion just to make a test pass.",
      onclick: () => {
        state.pendingFeedback = { text: `${result.case_id}: ${text.value}`.trim(), runId: run.run_id };
        document.dispatchEvent(new CustomEvent("go-stage", { detail: "design" }));
        toast("Feedback moved to the design stage. Ask the model to revise there.");
      },
    }, "Revise this case")));
}

function runHistory(runs, shown) {
  return h("div", { class: "panel" },
    h("h3", {}, "Earlier runs"),
    h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "Result"), h("th", {}, "Cases"), h("th", { class: "num" }, "Time"))),
      h("tbody", {}, runs.map((r) => h("tr", {
        class: `selectable ${r === shown ? "hovered" : ""}`,
        onclick: () => { shownRunId = r.run_id; renderRun(); },
      },
        h("td", { class: "small nowrap" }, formatTime(r.created_at)),
        h("td", {}, chip(r.status, statusKind(r.status))),
        h("td", {}, r.selected_cases.join(", ")),
        h("td", { class: "num" }, formatMs(r.test_duration_ms))))))));
}

function metric(label, value) {
  return h("div", { class: "metric" }, h("span", {}, label), h("b", {}, value));
}
