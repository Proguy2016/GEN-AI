// Stage 5: rescan the changed page, review evidence, decide ambiguous matches,
// approve the repair (Gate 3), then approve the regenerated code and rerun affected tests.

import { api } from "./api.js";
import { chip, formatTime, h, icons, mount, toast, withBusy } from "./dom.js";
import { preselectCases } from "./run.js";
import { setSuite, state } from "./state.js";

const STATUS_CHIP = {
  unchanged: ["unchanged", "pass"],
  changed: ["locator changed", "warn"],
  ambiguous: ["needs your choice", "fail"],
  removed: ["not found", "fail"],
};

let decisions = {};       // old element id -> chosen new element id
let decisionsReport = null;
let affectedAfterRepair = null;
let rescanUrl = "";

// Plain names for the attributes compared between the old and new element.
const FIELD_NAMES = { html_id: "id", visible_text: "text", accessible_label: "label", placeholder: "placeholder",
  element_name: "name", tag: "tag", role: "role", input_type: "type", href: "link target" };      // keeps the URL the tester typed, e.g. the modified site

export function renderMaintain() {
  const body = document.getElementById("maintain-body");
  const suite = state.suite;
  if (!suite) {
    mount(body, h("div", { class: "empty" }, h("strong", {}, "No suite open"), "Maintenance compares a suite's approved plan with a fresh scan."));
    return;
  }
  const report = suite.reports[0];
  if (report && report.report_id !== decisionsReport) {
    decisions = {};
    decisionsReport = report.report_id;
  }
  mount(body, rescanForm(suite), report ? reportView(report) : null, affectedAfterRepair ? rerunPanel() : null);
}

function rescanForm(suite) {
  const url = h("input", {
    type: "url", value: rescanUrl || suite.plan.inspection.final_url, "aria-label": "URL to rescan",
    oninput: () => { rescanUrl = url.value; },
  });
  const approved = Boolean(suite.plan.version.approved_at);
  const button = h("button", {
    class: "primary", type: "button", disabled: !approved,
    "data-busy": "Rescanning the page…",
    onclick: () => withBusy(button, async () => {
      affectedAfterRepair = null;
      toast("Rescanning the page in the isolated browser…");
      setSuite(await api("POST", `/api/suites/${suite.suite.suite_id}/rescan`, { url: url.value.trim() }));
      toast("Rescan compared with the stored inspection.");
    }),
  }, "Rescan page");
  return h("div", { class: "panel stack" },
    h("h3", {}, "Rescan"),
    h("div", { class: "row" }, h("div", { style: "flex: 1 1 420px" }, url), button,
      !approved ? h("span", { class: "muted small" }, icons.lock(), " Needs an approved plan") : null));
}

function reportView(report) {
  const counts = {};
  report.changes.forEach((c) => { counts[c.status] = (counts[c.status] || 0) + 1; });
  const needsChoice = report.changes.filter((c) => c.status === "ambiguous" || c.status === "removed");
  const missing = needsChoice.filter((c) => !decisions[c.old_element_id]);
  const nothingToDo = report.changes.every((c) => c.status === "unchanged");

  const apply = h("button", {
    class: "approve", type: "button",
    disabled: Boolean(report.applied_at) || missing.length > 0 || nothingToDo,
    onclick: () => withBusy(apply, async () => {
      const result = await api("POST", `/api/suites/${state.suite.suite.suite_id}/repairs/${report.report_id}/apply`, { decisions });
      affectedAfterRepair = result.affected_cases || [];
      setSuite(result);
      toast("Repair approved (Gate 3). A new plan and code version were created.");
    }),
  }, "Approve repair");

  return h("div", { class: "stack" },
    h("div", { class: "row" },
      h("h3", {}, "What changed"),
      Object.entries(counts).map(([status, n]) => chip(`${n} ${STATUS_CHIP[status][0]}`, STATUS_CHIP[status][1]))),
    report.changes.map((change) => changeCard(change, report)),
    h("div", { class: "panel row", style: "justify-content: flex-end" },
      report.applied_at
        ? h("span", { class: "stamp" }, icons.check(), `Repair applied ${formatTime(report.applied_at)}`)
        : [
            nothingToDo ? h("span", { class: "muted small" }, "Every element was found; nothing to repair.") : null,
            missing.length ? h("span", { class: "muted small" }, `Pick a match for ${missing.map((c) => c.old_summary).join(", ")} first.`) : null,
            apply,
          ]));
}

