// Stage 2: collaborative test design and Gate 1 (approve the test plan).

import { api } from "./api.js";
import { chip, describeElement, formatTime, h, icons, mount, toast, withBusy } from "./dom.js";
import { setSuite, state } from "./state.js";

const ACTIONS = ["fill", "click", "check", "uncheck", "select_option", "press_enter"];
const EXPECTATIONS = ["visible", "hidden", "enabled", "disabled", "text_contains", "value_equals",
  "page_text_contains", "url_contains", "title_contains", "dialog_contains"];
const PAGE_LEVEL = new Set(["page_text_contains", "url_contains", "title_contains", "dialog_contains"]);
const BASES = ["requirement", "tester", "observed", "assumption"];

let draft = null;        // the tester's working copy of the plan
let draftVersion = null; // which server version the draft started from
let dirty = false;
const openCases = new Set(); // case ids the tester expanded

export function renderDesign() {
  const body = document.getElementById("design-body");
  const gate = document.getElementById("design-gate");
  if (!state.suite) {
    mount(gate);
    mount(body, newSuiteForm());
    return;
  }
  const plan = state.suite.plan;
  if (plan.version.number !== draftVersion) {
    draft = structuredClone(plan.plan);
    draftVersion = plan.version.number;
    dirty = false;
    openCases.clear();
  }
  mount(gate, versionStamp(plan.version));
  mount(body,
    h("div", { class: "grid-2" }, requirementsPanel(), feedbackPanel(plan)),
    issuesPanel(plan.issues),
    h("div", { class: "stack", id: "cases" }, draft.cases.map((c, i) => caseEditor(c, i))),
    h("div", { class: "row" },
      h("button", { type: "button", onclick: () => { const c = blankCase(); draft.cases.push(c); openCases.add(c.case_id); markDirty(); } }, "Add test case")),
    actionBar(plan),
  );
}

export function versionStamp(version) {
  return version.approved_at
    ? h("span", { class: "stamp" }, icons.check(), `v${version.number} approved ${formatTime(version.approved_at)}`)
    : h("span", { class: "stamp pending" }, `v${version.number} waiting for approval`);
}

// ---------- no suite yet: start one from the current inspection ----------

function newSuiteForm() {
  const inspection = state.inspection;
  if (!inspection) {
    return h("div", { class: "empty" }, h("strong", {}, "Inspect a page first"),
      "Test cases are grounded in the elements of an inspection. Open stage 1, inspect a page, then come back.");
  }
  const name = h("input", { type: "text", value: inspection.page_title ? `${inspection.page_title} tests` : "", required: true });
  const goal = h("textarea", { rows: 2, placeholder: "Example: cover valid, invalid and empty login, and the reset button" });
  const reqs = h("textarea", { rows: 6, placeholder: "One rule per line, e.g.\nR1: Valid credentials show \"Welcome, User!\"\nR2: Wrong credentials show \"Invalid credentials\"" });
  const notes = h("textarea", { rows: 2, placeholder: "Anything else the model should know (optional)" });
  const button = h("button", {
    class: "primary", type: "button",
    "data-busy": "The model is drafting…",
    onclick: () => withBusy(button, async () => {
      if (!goal.value.trim()) throw new Error("Describe the testing goal first.");
      toast("The model is drafting test cases…");
      const suite = await api("POST", "/api/suites", {
        inspection_id: inspection.inspection_id,
        name: name.value.trim() || "Test suite",
        testing_goal: goal.value.trim(),
        requirements_text: reqs.value,
        focus_element_ids: [...state.selected],
        tester_notes: notes.value,
      });
      setSuite(suite);
      document.dispatchEvent(new CustomEvent("suites-changed"));
      toast("The draft is ready. Review each case before approving.");
    }),
  }, "Draft test cases with the model");

  return h("div", { class: "panel stack" },
    h("h3", {}, "Start a test suite"),
    h("p", { class: "muted small" }, `From ${inspection.page_title || "the inspected page"}, `,
      state.selected.size ? `${state.selected.size} selected elements in focus.` : "whole page in scope."),
    h("div", { class: "grid-2" },
      h("div", { class: "stack" },
        h("label", { class: "field" }, "Suite name", name),
        h("label", { class: "field" }, "Testing goal", goal),
        h("label", { class: "field" }, "Notes for the model", notes)),
      h("label", { class: "field" }, "Requirements, one rule per line", reqs)),
    h("div", { class: "row" }, button));
}

