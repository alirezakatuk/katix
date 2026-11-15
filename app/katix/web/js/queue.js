// Offline outbox: quick-capture writes made while offline are stored in IndexedDB and replayed once, in order, when the network is back.
// Each entry has a client id sent as X-Client-Id; the server remembers it, so a replay after a half-finished attempt cannot duplicate.
import { net } from "/js/api.js";
import { put, all, del } from "/js/idb.js";

const QUEUEABLE = /^\/api\/(tasks|notes|wellness\/log|reminders|chat)$/;
let flushing = false;
export const canQueue = (method, path) => method === "POST" && QUEUEABLE.test(path);
const uuid = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
export async function enqueue(method, path, body) {
  const item = { id: uuid(), method, path, body, ts: Date.now() };
  await put("outbox", null, item);
  announce();
  return item;
}
export async function pending() { return (await all("outbox").catch(() => [])).sort((a, b) => a.ts - b.ts); }
async function announce() { window.dispatchEvent(new CustomEvent("katix:queue", { detail: (await pending()).length })); }
export async function flush() {
  if (flushing || !net.online) return 0;
  flushing = true; let done = 0;
  try {
    for (const it of await pending()) {
      let r;
      try { r = await fetch(it.path, { method: it.method, credentials: "same-origin", headers: { "Content-Type": "application/json", "X-CSRF": net.csrf || "", "X-Client-Id": it.id }, body: JSON.stringify(it.body) }); }
      catch { break; }                                              // still offline: keep the rest, try again later
      if (r.status === 401) break;                                  // session expired: replay after login
      if (r.body && it.path === "/api/chat") { try { await r.text(); } catch { /* stream consumed */ } }
      await del("outbox", it.id); done++;                           // success, duplicate (server already has it) or permanent 4xx: drop
    }
  } finally { flushing = false; announce(); }
  if (done) window.dispatchEvent(new CustomEvent("katix:synced", { detail: done }));
  return done;
}
window.addEventListener("online", () => setTimeout(flush, 600));
setInterval(() => { pending().then((p) => p.length && flush()); }, 30000);
export { announce };
