import { t as tt, lang } from "/js/i18n.js";
// Number/date formatting (REQ-006): fa = Persian digits + Jalali calendar, en = Latin digits + Gregorian. The calendar setting can override the language default.
const FA = "۰۱۲۳۴۵۶۷۸۹";
export const fa = (v) => (lang === "fa" ? String(v ?? "").replace(/(\d)\.(?=\d)/g, tt("fmt.1")).replace(/[0-9]/g, (d) => FA[+d]) : String(v ?? ""));   // "digits in the UI language" (name kept for the many callers)
export const nd = fa;
export const num = (n, d = 0) => fa(Number(n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: 0 }).replace(/,/g, tt("fmt.2")));
export const parseIso = (s) => new Date(s);
let TZ = "Asia/Tehran", CAL = "auto";
export const setTz = (z) => { TZ = z || TZ; };
export const setCalendar = (c) => { CAL = c || "auto"; };
/** "persian" | "gregory": the effective calendar (the setting, or the language default). */
export const calendar = () => (CAL === "jalali" ? "persian" : CAL === "gregorian" ? "gregory" : lang === "fa" ? "persian" : "gregory");
const fmt = (opts) => new Intl.DateTimeFormat(lang === "fa" ? `fa-IR-u-ca-${calendar()}-nu-arabext` : `en-GB-u-ca-${calendar()}-nu-latn`, { timeZone: TZ, ...opts });
export const timeOf = (iso) => fa(fmt({ hour: "2-digit", minute: "2-digit", hour12: false }).format(parseIso(iso)));
export const dateOf = (iso, o = { day: "numeric", month: "long" }) => fmt(o).format(parseIso(iso));
export const dayOf = (iso) => fmt({ weekday: "long", day: "numeric", month: "long" }).format(parseIso(iso));
export function ago(iso) {
  const s = Math.max(0, (Date.now() - parseIso(iso).getTime()) / 1000);
  if (s < 45) return tt("fmt.3");
  if (s < 3600) return fa(Math.round(s / 60)) + tt("fmt.4");
  if (s < 86400) return fa(Math.round(s / 3600)) + tt("fmt.5");
  if (s < 86400 * 7) return fa(Math.round(s / 86400)) + tt("fmt.6");
  return dateOf(iso);
}
export function until(iso) {
  const s = (parseIso(iso).getTime() - Date.now()) / 1000;
  if (s < 0) return tt("fmt.7");
  if (s < 3600) return tt("fmt.8") + fa(Math.max(1, Math.round(s / 60))) + tt("fmt.9");
  if (s < 86400) return tt("fmt.8") + fa(Math.round(s / 3600)) + tt("fmt.10");
  return tt("fmt.8") + fa(Math.round(s / 86400)) + tt("fmt.11");
}
export const todayIsoTehran = () => new Intl.DateTimeFormat("en-CA", { timeZone: TZ }).format(new Date());
export const bytes = (b) => (b > 1e9 ? num(b / 1e9, 1) + tt("fmt.12") : num(b / 1e6, 1) + tt("fmt.13"));

// Mixed Persian/Latin detail strings from the server ("HTTP 200 in 38ms", "1900MB", "92%"): Persian digits + Persian units, bidi-safe.
export function detail(t) {
  return fa(String(t ?? "")).replace(/ms\b/g, tt("fmt.14")).replace(/MB\b/g, tt("fmt.15")).replace(/(\d)%/g, tt("fmt.16")).replace(/HTTP/g, "HTTP").replace(/[ ]{2,}/g, " ");
}
export const ltr = (t) => { const b = document.createElement("bdi"); b.setAttribute("dir", "ltr"); b.textContent = t; return b; };