// ---------- requirements, questions and feedback ----------

function requirementsPanel() {
  const suite = state.suite.suite;
  const text = h("textarea", { rows: 4, value: suite.requirements_text });
  const save = h("button", {
    type: "button",
    onclick: () => withBusy(save, async () => {
      setSuite(await api("PUT", `/api/suites/${suite.suite_id}/requirements`, { requirements_text: text.value }));
      toast("Requirements are saved, and the audit below uses the new list.");
    }),
  }, "Save requirements");
  const reqs = Object.entries(state.suite.requirements);
  return h("div", { class: "panel stack" },
    h("h3", {}, "Requirements"),
    reqs.length ? h("ul", { class: "req-list" }, reqs.map(([id, t]) => h("li", {}, h("b", {}, id), h("span", {}, t))))
      : h("p", { class: "muted" }, "No written requirements yet."),
    h("details", {}, h("summary", { class: "small" }, "Edit requirements"), h("div", { class: "stack", style: "margin-top: 8px" }, text, h("div", {}, save))));
}

function feedbackPanel(plan) {
  const questions = plan.plan.clarifying_questions || [];
  const answers = questions.map((q) => ({ q, input: h("input", { type: "text", placeholder: "Your answer" }) }));
  const feedback = h("textarea", { rows: 3, id: "feedback-input", placeholder: "Example: TC2 should also check that the password field is cleared" });
  let runId = "";
  if (state.pendingFeedback) {
    feedback.value = state.pendingFeedback.text;
    runId = state.pendingFeedback.runId;
    state.pendingFeedback = null;
  }
  const button = h("button", {
    class: "primary", type: "button",
    "data-busy": "The model is revising…",
    onclick: () => withBusy(button, async () => {
      const payload = { feedback: feedback.value, answers: {}, run_id: runId };
      answers.forEach(({ q, input }) => { if (input.value.trim()) payload.answers[q] = input.value.trim(); });
      if (dirty) throw new Error("Save or discard your edits first, so the model revises the version you see.");
      toast("The model is revising the plan…");
      setSuite(await api("POST", `/api/suites/${state.suite.suite.suite_id}/plan/revise`, payload));
      toast("Revised plan saved as a new version. Compare versions in History.");
    }),
  }, "Ask the model to revise");

  return h("div", { class: "panel stack" },
    h("h3", {}, questions.length ? `The model has ${questions.length} question${questions.length > 1 ? "s" : ""}` : "Feedback for the model"),
    questions.length ? answers.map(({ q, input }) => h("label", { class: "question" }, h("p", {}, q), input)) : null,
    (plan.plan.assumptions || []).length
      ? h("div", { class: "notice warn small" }, h("b", {}, "Assumptions to confirm"), h("ul", {}, plan.plan.assumptions.map((a) => h("li", {}, a))))
      : null,
    h("label", { class: "field" }, runId ? "Feedback (the attached test run is sent too)" : "Feedback or corrections", feedback),
    h("div", { class: "row" }, button));
}

function issuesPanel(issues) {
  const errors = issues.filter((i) => i.severity === "error");
  const warnings = issues.filter((i) => i.severity === "warning");
  if (!issues.length) {
    return h("p", { class: "audit-ok", title: "Every step and expected result uses an observed element with a unique locator, and every cited requirement exists." }, "Grounding check passed");
  }
  return h("div", { class: `notice ${errors.length ? "error" : "warn"}` },
    h("b", {}, `Grounding audit: ${errors.length} error${errors.length === 1 ? "" : "s"}, ${warnings.length} warning${warnings.length === 1 ? "" : "s"}`),
    h("ul", {}, issues.map((i) => h("li", {}, i.case_id ? `${i.case_id}: ` : "", i.message))));
}

