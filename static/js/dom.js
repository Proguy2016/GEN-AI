// Small DOM helpers.
//
// Safety rule for the whole UI: text from webpages or from the model is ALWAYS put into
// the page with textContent (through h()), never with innerHTML. That way a label like
// <img onerror=...> on an inspected page shows up as plain text and cannot run.

/**
 * Create an element. h("button", { class: "primary", onclick: fn }, "Save")
 * - attrs starting with "on" become event listeners
 * - other attrs are set with setAttribute (values are plain strings, not HTML)
 * - children may be strings (added as text), nodes, arrays, null or false (skipped)
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on") && typeof value === "function") {
      el.addEventListener(key.slice(2), value);
    } else if (key === "value") {
      el.value = value;
    } else if (key === "checked" || key === "disabled" || key === "selected") {
      el[key] = Boolean(value);
    } else {
      el.setAttribute(key, value === true ? "" : String(value));
    }
  }
  appendChildren(el, children);
  return el;
}

function appendChildren(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

/** Replace everything inside a container. */
export function mount(container, ...children) {
  container.replaceChildren();
  appendChildren(container, children);
}

export function chip(text, kind = "") {
  return h("span", { class: `chip ${kind}` }, text);
}

export function formatMs(ms) {
  if (ms === null || ms === undefined) return "n/a";
  return ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`;
}

export function formatTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? String(iso) : date.toLocaleString();
}

let toastTimer = null;
export function toast(message, kind = "") {
  const el = document.getElementById("toast");
  const hide = () => { el.className = "toast"; };
  clearTimeout(toastTimer);
  el.className = `toast show ${kind}`;
  if (kind === "error") {
    // An error stays until the tester dismisses it, so it cannot vanish before it is read.
    mount(el, h("span", {}, message), h("button", { type: "button", onclick: hide }, "Dismiss"));
  } else {
    el.textContent = message;
    toastTimer = setTimeout(hide, 3500);
  }
}

/**
 * Run an async action with a busy button, and show errors as a toast.
 * Slow actions (a browser run, a model call) give the button a data-busy text: while it
 * runs, the button says what is happening and counts the seconds, e.g. "Running tests… 6 s".
 */
export async function withBusy(button, action) {
  const label = button ? button.textContent : "";
  const busyText = button?.dataset.busy || "";
  let timer = null;
  if (button) {
    button.disabled = true;
    if (busyText) {
      const started = Date.now();
      const tick = () => { button.textContent = `${busyText} ${Math.round((Date.now() - started) / 1000)} s`; };
      tick();
      timer = setInterval(tick, 1000);
      button.classList.add("busy-text");
    } else {
      button.classList.add("busy");
    }
  }
  try {
    return await action();
  } catch (err) {
    toast(err.message || String(err), "error");
    return null;
  } finally {
    clearInterval(timer);
    if (button) {
      button.disabled = false;
      button.classList.remove("busy", "busy-text");
      if (busyText) button.textContent = label;
    }
  }
}

/** Short description of an observed element, e.g. el_004 button "Log in". */
export function describeElement(el) {
  if (!el) return "";
  const text = el.accessible_label || el.placeholder || el.visible_text || el.element_name || el.html_id;
  return `${el.element_id}  ${el.tag}${text ? ` "${String(text).slice(0, 40)}"` : ""}`;
}

export const icons = {
  check: () => svg('<path d="M5 12l4 4 10-10"/>'),
  lock: () => svg('<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>'),
};

function svg(paths) {
  // Static, trusted markup written in this file (never data), so innerHTML is fine here.
  const el = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  el.setAttribute("width", "14");
  el.setAttribute("height", "14");
  el.setAttribute("viewBox", "0 0 24 24");
  el.setAttribute("fill", "none");
  el.setAttribute("stroke", "currentColor");
  el.setAttribute("stroke-width", "2.2");
  el.setAttribute("aria-hidden", "true");
  el.innerHTML = paths;
  return el;
}
