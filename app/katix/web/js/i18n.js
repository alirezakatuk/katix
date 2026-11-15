// Lightweight i18n for the no-build frontend (REQ-006). The catalog is loaded with top-level await BEFORE any page module runs,
// so module-level constants may call t(). Switching language stores the choice and reloads the page.
//   t("key")  t("key", { n: 3, name })   — "{name}" placeholders, "{{" "}}" are literal braces; an array value is [one, other] picked by params.n (or p0)
const LS = "katix.lang";
const SUPPORTED = ["fa", "en"];
const store = { get() { try { return localStorage.getItem(LS); } catch { return null; } }, set(v) { try { localStorage.setItem(LS, v); } catch { /* private mode */ } } };

async function pickLang() {
  const saved = store.get();
  if (SUPPORTED.includes(saved)) return saved;
  try { const r = await fetch("/api/ui/lang", { credentials: "same-origin" }); const j = await r.json(); if (SUPPORTED.includes(j.language)) return j.language; } catch { /* offline: fall through */ }
  return "en";
}
export const lang = await pickLang();
export const dir = lang === "fa" ? "rtl" : "ltr";
export const isRtl = dir === "rtl";
document.documentElement.lang = lang;
document.documentElement.dir = dir;
let cat = {};
try { cat = await (await fetch(`/js/locales/${lang}.json`)).json(); } catch (e) { console.error("locale load failed", e); }

const warned = new Set();
export function t(key, params) {
  let v = cat[key];
  if (v === undefined) { if (!warned.has(key)) { warned.add(key); console.warn("i18n: missing key", key); } return key; }
  if (Array.isArray(v)) v = v[params && Number(params.n ?? params.p0) === 1 ? 0 : v.length - 1];       // [one, other]: the count is params.n (or the first placeholder p0)
  return v.replace(/\{\{|\}\}|\{(\w+)\}/g, (m, k) => (m === "{{" ? "{" : m === "}}" ? "}" : params && k in params ? String(params[k] ?? "") : m));
}
export const hasKey = (k) => k in cat;
/** The language the owner picked on this device (before login it is the only source; after login the server setting wins). */
export function setLang(l, { reload = true } = {}) {
  if (!SUPPORTED.includes(l)) return;
  store.set(l);
  if (reload && l !== lang) location.reload();
}
/** After login: the server's ui.language is authoritative; make this device follow it (one reload at most). */
export function followServer(l) { if (SUPPORTED.includes(l) && l !== lang) setLang(l); else if (SUPPORTED.includes(l)) store.set(l); }
export const LANGS = [["fa", t("lang.fa")], ["en", "English"]];   // each language is named in its own script
