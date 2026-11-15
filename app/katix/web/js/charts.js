import { t } from "/js/i18n.js";
// Tiny SVG chart helpers. Colours come from CSS tokens (classes in components.css); every chart is meant to be paired with a title + value label.
const NS = "http://www.w3.org/2000/svg";
const s = (tag, attrs = {}, parent) => { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); parent && parent.append(e); return e; };
const svg = (w, h, label) => { const e = s("svg", { viewBox: `0 0 ${w} ${h}`, class: "chart", role: "img", "aria-label": label || t("charts.1"), preserveAspectRatio: "none" }); e.style.height = h + "px"; return e; };

export function sparkline(values, { w = 160, h = 40, label = t("charts.2"), cls = "" } = {}) {
  const v = values.map((x) => (x == null ? null : x)), known = v.filter((x) => x != null);
  const r = svg(w, h, label);
  if (known.length < 2) { s("line", { x1: 0, x2: w, y1: h / 2, y2: h / 2, class: "grid" }, r); return r; }
  const lo = Math.min(...known, 0), hi = Math.max(...known, 1), step = w / (v.length - 1);
  const y = (x) => h - 4 - ((x - lo) / (hi - lo || 1)) * (h - 8);
  let d = "", started = false;
  v.forEach((x, i) => { if (x == null) { started = false; return; } d += (started ? "L" : "M") + (i * step).toFixed(1) + " " + y(x).toFixed(1); started = true; });
  const first = v.findIndex((x) => x != null), lastI = v.length - 1 - [...v].reverse().findIndex((x) => x != null);
  s("path", { d: d + `L${(lastI * step).toFixed(1)} ${h}L${(first * step).toFixed(1)} ${h}Z`, class: "area" }, r);
  s("path", { d, class: "line", "vector-effect": "non-scaling-stroke" }, r);
  return r;
}
export function line(points, { w = 320, h = 120, label = t("charts.1"), unit = "", min = null, max = null } = {}) {
  const r = svg(w, h + 16, label);
  const known = points.filter((p) => p.y != null);
  [0, 0.5, 1].forEach((f) => s("line", { x1: 0, x2: w, y1: 4 + f * (h - 8), y2: 4 + f * (h - 8), class: "grid" }, r));
  if (known.length < 2) return r;
  const lo = min ?? 0, hi = max ?? (Math.max(...known.map((p) => p.y)) * 1.15 || 1), step = w / (points.length - 1);
  const y = (v) => h - 4 - ((v - lo) / (hi - lo || 1)) * (h - 8);
  let d = ""; let st = false;
  points.forEach((p, i) => { if (p.y == null) { st = false; return; } d += (st ? "L" : "M") + (i * step).toFixed(1) + " " + y(p.y).toFixed(1); st = true; });
  s("path", { d: d + `L${w} ${h}L0 ${h}Z`, class: "area" }, r);
  s("path", { d, class: "line", "vector-effect": "non-scaling-stroke" }, r);
  points.forEach((p, i) => { if (p.bad) s("circle", { cx: i * step, cy: p.y == null ? h - 4 : y(p.y), r: 3.5, fill: "var(--bad)" }, r); });
  return r;
}
// HTML bars (crisp labels, no SVG text stretching). items: [{value,label,title?}]
export function bars(items, { h = 80, label = t("charts.3"), highlightLast = true } = {}) {
  const hi = Math.max(1, ...items.map((i) => i.value));
  const wrap = document.createElement("div"); wrap.className = "barchart"; wrap.setAttribute("role", "img"); wrap.setAttribute("aria-label", label);
  items.forEach((it, i) => {
    const col = document.createElement("div"); col.className = "bc"; col.title = it.title || String(it.value);
    const track = document.createElement("div"); track.className = "bt"; track.style.height = h + "px";
    const bar = document.createElement("i"); bar.style.height = Math.max(3, (it.value / hi) * 100) + "%"; if (highlightLast && i === items.length - 1) bar.className = "today";
    track.append(bar); col.append(track);
    if (it.label !== undefined) { const l = document.createElement("span"); l.textContent = it.label; col.append(l); }
    wrap.append(col);
  });
  return wrap;
}
export function ring(pct, { size = 64, stroke = 7, label = "" } = {}) {
  const r = svg(size, size, label || t("charts.4", { pct: pct }));
  r.setAttribute("preserveAspectRatio", "xMidYMid meet");
  const rad = (size - stroke) / 2, c = 2 * Math.PI * rad;
  s("circle", { cx: size / 2, cy: size / 2, r: rad, class: "ring-bg", "stroke-width": stroke }, r);
  const fg = s("circle", { cx: size / 2, cy: size / 2, r: rad, class: "ring-fg", "stroke-width": stroke, "stroke-dasharray": `${(c * Math.min(100, pct)) / 100} ${c}`, transform: `rotate(-90 ${size / 2} ${size / 2})` }, r);
  return r;
}
export function meter(pct, kind = "") {
  const m = document.createElement("div"); m.className = `meter ${kind}`; m.setAttribute("role", "meter"); m.setAttribute("aria-valuenow", pct); m.setAttribute("aria-valuemin", 0); m.setAttribute("aria-valuemax", 100);
  const i = document.createElement("i"); i.style.width = Math.max(2, Math.min(100, pct)) + "%"; m.append(i); return m;
}
export const levelKind = (pct, warn = 70, bad = 90) => (pct >= bad ? "bad" : pct >= warn ? "warn" : "ok");
