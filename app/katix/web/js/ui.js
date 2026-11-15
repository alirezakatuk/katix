// Component layer: plain DOM builders, no framework. All text goes through textContent; markdown is rendered to DOM nodes (never innerHTML).
import { t as tt } from "/js/i18n.js";
import { icon } from "/js/icons.js";
import { faceStepup, hostAssertion } from "/js/strong.js";
import { api, send, errText } from "/js/api.js";
import { haptic } from "/js/gestures.js";

// Native replaceChildren/append/prepend turn null/undefined/false into the TEXT "null"/"undefined"/"false" (found by the first-run QA): drop them and flatten arrays instead.
for (const m of ["replaceChildren", "append", "prepend"]) {
  const orig = Element.prototype[m];
  Element.prototype[m] = function (...a) { return orig.apply(this, a.flat(Infinity).filter((x) => x != null && x !== false)); };
}
export function h(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k === "style") Object.assign(n.style, v);               // CSSOM only: compatible with the strict CSP
    else if (k === "dataset") Object.assign(n.dataset, v);
    else if (k === "value") n.value = v;
    else if (k === "checked") n.checked = !!v;
    else if (v === true) n.setAttribute(k, "");
    else n.setAttribute(k, v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) n.append(c.nodeType ? c : document.createTextNode(String(c)));
  return n;
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const clear = (n) => { n.replaceChildren(); return n; };

