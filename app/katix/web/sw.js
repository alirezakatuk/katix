// Katix service worker: app-shell cache (versioned by build), Web Push, notification clicks with deep links, share target.
// It NEVER caches /api or /internal responses and never holds a credential: state-changing notification actions open the app,
// which performs them with the user's session.
const BUILD = new URL(self.location.href).searchParams.get("b") || "dev";
const CACHE = "katix-shell-" + BUILD;
const SHELL = [
  "/",
  "/css/base.css",
  "/css/components.css",
  "/css/pages.css",
  "/css/pages2.css",
  "/css/shell.css",
  "/css/tokens.css",
  "/js/a2hs.js",
  "/js/actions.js",
  "/js/api.js",
  "/js/audio.js",
  "/js/charts.js",
  "/js/fmt.js",
  "/js/gestures.js",
  "/js/i18n.js",
  "/js/icons.js",
  "/js/locales/en.json",
  "/js/locales/fa.json",
  "/js/idb.js",
  "/js/jdate.js",
  "/js/main.js",
  "/js/nav.js",
  "/js/pages/act.js",
  "/js/pages/approvals.js",
  "/js/pages/automations.js",
  "/js/pages/chat.js",
  "/js/pages/content.js",
  "/js/pages/goals.js",
  "/js/pages/health.js",
  "/js/pages/lock.js",
  "/js/pages/login.js",
  "/js/pages/sections.js",
  "/js/pages/setup.js",
  "/js/pages/manager.js",
  "/js/pages/monitor.js",
  "/js/pages/news.js",
  "/js/pages/notes.js",
  "/js/pages/reports.js",
  "/js/pages/servers.js",
  "/js/pages/settings.js",
  "/js/pages/share.js",
  "/js/pages/tasks.js",
  "/js/pages/today.js",
  "/js/pages/wizard.js",
  "/js/palette.js",
  "/js/push.js",
  "/js/queue.js",
  "/js/shell.js",
  "/js/store.js",
  "/js/theme.js",
  "/js/ui.js",
  "/js/viewport.js",
  "/js/webauthn.js",
  "/js/strong.js",
  "/js/labels.js",
  "/js/faceid.js",
  "/fonts/Vazirmatn.woff2",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/badge-96.png",
  "/icons/favicon-32.png"
];
const DB = "katix";

self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => Promise.all(SHELL.map((u) => c.add(u).catch(() => null))))); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k.startsWith("katix-shell-") && k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("message", (e) => { if (e.data && e.data.type === "skip") self.skipWaiting(); if (e.data && e.data.type === "wipe") caches.keys().then((ks) => ks.forEach((k) => caches.delete(k))); });

// ---- tiny IDB access (no module imports in a classic SW)
const idb = () => new Promise((res, rej) => { const r = indexedDB.open(DB, 2); r.onupgradeneeded = () => { const d = r.result; for (const s of ["kv", "share", "cache"]) if (!d.objectStoreNames.contains(s)) d.createObjectStore(s); if (!d.objectStoreNames.contains("outbox")) d.createObjectStore("outbox", { keyPath: "id" }); }; r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
const kvGet = async (k) => { const d = await idb(); return new Promise((res) => { const q = d.transaction("kv").objectStore("kv").get(k); q.onsuccess = () => res(q.result); q.onerror = () => res(null); }); };
const idbPut = async (store, key, val) => { const d = await idb(); return new Promise((res, rej) => { const t = d.transaction(store, "readwrite"); t.objectStore(store).put(val, key); t.oncomplete = res; t.onerror = () => rej(t.error); }); };

// ---- fetch: shell stale-while-revalidate, share target, never touch the API
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin) return;
  if (e.request.method === "POST" && u.pathname === "/share") { e.respondWith(handleShare(e.request)); return; }
  if (e.request.method !== "GET" || u.pathname.startsWith("/api/") || u.pathname.startsWith("/internal/") || u.pathname === "/sw.js") return;
  const nav = e.request.mode === "navigate";
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const hit = await cache.match(nav ? "/" : e.request);
    const net = fetch(e.request).then((r) => { if (r.ok && r.type === "basic") cache.put(nav ? "/" : e.request, r.clone()); return r; }).catch(() => null);
    return hit || (await net) || new Response("offline", { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  })());
});

