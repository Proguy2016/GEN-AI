// Stage 1: inspect a page, select elements, and (Phase 1) ask the model about them.

import { api } from "./api.js";
import { chip, describeElement, formatMs, h, mount, toast, withBusy } from "./dom.js";
import { notify, state } from "./state.js";

const resultBox = () => document.getElementById("inspect-result");
let hoveredId = null;
let filterText = "";

export function initInspect() {
  document.getElementById("inspect-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    const button = document.getElementById("btn-inspect");
    await withBusy(button, async () => {
      toast("Opening a visible browser to inspect the page…");
      const record = await api("POST", "/api/inspections", {
        url: document.getElementById("url-input").value.trim(),
        scope_selector: document.getElementById("scope-input").value.trim(),
        visible_only: document.getElementById("visible-only-input").checked,
      });
      showInspection(record);
      await refreshInspectionList();
      toast(`Found ${record.elements.length} interactive elements in ${formatMs(record.browser_duration_ms)}.`);
    });
  });

  document.getElementById("history-select").addEventListener("change", async (event) => {
    if (!event.target.value) return;
    await withBusy(null, async () => showInspection(await api("GET", `/api/inspections/${event.target.value}`)));
  });
  refreshInspectionList();
}

export async function refreshInspectionList() {
  const select = document.getElementById("history-select");
  const items = await api("GET", "/api/inspections").catch(() => []);
  mount(select, h("option", { value: "" }, "Saved inspections"),
    items.map((item) => h("option", { value: item.inspection_id },
      `${item.page_title || item.source_url} (${item.element_count} elements, ${new Date(item.created_at).toLocaleTimeString()})`)));
}

export function showInspection(record) {
  state.inspection = record;
  state.selected = new Set();
  document.getElementById("url-input").value = record.source_url;
  renderInspection();
  notify();
}

function renderInspection() {
  const record = state.inspection;
  if (!record) return;
  mount(resultBox(),
    h("div", { class: "panel row", style: "justify-content: space-between" },
      h("div", { class: "stack", style: "gap: 2px" },
        h("h3", {}, record.page_title || "(page has no title)"),
        h("span", { class: "muted small mono" }, record.final_url)),
      h("div", { class: "timing" },
        metric("Elements", `${record.elements.length}${record.total_matched_elements > record.elements.length ? ` of ${record.total_matched_elements}` : ""}`),
        metric("Scope", record.scope_selector || "whole page"),
        metric("Browser time", formatMs(record.browser_duration_ms)),
        h("a", { class: "button", href: `/api/inspections/${record.inspection_id}/export`, download: "" }, "Export JSON"))),
    h("div", { class: "grid-2" },
      h("div", { class: "panel" }, elementsTable(record)),
      h("div", { class: "panel" },
        h("div", { class: "panel-head" }, h("h3", {}, "Screenshot")),
        screenshot(record))),
    analysisPanel(record),
  );
}

function metric(label, value) {
  return h("div", { class: "metric" }, h("span", {}, label), h("b", {}, value));
}

function elementsTable(record) {
  const counter = h("span", { class: "muted small", id: "selected-count" }, `${state.selected.size} selected`);
  const search = h("input", {
    type: "text", placeholder: "Filter by text, tag or id", value: filterText, "aria-label": "Filter elements",
    oninput: (event) => { filterText = event.target.value.toLowerCase(); redrawRows(); },
  });
  const tbody = h("tbody", { id: "elements-tbody" });

  function redrawRows() {
    const rows = record.elements.filter((el) =>
      !filterText || JSON.stringify([el.element_id, el.tag, el.visible_text, el.accessible_label, el.placeholder, el.html_id]).toLowerCase().includes(filterText));
    mount(tbody, rows.map((el) => elementRow(el)));
  }
  redrawRows();

  return h("div", { class: "stack" },
    h("div", { class: "panel-head", style: "margin: 0" },
      h("h3", {}, "Interactive elements"), counter),
    h("div", { class: "row" }, h("div", { style: "flex: 1" }, search),
      h("button", { type: "button", onclick: () => { record.elements.forEach((el) => state.selected.add(el.element_id)); refreshSelection(); } }, "Select all"),
      h("button", { type: "button", onclick: () => { state.selected.clear(); refreshSelection(); } }, "Clear")),
    h("div", { class: "table-wrap elements-scroll" },
      h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, ""), h("th", {}, "Element"), h("th", {}, "Recommended locator"), h("th", { class: "num" }, "Matches"))),
        tbody)));
}