// ---------- primitives
export function Button({ label, icon: ic, variant = "", size = "", onclick, type = "button", title, disabled, loading, cls = "" } = {}) {
  const b = h("button", { class: `btn ${variant} ${size} ${!label ? "icon" : ""} ${cls}`.trim(), type, title, "aria-label": !label ? title : null, disabled, onclick: async (e) => {
    if (!onclick) return;
    b.classList.add("loading");
    try { await onclick(e); } finally { b.classList.remove("loading"); }
  } }, ic ? icon(ic) : null, label ? h("span", {}, label) : null);
  if (loading) b.classList.add("loading");
  return b;
}
export const IconButton = (o) => Button({ ...o, label: null, variant: o.variant || "ghost" });
export function Field(label, control, hint) { return h("div", { class: "field" }, label ? h("label", { class: "label" }, label) : null, control, hint ? h("div", { class: "hint" }, hint) : null); }
export const Input = (o = {}) => h("input", { class: "input", type: "text", ...o });
export const Textarea = (o = {}) => h("textarea", { class: "textarea", rows: 3, ...o });
export function Select(options, value, onchange, props = {}) {
  const s = h("select", { class: "select", onchange: (e) => onchange && onchange(e.target.value), ...props }, options.map(([v, t]) => h("option", { value: v }, t)));
  s.value = value; return s;
}
export function Switch(value, onchange, label) {
  const b = h("button", { class: "switch", role: "switch", type: "button", "aria-checked": String(!!value), "aria-label": label, onclick: () => { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(v)); onchange && onchange(v); } });
  return b;
}
export function Segmented(options, value, onchange, label) {
  const wrap = h("div", { class: "seg", role: "group", "aria-label": label });
  const paint = (v) => wrap.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.v === String(v))));
  options.forEach(([v, t, ic]) => wrap.append(h("button", { type: "button", dataset: { v }, onclick: () => { paint(v); onchange && onchange(v); } }, ic ? icon(ic) : null, t)));
  paint(value); return wrap;
}
export function Chips(options, selected, onchange) {
  const sel = new Set(selected);
  const wrap = h("div", { class: "chips" });
  options.forEach(([v, t]) => { const b = h("button", { class: "chip", type: "button", "aria-pressed": String(sel.has(v)), onclick: () => { sel.has(v) ? sel.delete(v) : sel.add(v); b.setAttribute("aria-pressed", String(sel.has(v))); onchange([...options.map(([x]) => x).filter((x) => sel.has(x))]); } }, t); wrap.append(b); });
  return wrap;
}
export function Swatches(colors, value, onchange) {
  const w = h("div", { class: "swatches" });
  colors.forEach((c) => { const b = h("button", { class: "swatch", type: "button", "aria-label": c, "aria-pressed": String(c.toLowerCase() === String(value).toLowerCase()), style: { background: c }, onclick: () => { w.querySelectorAll(".swatch").forEach((x) => x.setAttribute("aria-pressed", "false")); b.setAttribute("aria-pressed", "true"); onchange(c); } }); w.append(b); });
  return w;
}
export const Badge = (text, kind = "") => h("span", { class: `badge ${kind}` }, text);
export const Dot = (kind = "") => h("span", { class: `dot ${kind}` });
export function Check(checked, onchange, label) {
  const b = h("button", { class: "check", type: "button", role: "checkbox", "aria-checked": String(!!checked), "aria-label": label, onclick: () => { const v = b.getAttribute("aria-checked") !== "true"; b.setAttribute("aria-checked", String(v)); haptic(8); onchange && onchange(v); } }, icon("check"));
  return b;
}
export function Card({ title, icon: ic, desc, actions, cls = "" } = {}, ...body) {
  return h("section", { class: `card ${cls}` }, title ? h("header", {}, h("h3", {}, ic ? icon(ic) : null, title), h("div", { class: "grow" }), actions || null) : null, desc ? h("div", { class: "desc" }, desc) : null, ...body);
}
export function Tabs(items, value, onchange) {
  const w = h("div", { class: "tabs", role: "tablist" });
  items.forEach(([v, t]) => w.append(h("button", { role: "tab", "aria-selected": String(v === value), onclick: () => { w.querySelectorAll("button").forEach((b) => b.setAttribute("aria-selected", "false")); w.querySelector(`[data-v="${v}"]`).setAttribute("aria-selected", "true"); onchange(v); }, dataset: { v } }, t)));
  return w;
}
export function Skeleton(lines = 3, tall = false) {
  return h("div", { class: "col", "aria-busy": "true" }, Array.from({ length: lines }, (_, i) => h("div", { class: "skeleton", style: { height: tall ? "64px" : "16px", width: i === lines - 1 ? "60%" : "100%" } })));
}
export function Empty({ icon: ic = "info", title, text, action } = {}) {
  return h("div", { class: "empty" }, h("div", { class: "art" }, icon(ic)), title ? h("strong", {}, title) : null, text ? h("p", {}, text) : null, action || null);
}
// Neutral guidance for "not configured" situations: icon, short Persian text, the command in its own LTR block with a copy button, a primary deep link to the setting.
export function GuideCard(g) {
  const card = h("div", { class: "guide", role: "note" },
    h("div", { class: "row" }, h("div", { class: "art sm" }, icon(g.icon || "info")), h("b", { class: "grow" }, g.title)),
    g.text ? h("p", { class: "muted" }, g.text) : null,
    g.command ? h("div", { class: "cmdrow" }, h("pre", { class: "ltr cmd" }, g.command), Button({ label: tt("settings.153"), size: "sm", variant: "outline", icon: "copy", onclick: () => copyText(g.command) })) : null,
    g.action ? h("a", { class: "btn primary", href: g.action.link, onclick: () => { document.querySelector(".overlay")?.remove(); } }, g.action.label) : null);
  return card;
}
export function guideSheet(g) { return Sheet({ title: g.title, body: GuideCard({ ...g, title: tt("ui.1") }) }); }
export function ErrorState(retry, text = tt("ui.2")) {
  return h("div", { class: "empty" }, h("div", { class: "art" }, icon("alert")), h("strong", {}, text), h("p", {}, tt("ui.3")), retry ? Button({ label: tt("servers.3"), icon: "refresh", variant: "outline", size: "sm", onclick: retry }) : null);
}

// ---------- toasts
let toastHost;
export function toast(text, kind = "ok", opts = {}) {
  if (text === "" || text == null) return;      // e.g. the owner cancelled a code dialog: nothing to report
  if (!toastHost) { toastHost = h("div", { class: "toasts", role: "status", "aria-live": "polite" }); document.body.append(toastHost); }
  const t = h("div", { class: `toast ${kind}` }, icon(kind === "bad" || kind === "warn" ? "alert" : "check"), h("span", { class: "grow" }, text),
    opts.action ? h("button", { class: "toastact", type: "button", onclick: () => { t.remove(); opts.action.fn(); } }, opts.action.label) : null);
  toastHost.append(t);
  setTimeout(() => t.remove(), opts.ms || (kind === "bad" ? 6000 : 3500));
  return t;
}
export const toastErr = async (r) => toast(r && r.json ? errText(await r.json().catch(() => ({}))) : tt("automations.7"), "bad");