async function handleShare(req) {
  try {
    const f = await req.formData();
    const files = [];
    for (const v of f.getAll("media")) if (v && v.name) files.push({ name: v.name, type: v.type, blob: v });
    await idbPut("share", "pending", { title: f.get("title") || "", text: f.get("text") || "", url: f.get("url") || "", files, ts: Date.now() });
  } catch { /* fall through to the page */ }
  return Response.redirect("/#/share", 303);
}

// ---- push
self.addEventListener("push", (e) => {
  let p = {};
  try { p = e.data ? e.data.json() : {}; } catch { p = { t: "Katix", b: e.data ? e.data.text() : "" }; }
  if (p.web_push === 8030 && p.notification) {            // Declarative Web Push payload delivered to a worker that handles it (fallback path)
    const n = p.notification, u = n.navigate ? new URL(n.navigate).pathname + new URL(n.navigate).search + new URL(n.navigate).hash : "/#/today";
    p = { t: n.title, b: n.body, tag: n.tag, u, bd: n.app_badge, a: [], ack: new URL(n.navigate || location.origin).hash.match(/[?&]t=([^&]+)/)?.[1], l: Number(new URL(n.navigate || location.origin).hash.match(/[?&]l=(\d+)/)?.[1] || 0) || undefined };
  }
  const actions = (p.a || []).map((a) => ({ action: a.action, title: a.title }));
  e.waitUntil((async () => {
    await self.registration.showNotification(p.t || "Katix", {
      body: p.b || "", tag: p.tag, renotify: false, dir: p.lg === "en" ? "ltr" : "rtl", lang: p.lg || "fa", icon: "/icons/icon-192.png", badge: "/icons/badge-96.png",
      requireInteraction: !!p.ri, actions, vibrate: p.ri ? [120, 60, 120] : [80], data: { u: p.u || "/#/today", a: p.a || [], ack: p.ack, l: p.l, n: p.n },
    });
    if (p.bd != null && "setAppBadge" in self.navigator) { try { p.bd ? await self.navigator.setAppBadge(p.bd) : await self.navigator.clearAppBadge(); } catch { /* unsupported */ } }
  })());
});
const ack = (d, event) => d && d.l && d.ack ? fetch("/api/push/ack", { method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: d.l, token: d.ack, event }) }).catch(() => null) : null;
self.addEventListener("notificationclick", (e) => {
  const d = e.notification.data || {};
  e.notification.close();
  const act = (d.a || []).find((a) => a.action === e.action);
  const url = act ? act.url : d.u;
  e.waitUntil((async () => {
    await ack(d, "clicked");
    const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    for (const c of list) { if ("focus" in c) { await c.focus(); c.postMessage({ type: "navigate", url }); return; } }
    await self.clients.openWindow(url || "/");
  })());
});
self.addEventListener("notificationclose", (e) => { e.waitUntil(ack(e.notification.data, "dismissed")); });
// The browser rotated the push subscription: re-register silently using the per-device token (no session needed).
self.addEventListener("pushsubscriptionchange", (e) => {
  e.waitUntil((async () => {
    const [token, key] = await Promise.all([kvGet("device_token"), kvGet("vapid_key")]);
    if (!token || !key) return;
    const raw = atob(key.replace(/-/g, "+").replace(/_/g, "/")), arr = Uint8Array.from(raw, (c) => c.charCodeAt(0));
    const sub = await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: arr });
    await fetch("/api/push/resubscribe", { method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ device_token: token, subscription: sub.toJSON() }) });
  })());
});
