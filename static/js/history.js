// Stage 6: version list, text diff between any two versions, restore.

import { api } from "./api.js";
import { chip, formatTime, h, mount, toast, withBusy } from "./dom.js";
import { setSuite, state } from "./state.js";

let kind = "plan";
let compare = { old: null, new: null };

export async function renderHistory() {
  const body = document.getElementById("history-body");
  const suite = state.suite;
  if (!suite) {
    mount(body, h("div", { class: "empty" }, h("strong", {}, "No suite open"), "Versions belong to a test suite."));
    return;
  }
  const suiteId = suite.suite.suite_id;
  const versions = await api("GET", `/api/suites/${suiteId}/versions/${kind}`).catch(() => []);
  if (versions.length && (compare.old === null || compare.new === null || compare.kind !== kind)) {
    compare = { kind, new: versions.at(-1).number, old: versions.at(-2)?.number ?? versions.at(-1).number };
  }

  const diffBox = h("div", {});
  const tabs = h("div", { class: "tabs", role: "tablist" }, ["plan", "code"].map((k) => h("button", {
    type: "button", role: "tab", "aria-selected": k === kind ? "true" : "false",
    onclick: () => { kind = k; compare = { old: null, new: null }; renderHistory(); },
  }, k === "plan" ? "Test plan versions" : "Code versions")));

  const table = h("div", { class: "table-wrap" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Old"), h("th", {}, "New"), h("th", {}, "Version"), h("th", {}, "Source"), h("th", {}, "Note"), h("th", {}, "Approved"), h("th", {}, "Created"), h("th", {}, ""))),
    h("tbody", {}, [...versions].reverse().map((v) => {
      const restore = h("button", {
        type: "button", class: "ghost",
        onclick: () => withBusy(restore, async () => {
          if (!window.confirm(`Restore ${kind} v${v.number}? It is copied into a new version that must be approved again.`)) return;
          setSuite(await api("POST", `/api/suites/${suiteId}/versions/${kind}/${v.number}/restore`));
          compare = { old: null, new: null };
          toast(`Restored ${kind} v${v.number} as a new version.`);
          renderHistory();
        }),
      }, "Restore");
      return h("tr", {},
        h("td", {}, h("input", { type: "radio", name: "diff-old", checked: compare.old === v.number, "aria-label": `Compare from v${v.number}`, onchange: () => { compare.old = v.number; showDiff(diffBox, suiteId); } })),
        h("td", {}, h("input", { type: "radio", name: "diff-new", checked: compare.new === v.number, "aria-label": `Compare to v${v.number}`, onchange: () => { compare.new = v.number; showDiff(diffBox, suiteId); } })),
        h("td", { class: "mono" }, `v${v.number}`, kind === "code" && v.based_on ? h("div", { class: "sub" }, `plan v${v.based_on}`) : null),
        h("td", {}, chip(v.source, v.source === "repair" ? "warn" : v.source === "restore" ? "info" : "")),
        h("td", { class: "small" }, v.note),
        h("td", {}, v.approved_at ? chip("approved", "pass") : h("span", { class: "muted small" }, "no")),
        h("td", { class: "small" }, formatTime(v.created_at)),
        h("td", {}, restore));
    }))));

  mount(body, h("div", { class: "panel stack" }, tabs, versions.length ? table : h("p", { class: "muted" }, "No versions yet.")), diffBox);
  if (versions.length) showDiff(diffBox, suiteId);
}

async function showDiff(box, suiteId) {
  if (compare.old === compare.new) {
    mount(box, h("div", { class: "panel muted" }, "Pick two different versions to compare."));
    return;
  }
  const result = await api("GET", `/api/suites/${suiteId}/versions/${kind}/diff?old=${compare.old}&new=${compare.new}`);
  const lines = result.diff ? result.diff.split("\n") : [];
  mount(box, h("div", { class: "panel stack" },
    h("h3", {}, `${kind === "plan" ? "Plan" : "Code"}: v${compare.old} compared with v${compare.new}`),
    lines.length
      ? h("pre", { class: "diff mono", id: "diff-view" }, lines.map((line) => h("div", {
          class: line.startsWith("+++") || line.startsWith("---") ? "meta" : line.startsWith("@@") ? "hunk" : line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "",
        }, line || " ")))
      : h("p", { class: "muted" }, "These versions have identical content.")));
}