function elementRow(el) {
  const locator = el.recommended_locator;
  const row = h("tr", {
    class: `selectable ${state.selected.has(el.element_id) ? "hovered" : ""}`,
    "data-eid": el.element_id,
    onmouseenter: () => { hoveredId = el.element_id; drawBoxes(); },
    onmouseleave: () => { hoveredId = null; drawBoxes(); },
    onclick: (event) => {
      if (event.target.tagName !== "INPUT") toggle(el.element_id);
    },
  },
    h("td", {}, h("input", { type: "checkbox", checked: state.selected.has(el.element_id), "aria-label": `Select ${el.element_id}`, onchange: () => toggle(el.element_id) })),
    h("td", {},
      h("div", { class: "mono" }, el.element_id),
      h("div", { class: "sub attr-line" }, describeElement(el).replace(`${el.element_id}  `, ""),
        el.required ? "  required" : "", el.disabled ? "  disabled" : "")),
    h("td", {}, locator ? h("span", { class: "locator" }, locator.expression) : h("span", { class: "muted" }, "none")),
    h("td", { class: "num" }, locator ? chip(String(locator.match_count), locator.is_unique ? "pass" : "warn") : chip("0", "fail")),
  );
  return row;
}

function toggle(elementId) {
  if (state.selected.has(elementId)) state.selected.delete(elementId);
  else state.selected.add(elementId);
  refreshSelection();
}

function refreshSelection() {
  document.querySelectorAll("#elements-tbody tr").forEach((row) => {
    const selected = state.selected.has(row.dataset.eid);
    row.classList.toggle("hovered", selected);
    row.querySelector("input").checked = selected;
  });
  const counter = document.getElementById("selected-count");
  if (counter) counter.textContent = `${state.selected.size} selected`;
  drawBoxes();
  notify();
}

function screenshot(record) {
  const layer = h("div", { id: "box-layer" });
  const img = h("img", { src: `/api/runs/${record.inspection_id}/screenshot`, alt: `Screenshot of ${record.page_title || record.final_url}` });
  img.addEventListener("load", drawBoxes);
  // The frame is exactly the image's size, so box percentages match the full-page
  // screenshot even when the outer .shot only shows part of it and scrolls.
  return h("div", { class: "shot", id: "shot" }, h("div", { class: "shot-frame" }, img, layer));
}

function drawBoxes() {
  const record = state.inspection;
  const layer = document.getElementById("box-layer");
  if (!record || !layer) return;
  const width = record.screenshot_width || 1280;
  const height = record.screenshot_height || 800;
  const shown = record.elements.filter((el) => el.bbox && (state.selected.has(el.element_id) || el.element_id === hoveredId));
  mount(layer, shown.map((el) => h("div", {
    class: `box ${el.element_id === hoveredId ? "hovered" : "selected"}`,
    style: `left:${(el.bbox.x / width) * 100}%;top:${(el.bbox.y / height) * 100}%;width:${(el.bbox.width / width) * 100}%;height:${(el.bbox.height / height) * 100}%`,
  }, h("span", {}, el.element_id))));
  // Keep the hovered element in view inside the scrolling screenshot.
  const hovered = layer.querySelector(".box.hovered");
  const shot = document.getElementById("shot");
  if (hovered && shot) {
    const top = hovered.offsetTop, bottom = top + hovered.offsetHeight;
    if (top < shot.scrollTop || bottom > shot.scrollTop + shot.clientHeight) {
      shot.scrollTop = Math.max(0, top - shot.clientHeight / 3);
    }
  }
}