// ---------- overlays
// ---- shared overlay behaviour (bottom sheets, dialogs, the search palette)
// iOS does not shrink the layout viewport when the keyboard opens, so a `position:fixed; inset:0` overlay stays full-height and a bottom-anchored sheet ends UNDER the keyboard
// (owner report). The overlay is therefore sized and positioned from the *visual* viewport while it is open, the sheet scrolls INSIDE itself, the focused field is revealed
// inside the sheet, and nothing manipulates the page scroll: the page behind is locked with `overflow:hidden` (never position:fixed tricks that make iOS jump).
let overlayCount = 0;
export function trackOverlay(ov, scroller) {
  const vv = window.visualViewport;
  const root = document.documentElement;
  overlayCount++; root.classList.add("has-overlay");
  let raf = 0;
  const apply = () => {
    raf = 0;
    if (!vv) return;
    ov.style.inset = "auto";
    ov.style.top = Math.round(vv.offsetTop) + "px"; ov.style.left = Math.round(vv.offsetLeft) + "px";
    ov.style.width = Math.round(vv.width) + "px"; ov.style.height = Math.round(vv.height) + "px";
    ov.style.setProperty("--ovh", Math.round(vv.height) + "px");
  };
  const sched = () => { if (raf) return; raf = 1; requestAnimationFrame(() => raf && apply()); setTimeout(() => raf && apply(), 40); };       // frame OR timer, whichever comes first (frames pause in background/hidden pages)
  const reveal = (el) => {
    if (!scroller || !el || !scroller.contains(el)) return;
    const r = el.getBoundingClientRect(), sr = scroller.getBoundingClientRect(), lim = vv ? vv.offsetTop + vv.height : innerHeight;
    const bottom = Math.min(sr.bottom, lim), top = Math.max(sr.top, vv ? vv.offsetTop : 0);
    if (r.bottom > bottom - 12) scroller.scrollTop += r.bottom - bottom + 24;
    else if (r.top < top + 8) scroller.scrollTop -= top - r.top + 16;
  };
  const onFocus = (e) => { sched(); setTimeout(() => { apply(); reveal(e.target); }, 280); };       // after the keyboard animation
  if (vv) { vv.addEventListener("resize", sched); vv.addEventListener("scroll", sched); }
  ov.addEventListener("focusin", onFocus);
  apply();
  return () => {
    if (vv) { vv.removeEventListener("resize", sched); vv.removeEventListener("scroll", sched); }
    ov.removeEventListener("focusin", onFocus);
    if (--overlayCount <= 0) { overlayCount = 0; root.classList.remove("has-overlay"); }
    if (ov.contains(document.activeElement)) document.activeElement.blur();                          // closes the keyboard; layout returns to normal by itself
  };
}
// Sheet contract: `close()` closes it PROGRAMMATICALLY (the caller already knows why; onclose is NOT called). `onclose` fires only when the USER dismisses it (backdrop, Esc, the X button).
// Dialogs that resolve a promise must resolve ONCE with the real answer (see `once`): the old code resolved the promise with null from onclose BEFORE the real answer (owner bug).
export function Sheet({ title, body, actions, wide, onclose } = {}) {
  let untrack = () => {}, closed = false;
  const teardown = () => { if (closed) return false; closed = true; untrack(); ov.remove(); document.removeEventListener("keydown", esc); return true; };
  const close = () => { teardown(); };
  const dismiss = () => { if (teardown()) onclose && onclose(); };
  const esc = (e) => { if (e.key === "Escape") dismiss(); };
  const sheet = h("div", { class: `sheet ${wide ? "wide" : ""}`, role: "dialog", "aria-modal": "true", "aria-label": title },
    h("div", { class: "sheet-h" }, h("div", { class: "grab" }), title ? h("h3", {}, title) : h("span"), IconButton({ icon: "x", title: tt("ui.4"), size: "sm", onclick: dismiss })),
    body, actions ? h("div", { class: "row wrap", style: { justifyContent: "flex-end" } }, actions) : null);
  const ov = h("div", { class: "overlay", onclick: (e) => { if (e.target === ov) dismiss(); } }, sheet);
  document.addEventListener("keydown", esc);
  document.body.append(ov);
  untrack = trackOverlay(ov, sheet);
  const f = sheet.querySelector("input,textarea,select,button.primary"); f && f.focus({ preventScroll: true });
  return { close, el: sheet };
}
const once = (resolve) => { let done = false; return (v) => { if (!done) { done = true; resolve(v); } }; };
export function confirmSheet({ title, text, confirm = tt("chat.27"), danger = true }) {
  return new Promise((res0) => {
    const res = once(res0);
    const s = Sheet({ title, body: h("p", { class: "muted" }, text), onclose: () => res(false), actions: [Button({ label: tt("ui.5"), variant: "ghost", onclick: () => { s.close(); res(false); } }), Button({ label: confirm, variant: danger ? "danger" : "primary", onclick: () => { s.close(); res(true); } })] });
  });
}
// A 6-digit code step. Resolves with the code or null.
// ---- the one place a 6-digit code is typed: a SINGLE plain input (paste works, iOS one-time-code autofill works), Persian/Arabic digits converted, auto-submit at 6 digits.
export const toAsciiDigits = (s) => String(s || "").replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06F0)).replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660)).replace(/\D/g, "");
export function CodeInput({ onComplete, id } = {}) {
  let fired = false;
  const inp = h("input", { class: "codein", type: "text", inputmode: "numeric", autocomplete: "one-time-code", pattern: "[0-9]*", enterkeyhint: "done", dir: "ltr", "aria-label": tt("ui.6"), placeholder: "••••••", id });
  const sync = () => { const v = toAsciiDigits(inp.value).slice(0, 6); if (inp.value !== v) inp.value = v; if (v.length === 6 && !fired) { fired = true; onComplete && onComplete(v); } if (v.length < 6) fired = false; };
  inp.addEventListener("input", sync); inp.addEventListener("change", sync); inp.addEventListener("paste", (e) => {                      // a pasted code ("۱۲۳ ۴۵۶", "123-456", with RTL marks…) is normalised right here, not left to the browser's default insertion
    const t = e.clipboardData && e.clipboardData.getData("text");
    fired = false;                                              // a fresh paste is always a new attempt
    if (t) { e.preventDefault(); inp.value = toAsciiDigits(t).slice(0, 6); sync(); } else setTimeout(sync, 0);
  });
  inp.reset = () => { inp.value = ""; fired = false; };          // after a rejected code: clear and allow the next attempt
  return inp;
}
const ENTRY = { web: tt("ui.7"), executor: tt("ui.8"), manager: tt("ui.9") };
export function totpDialog(title = tt("ui.10"), text = "", entry = "web", message = "") {
  return new Promise((res0) => {
    const res = once(res0);
    const done = (c) => { s.close(); res(c); };
    const inp = CodeInput({ onComplete: done });
    const s = Sheet({ title, body: h("div", { class: "col" }, h("div", { class: "badge accent entrychip" }, icon("lock"), ENTRY[entry] || ENTRY.web),
      h("p", { class: "muted", style: { margin: 0 } }, text || tt("ui.11")),
      message ? h("div", { class: "errline", role: "alert" }, icon("alert"), message) : null, inp),
      onclose: () => res(null), actions: [Button({ label: tt("ui.5"), variant: "ghost", onclick: () => { s.close(); res(null); } })] });
    inp.focus({ preventScroll: true });
  });
}
// Send; when the server wants fresh codes ask for them as clear steps and retry. exec=true: the change touches executor-owned
// settings, so both codes (account TOTP, then executor TOTP) are collected up front (each code is single-use).
const cancelled = () => new Response(JSON.stringify({ detail: { error: "cancelled" } }), { status: 499, headers: { "Content-Type": "application/json" } });
export async function withTotp(method, path, body, { exec = false } = {}) {
  let r = await send(method, path, body);
  if (r.status !== 403) return r;
  let j = await r.clone().json().catch(() => ({}));
  let e = j.detail && j.detail.error;
  if (e !== "totp_required" && e !== "executor_totp_required") return r;
  const b = { ...body };
  // Face ID first: a passkey step-up opens the window (no code); the executor's own passkey replaces its code. Codes stay as the fallback.
  if (e === "totp_required" && await faceStepup()) {
    r = await send(method, path, b);
    if (r.status !== 403) return r;
    j = await r.clone().json().catch(() => ({})); e = j.detail && j.detail.error;
    if (e !== "executor_totp_required") return r;
  }
  if (e === "executor_totp_required" || exec) {
    const asr = await hostAssertion("executor", { kind: "policy", changes: body && body.changes });
    if (asr) { b.executor_proof = { passkey: asr }; r = await send(method, path, b); if (r.status !== 403) return r; j = await r.clone().json().catch(() => ({})); e = j.detail && j.detail.error; }
  }
  let msg = "";
  for (let attempt = 0; attempt < 3; attempt++) {                  // a wrong/used/expired code re-opens the dialog with the SPECIFIC reason
    if (e === "totp_required") {
      const c1 = await totpDialog(exec ? tt("ui.12") : tt("ui.10"), "", "web", msg);
      if (!c1) return cancelled();
      b.totp = c1;
    }
    if ((exec || e === "executor_totp_required") && !b.executor_proof && !b.executor_totp) {
      const c2 = await totpDialog(tt("ui.13"), tt("ui.14"), "executor", msg);
      if (!c2) return cancelled();
      b.executor_totp = c2;
    }
    r = await send(method, path, b);
    if (r.status !== 403) return r;
    j = await r.clone().json().catch(() => ({}));
    e = j.detail && j.detail.error;
    if (e !== "totp_required" && e !== "executor_totp_required") return r;
    msg = (j.detail && j.detail.message) || tt("ui.15");
    if (e === "executor_totp_required") delete b.executor_totp;
  }
  return r;
}