function changeCard(change, report) {
  const [label, kind] = STATUS_CHIP[change.status];
  const chooser = change.status !== "unchanged" && !report.applied_at;
  const current = decisions[change.old_element_id] || change.proposed_element_id;
  const chosen = change.candidates.find((c) => c.element_id === current);

  const rows = change.candidates.map((cand) => h("tr", {},
    chooser ? h("td", {}, h("input", {
      type: "radio", name: `pick-${change.old_element_id}`, value: cand.element_id,
      checked: current === cand.element_id, "aria-label": `Use ${cand.summary}`,
      onchange: () => { decisions[change.old_element_id] = cand.element_id; renderMaintain(); },
    })) : null,
    h("td", {}, cand.summary, h("div", { class: "sub" },
      !cand.locator ? "cannot be located" : cand.locator.is_unique ? "found uniquely" : `${cand.locator.match_count} matches on the page`)),
    h("td", { class: "num" }, `${Math.round(cand.score * 100)}%`),
    h("td", {}, cand.changes.length
      ? h("table", { class: "evidence" }, h("tbody", {}, cand.changes.map((d) => h("tr", {},
          h("td", { class: "muted" }, FIELD_NAMES[d.field] || d.field), h("td", { class: "old" }, d.old || "(empty)"), h("td", { class: "new" }, d.new || "(empty)")))))
      : h("span", { class: "muted small" }, "nothing"))));

  return h("details", { class: "change", open: change.status !== "unchanged" },
    h("summary", { class: "change-head" },
      h("span", { class: "change-what" }, h("b", {}, change.old_summary)),
      h("span", { class: "row" },
        change.affected_cases.length ? h("span", { class: "muted small" }, `Used by ${change.affected_cases.join(", ")}`) : null,
        chip(label, kind))),
    h("div", { class: "change-body" },
      h("p", {}, change.explanation),
      change.status !== "unchanged" && change.candidates.length ? h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, chooser ? h("th", {}, "Use") : null, h("th", {}, "On the new page"), h("th", { class: "num" }, "Match"), h("th", {}, "What changed (old to new)"))),
        h("tbody", {}, rows))) : null,
      h("details", {}, h("summary", { class: "small" }, "Locators"),
        h("div", { class: "locator small", style: "margin-top: 6px" }, "Before: ", change.old_locator || "none"),
        chosen?.locator ? h("div", { class: "locator small" }, "After: ", chosen.locator.expression) : null)));
}

function rerunPanel() {
  const suite = state.suite;
  const code = suite.code;
  const cases = affectedAfterRepair;
  const button = h("button", {
    class: "approve", type: "button",
    "data-busy": "Running affected tests…",
    onclick: () => withBusy(button, async () => {
      if (!code.version.approved_at) {
        if (!code.validation.ok) throw new Error("The regenerated code failed validation. Review it in stage 3.");
        await api("POST", `/api/suites/${suite.suite.suite_id}/code/approve`, { version: code.version.number });
      }
      toast(`Running ${cases.join(", ")} in a visible browser…`);
      const next = await api("POST", `/api/suites/${suite.suite.suite_id}/runs`, { case_ids: cases });
      affectedAfterRepair = null;
      preselectCases(cases);
      setSuite(next);
      document.dispatchEvent(new CustomEvent("go-stage", { detail: "run" }));
    }),
  }, `Approve code v${code.version.number} and rerun ${cases.length} affected test${cases.length === 1 ? "" : "s"}`);
  return h("div", { class: "notice ok row", style: "justify-content: space-between" },
    h("span", { title: "Steps and expected results are unchanged; only element references moved." }, `Repair saved as plan v${suite.plan.version.number} and code v${code.version.number}. Affected: ${cases.join(", ") || "none"}.`),
    h("div", { class: "row" },
      h("button", { type: "button", onclick: () => document.dispatchEvent(new CustomEvent("go-stage", { detail: "code" })) }, "Review code first"),
      cases.length ? button : null));
}