// ---- Phase 1: ask the model about the selected elements ----

function analysisPanel(record) {
  const goal = h("textarea", { id: "goal-input", rows: 2, placeholder: "Example: check that a wrong password shows an error" });
  const notes = h("textarea", { id: "notes-input", rows: 2, placeholder: "Known rules, expected messages (optional)" });
  const fresh = h("input", { type: "checkbox", id: "force-fresh-input" });
  const output = h("div", { id: "analysis-output" });
  const button = h("button", {
    class: "primary", type: "button",
    "data-busy": "The model is analysing…",
    onclick: () => withBusy(button, async () => {
      if (state.selected.size === 0) throw new Error("Select at least one element first.");
      const resp = await api("POST", "/api/analyze", {
        inspection_id: record.inspection_id,
        selected_element_ids: [...state.selected],
        testing_goal: goal.value.trim() || "Summarise these elements and suggest what to test",
        notes: notes.value.trim(),
        force_fresh: fresh.checked,
      });
      renderAnalysis(resp, output);
    }),
  }, "Ask the model about selection");

  // Phase 1 feature: folded away so the inspection results stay the focus.
  return h("details", { class: "panel fold", id: "analysis-panel" },
    h("summary", {}, h("h3", {}, "Ask the model about the selection")),
    h("div", { class: "grid-2" },
      h("label", { class: "field" }, "Testing goal", goal),
      h("label", { class: "field" }, "Notes", notes)),
    h("div", { class: "row" }, button, h("label", { class: "check" }, fresh, "Force a fresh call (skip reuse)")),
    output);
}

export function renderAnalysis(resp, output = document.getElementById("analysis-output")) {
  const { analysis, telemetry, averages } = resp;
  output.closest("details")?.setAttribute("open", "");
  const list = (items, render) => items.length ? h("ul", {}, items.map((item) => h("li", {}, render(item)))) : h("p", { class: "muted" }, "None");
  mount(output,
    h("div", { class: "timing" },
      h("div", { class: "metric" }, h("span", {}, "Model response"), h("b", {}, telemetry.is_reused ? "reused (0 ms)" : formatMs(telemetry.model_response_ms))),
      h("div", { class: "metric" }, h("span", {}, "Browser inspection"), h("b", {}, formatMs(telemetry.browser_duration_ms))),
      h("div", { class: "metric" }, h("span", {}, `Tokens (${telemetry.token_source})`), h("b", {}, `${telemetry.prompt_tokens} in / ${telemetry.output_tokens} out`)),
      h("div", { class: "metric" }, h("span", {}, "Model version"), h("b", { class: "mono small" }, telemetry.model_version)),
      h("div", { class: "metric" }, h("span", {}, "Session average"), h("b", {}, formatMs(averages.session_avg_model_ms)))),
    telemetry.unverified_element_ids.length
      ? h("div", { class: "notice warn" }, "The model cited element ids that were not selected: ", telemetry.unverified_element_ids.join(", "))
      : h("div", { class: "notice ok" }, "Every element id the model cited was observed and selected."),
    h("p", { id: "out-summary" }, analysis.summary),
    h("div", { class: "grid-2" },
      h("div", {}, h("h3", {}, "Observations"), h("div", { id: "out-observations" }, list(analysis.observations, (o) => [h("b", { class: "mono" }, o.element_id), " ", o.detail]))),
      h("div", {}, h("h3", {}, "Suggested next steps"), h("div", { id: "out-actions" }, list(analysis.suggested_next_actions, (a) => [h("b", {}, a.title), ": ", a.rationale])))),
    h("div", { class: "grid-2" },
      h("div", {}, h("h3", {}, "Assumptions and unknowns"), h("div", { id: "out-assumptions" }, list(analysis.assumptions_and_unknowns, (t) => t))),
      h("div", {}, h("h3", {}, "Questions for you"), h("div", { id: "out-questions" }, list(analysis.clarifying_questions, (t) => t)))),
  );
}