// ---------- the case editor ----------

function blankCase() {
  const used = new Set(draft.cases.map((c) => c.case_id));
  let n = draft.cases.length + 1;
  while (used.has(`TC${n}`)) n += 1;
  return { case_id: `TC${n}`, title: "New test case", objective: "", requirement_refs: [], steps: [], expectations: [] };
}

function markDirty() {
  dirty = true;
  renderDesign();
}

function elementOptions(selectedId, allowNone = false) {
  const elements = state.suite.plan.inspection.elements;
  const options = elements.map((el) => h("option", { value: el.element_id, selected: el.element_id === selectedId }, describeElement(el)));
  if (allowNone) options.unshift(h("option", { value: "", selected: !selectedId }, "(page)"));
  if (selectedId && !elements.some((el) => el.element_id === selectedId)) {
    options.push(h("option", { value: selectedId, selected: true }, `${selectedId} (not observed)`));
  }
  return options;
}

function selectOf(values, current, onchange) {
  return h("select", { onchange }, values.map((v) => h("option", { value: v, selected: v === current }, v)));
}

function caseEditor(c, index) {
  const issues = state.suite.plan.issues.filter((i) => i.case_id === c.case_id);
  const update = (fn) => (event) => { fn(event.target); dirty = true; };
  const reqIds = Object.keys(state.suite.requirements);

  const steps = h("tbody", {}, c.steps.map((step, i) => h("tr", {},
    h("td", { class: "muted" }, String(i + 1)),
    h("td", {}, selectOf(ACTIONS, step.action, update((t) => { step.action = t.value; }))),
    h("td", {}, h("select", { onchange: update((t) => { step.element_id = t.value; }) }, elementOptions(step.element_id))),
    h("td", {}, h("input", { type: "text", value: step.value, "aria-label": "Value", oninput: update((t) => { step.value = t.value; }) })),
    h("td", {}, h("button", { type: "button", class: "danger-ghost", "aria-label": "Remove step", onclick: () => { c.steps.splice(i, 1); markDirty(); } }, "Remove")))));

  const expectations = h("tbody", {}, c.expectations.map((exp, i) => h("tr", {},
    h("td", {}, selectOf(EXPECTATIONS, exp.kind, (event) => { exp.kind = event.target.value; if (PAGE_LEVEL.has(exp.kind)) exp.element_id = ""; markDirty(); })),
    h("td", {}, PAGE_LEVEL.has(exp.kind) ? h("span", { class: "muted small" }, "page")
      : h("select", { onchange: update((t) => { exp.element_id = t.value; }) }, elementOptions(exp.element_id, true))),
    h("td", {}, h("input", { type: "text", value: exp.value, "aria-label": "Expected value", oninput: update((t) => { exp.value = t.value; }) })),
    h("td", {}, selectOf(BASES, exp.basis, update((t) => { exp.basis = t.value; }))),
    h("td", {}, h("button", { type: "button", class: "danger-ghost", "aria-label": "Remove expected result", onclick: () => { c.expectations.splice(i, 1); markDirty(); } }, "Remove")))));

  const counts = `${c.steps.length} step${c.steps.length === 1 ? "" : "s"}, ${c.expectations.length} check${c.expectations.length === 1 ? "" : "s"}`;
  const open = openCases.has(c.case_id) || issues.length > 0;
  return h("details", {
    class: "case", open,
    ontoggle: (event) => { if (event.target.open) openCases.add(c.case_id); else openCases.delete(c.case_id); },
  },
    h("summary", { class: "case-head" },
      h("span", { class: "case-id" }, c.case_id),
      h("span", { class: "case-title" }, c.title || "Untitled case"),
      h("span", { class: "case-meta" }, counts, c.requirement_refs.length ? `, checks ${c.requirement_refs.join(", ")}` : ""),
      issues.length ? chip(`${issues.length} issue${issues.length === 1 ? "" : "s"}`, issues.some((i) => i.severity === "error") ? "fail" : "warn") : null),
    h("div", { class: "case-body" },
      h("div", { class: "row" },
        h("label", { class: "field", style: "flex: 1 1 300px" }, "Title", h("input", { type: "text", value: c.title, oninput: update((t) => { c.title = t.value; }) })),
        h("button", { type: "button", class: "danger-ghost", style: "align-self: end", onclick: () => { draft.cases.splice(index, 1); markDirty(); } }, "Delete case")),
      h("label", { class: "field" }, "Objective", h("input", { type: "text", value: c.objective, placeholder: "What this case proves", oninput: update((t) => { c.objective = t.value; }) })),
      h("div", { class: "refs" }, h("span", { class: "muted small" }, "Checks requirements"),
        reqIds.length ? reqIds.map((rid) => h("label", { class: "check" },
          h("input", { type: "checkbox", checked: c.requirement_refs.includes(rid),
            onchange: (event) => {
              c.requirement_refs = event.target.checked ? [...c.requirement_refs, rid] : c.requirement_refs.filter((r) => r !== rid);
              dirty = true;
            } }), rid))
          : h("span", { class: "muted small" }, "none written"),
        c.requirement_refs.filter((r) => !reqIds.includes(r)).map((r) => chip(`${r} unknown`, "fail"))),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "#"), h("th", {}, "Action"), h("th", {}, "Element"), h("th", {}, "Value"), h("th", {}, ""))),
        steps)),
      h("div", {}, h("button", { type: "button", class: "ghost", onclick: () => { c.steps.push({ action: "click", element_id: state.suite.plan.inspection.elements[0]?.element_id || "", value: "" }); markDirty(); } }, "Add step")),
      h("div", { class: "table-wrap" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "Expected result"), h("th", {}, "Element"), h("th", {}, "Expected value"), h("th", {}, "Source"), h("th", {}, ""))),
        expectations)),
      h("div", {}, h("button", { type: "button", class: "ghost", onclick: () => { c.expectations.push({ kind: "page_text_contains", element_id: "", value: "", basis: "tester" }); markDirty(); } }, "Add expected result")),
      issues.length ? h("div", {}, issues.map((i) => h("div", { class: `issue-line ${i.severity}` }, i.message))) : null));
}

