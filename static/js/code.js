// Stage 3: generated Page Object Model code, its validation report, and Gate 2.

import { api } from "./api.js";
import { chip, h, icons, mount, toast, withBusy } from "./dom.js";
import { versionStamp } from "./design.js";
import { setSuite, state } from "./state.js";

let openFile = null;
let edits = {};        // path -> edited source (not saved yet)
let editsVersion = null;

export function renderCode() {
  const body = document.getElementById("code-body");
  const gate = document.getElementById("code-gate");
  const suite = state.suite;
  if (!suite) {
    mount(gate);
    mount(body, h("div", { class: "empty" }, h("strong", {}, "No suite open"), "Create or open a test suite first."));
    return;
  }
  const plan = suite.plan;
  const code = suite.code;
  const suiteId = suite.suite.suite_id;

  const generate = h("button", {
    class: code ? "" : "primary", type: "button",
    disabled: !plan.version.approved_at,
    onclick: () => withBusy(generate, async () => {
      setSuite(await api("POST", `/api/suites/${suiteId}/code/generate`));
      toast("Code generated and validated.");
    }),
  }, `Generate code from plan v${plan.version.number}`);

  const outdated = code && code.version.based_on !== plan.version.number;
  const header = h("div", { class: "panel row", style: "justify-content: space-between" },
    h("div", { class: "row" }, generate,
      !plan.version.approved_at ? h("span", { class: "muted small" }, h("span", {}, icons.lock()), " Approve the test plan first (Gate 1)") : null,
      outdated ? chip(`Code is from plan v${code.version.based_on}; latest plan is v${plan.version.number}`, "warn") : null),
    code ? h("span", { class: "muted small" }, `Code v${code.version.number}, ${code.version.source}: ${code.version.note}`) : null);

  if (!code) {
    mount(gate);
    mount(body, header, h("div", { class: "empty" }, h("strong", {}, "No code yet"),
      "Once the plan is approved, the assistant renders it as pytest + Playwright tests with a page object."));
    return;
  }
  if (code.version.number !== editsVersion) {
    edits = {};
    editsVersion = code.version.number;
  }
  const paths = Object.keys(code.files).filter((p) => p !== "pages/__init__.py").sort((a, b) => (a.startsWith("tests") ? -1 : 1) - (b.startsWith("tests") ? -1 : 1) || a.localeCompare(b));
  if (!paths.includes(openFile)) openFile = paths[0];

  mount(gate, versionStamp(code.version));
  mount(body, header,
    editorPanel(code, paths),
    validationPanel(code),
    approveBar(code, suiteId));
}

function editorPanel(code, paths) {
  const area = h("textarea", {
    class: "code", spellcheck: "false", "aria-label": `Source of ${openFile}`,
    value: edits[openFile] ?? code.files[openFile],
    oninput: (event) => { edits[openFile] = event.target.value; saveButton.disabled = false; },
  });
  const saveButton = h("button", {
    type: "button", disabled: Object.keys(edits).length === 0,
    onclick: () => withBusy(saveButton, async () => {
      const files = { ...code.files, ...edits };
      setSuite(await api("PUT", `/api/suites/${state.suite.suite.suite_id}/code`, { files, note: "Tester edit during code review" }));
      toast("Edited code saved as a new version and re-validated.");
    }),
  }, "Save edits as a new version");

  return h("div", { class: "panel" },
    h("div", { class: "tabs", role: "tablist" }, paths.map((p) => h("button", {
      type: "button", role: "tab", "aria-selected": p === openFile ? "true" : "false",
      onclick: () => { openFile = p; renderCode(); },
    }, p, edits[p] !== undefined ? " (edited)" : ""))),
    area,
    h("div", { class: "row", style: "margin-top: 8px" }, saveButton,
      h("span", { class: "muted small" }, "Edits are validated again: you cannot approve code with an unobserved locator.")));
}

function validationPanel(code) {
  const v = code.validation;
  const line = (ok, title, errors) => h("div", { class: "check-row" },
    h("span", { style: `color: var(--${ok ? "pass" : "fail"})` }, ok ? icons.check() : "x"),
    h("div", {}, h("b", {}, title), errors.length ? h("ul", { class: "small", style: "margin: 4px 0 0; padding-left: 16px" }, errors.map((e) => h("li", {}, e))) : null));

  return h("div", { class: "panel stack" },
    h("h3", {}, "Checks before execution"),
    h("div", { class: "checks" },
      line(v.syntax_errors.length === 0, "Python syntax (ast.parse)", v.syntax_errors),
      line(v.safety_errors.length === 0, "Safety rules (imports, calls, target host)", v.safety_errors),
      line(v.locator_errors.length === 0, "Locators verified against the inspection", v.locator_errors)),
    h("div", { class: "table-wrap" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "Line"), h("th", {}, "Locator"), h("th", {}, "Result"))),
      h("tbody", {}, v.locator_checks.map((c) => h("tr", {},
        h("td", { class: "mono small" }, `${c.file.split("/").pop()}:${c.line}`),
        h("td", { class: "locator" }, c.expression),
        h("td", {}, c.status === "verified" ? chip(`${c.element_id}, unique`, "pass")
          : c.status === "page_level" ? chip("page body", "info")
          : c.status === "not_unique" ? chip(`${c.match_count} matches`, "warn")
          : chip("not observed", "fail"))))))));
}

function approveBar(code, suiteId) {
  const approve = h("button", {
    class: "approve", type: "button",
    disabled: Boolean(code.version.approved_at) || !code.validation.ok,
    onclick: () => withBusy(approve, async () => {
      if (Object.keys(edits).length) throw new Error("Save your edits first; only saved, validated code can be approved.");
      setSuite(await api("POST", `/api/suites/${suiteId}/code/approve`, { version: code.version.number }));
      toast("Code approved for execution (Gate 2).");
    }),
  }, `Approve code v${code.version.number} for execution`);
  return h("div", { class: "panel row", style: "justify-content: flex-end" },
    !code.validation.ok ? h("span", { class: "muted small" }, "All three checks must pass before approval.") : null,
    approve);
}
