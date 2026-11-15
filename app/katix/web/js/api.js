export const net = { csrf: null, online: navigator.onLine, stale: false };
const listeners = new Set();
export const onNet = (fn) => listeners.add(fn);
const emit = () => listeners.forEach((f) => f(net.online));
window.addEventListener("online", () => { net.online = true; emit(); });
window.addEventListener("offline", () => { net.online = false; emit(); });

export async function api(path, opts = {}) {
  const headers = { ...(opts.json === false ? {} : { "Content-Type": "application/json" }), ...(opts.headers || {}) };
  if (net.csrf) headers["X-CSRF"] = net.csrf;
  try {
    const r = await fetch(path, { credentials: "same-origin", ...opts, headers });
    if (!net.online) { net.online = true; emit(); }
    if (r.status === 401 && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event("katix:unauth"));
    if (r.status === 423) window.dispatchEvent(new Event("katix:locked"));
    return r;
  } catch (e) {
    net.online = false; emit();
    throw e;
  }
}
import { t } from "/js/i18n.js";
import { canQueue, enqueue } from "/js/queue.js";
import { put as idbPut, get as idbGet } from "/js/idb.js";
const CACHEABLE = /^\/api\/(dashboard|tasks|notes|goals|notifications|conversations|wellness\/(today|week)|reports)(\b|\/|\?|$)/;
// Writes that fail because the network is down are queued (quick capture) and replayed later; the caller sees a 202.
export async function send(method, p, body) {
  try { return await api(p, { method, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch (e) {
    if (body !== undefined && canQueue(method, p)) { await enqueue(method, p, body); return new Response(JSON.stringify({ queued: true }), { status: 202, headers: { "Content-Type": "application/json" } }); }
    throw e;
  }
}
// Reads: on network failure fall back to the last copy kept in IndexedDB (per device, wiped on logout; never in a shared HTTP cache).
export async function jget(p, fallback = null) {
  try {
    const r = await api(p);
    if (!r.ok) return fallback;
    const j = await r.json(); net.stale = false;
    if (CACHEABLE.test(p)) idbPut("cache", p, { j, ts: Date.now() }).catch(() => {});
    return j;
  } catch (e) {
    if (CACHEABLE.test(p)) { const c = await idbGet("cache", p).catch(() => null); if (c) { net.stale = true; return c.j; } }
    return fallback;
  }
}
export async function jok(p, method = "GET", body) { const r = await send(method, p, body); if (!r.ok) throw Object.assign(new Error("http " + r.status), { res: r, detail: await r.json().catch(() => ({})) }); return r.json(); }
export function errText(j) { const d = j && j.detail; if (d && d.error === "cancelled") return ""; return (d && d.message) || (typeof d === "string" && d) || t("api.1"); }
export const errOf = async (r) => errText(await r.json().catch(() => ({})));