// ---------- save edits and Gate 1 ----------

function actionBar(plan) {
  const suiteId = state.suite.suite.suite_id;
  const errors = plan.issues.filter((i) => i.severity === "error").length;
  const save = h("button", {
    type: "button",
    onclick: () => withBusy(save, async () => {
      setSuite(await api("PUT", `/api/suites/${suiteId}/plan`, { plan: draft, note: "Tester edit" }));
      toast("Edits saved as a new plan version.");
    }),
  }, "Save edits");
  const discard = h("button", { type: "button", class: "ghost", onclick: () => { draftVersion = null; renderDesign(); } }, "Discard edits");

  const approve = h("button", {
    class: "approve", type: "button",
    disabled: Boolean(plan.version.approved_at) || errors > 0,
    onclick: () => withBusy(approve, async () => {
      if (dirty) throw new Error("Save your edits first, then approve the saved version.");
      const open = plan.plan.clarifying_questions.length;
      if (open && !window.confirm(`${open} question(s) are still open. Approve the plan anyway?`)) return;
      setSuite(await api("POST", `/api/suites/${suiteId}/plan/approve`, { version: plan.version.number, acknowledge_open_questions: open > 0 }));
      toast("Plan approved (Gate 1). You can now generate code.");
    }),
  }, `Approve plan v${plan.version.number}`);

  return h("div", { class: "panel row", style: "justify-content: space-between" },
    h("div", { class: "row" }, save, discard),
    h("div", { class: "row" },
      errors ? h("span", { class: "muted small" }, "Fix the issues to approve") : null,
      approve));
}
