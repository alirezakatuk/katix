// Add-to-Home-Screen onboarding (iPhone-first). Push and the app-like experience only exist for the installed web app.
import { t as tt } from "/js/i18n.js";
import { h, Sheet, Button } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { platform } from "/js/push.js";

const KEY = "katix_a2hs_dismissed";
export const STEPS_IOS = [
  [tt("a2hs.1"), "safari"],
  [tt("a2hs.2"), "share"],
  [tt("a2hs.3"), "plus"],
  [tt("a2hs.4"), "today"],
  [tt("a2hs.5"), "bell"],
];
export function a2hsSheet() {
  const s = Sheet({ title: tt("a2hs.6"), wide: true, body: h("div", { class: "col" }, h("p", { class: "muted" }, tt("a2hs.7")),
    h("ol", { class: "a2hs-steps" }, STEPS_IOS.map(([t, ic]) => h("li", {}, h("span", { class: "badge accent" }, icon(ic === "safari" ? "globe" : ic)), h("span", {}, t)))), h("small", { class: "faint" }, tt("a2hs.8"))),
    actions: [Button({ label: tt("a2hs.9"), variant: "ghost", onclick: () => { s.close(); try { localStorage.setItem(KEY, String(Date.now())); } catch { /* private mode */ } } }), Button({ label: tt("a2hs.10"), variant: "primary", onclick: () => s.close() })] });
}
// A slim banner for iOS Safari (not installed). Returns null when not needed.
export function a2hsBanner() {
  const p = platform();
  if (!p.ios || p.standalone) return null;
  try { const t = Number(localStorage.getItem(KEY) || 0); if (t && Date.now() - t < 3 * 864e5) return null; } catch { /* ignore */ }
  const b = h("button", { class: "a2hs", type: "button", onclick: () => a2hsSheet() }, icon("share"), h("span", { class: "grow" }, tt("a2hs.11")), icon("chevron"));
  return b;
}