// ---------- markdown (subset) -> DOM
export function markdown(src) {
  const root = h("div", { class: "md" });
  const inline = (text, parent) => {
    const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*\n]+\*|\[[^\]]+\]\(https?:\/\/[^)\s]+\))/g;
    let last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) parent.append(text.slice(last, m.index));
      const t = m[0];
      if (t.startsWith("**")) parent.append(h("strong", {}, t.slice(2, -2)));
      else if (t.startsWith("`")) parent.append(h("code", { class: "ltr" }, t.slice(1, -1)));
      else if (t.startsWith("[")) { const mm = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/.exec(t); parent.append(h("a", { href: mm[2], target: "_blank", rel: "noopener noreferrer" }, mm[1])); }
      else parent.append(h("em", {}, t.slice(1, -1)));
      last = m.index + t.length;
    }
    if (last < text.length) parent.append(text.slice(last));
  };
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  let list = null, code = null;
  for (const ln of lines) {
    if (ln.startsWith("```")) { if (code) { root.append(code); code = null; } else code = h("pre", { class: "ltr codeblock" }); list = null; continue; }
    if (code) { code.append(ln + "\n"); continue; }
    const li = /^\s*(?:[-•*]|\d+[.)])\s+(.*)$/.exec(ln);
    if (li) { if (!list) { list = h(/^\s*\d/.test(ln) ? "ol" : "ul"); root.append(list); } const item = h("li"); inline(li[1], item); list.append(item); continue; }
    list = null;
    if (!ln.trim()) continue;
    const hd = /^#{1,3}\s+(.*)$/.exec(ln);
    const p = h(hd ? "h4" : "p"); inline(hd ? hd[1] : ln, p); root.append(p);
  }
  if (code) root.append(code);
  return root;
}
export function copyText(t) { navigator.clipboard && navigator.clipboard.writeText(t).then(() => toast(tt("ui.16"))); }
