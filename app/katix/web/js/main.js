import { t as tt } from "/js/i18n.js";
import { api, jget, net, onNet } from "/js/api.js";
import { h, Skeleton, ErrorState, Empty, clear, toast, Button } from "/js/ui.js";
import { store, loadCfg, pollState, moduleOn } from "/js/store.js";
import { NAV } from "/js/nav.js";
import { buildShell } from "/js/shell.js";
import { loginView } from "/js/pages/login.js";
import { setupView } from "/js/pages/setup.js";
import { flush, announce } from "/js/queue.js";
import { runDo } from "/js/actions.js";
import { setBadge } from "/js/push.js";
import { wipeAll } from "/js/idb.js";
import { pullToRefresh } from "/js/gestures.js";
import { initViewport, isEditing } from "/js/viewport.js";
import "/js/audio.js";
import { a2hsBanner } from "/js/a2hs.js";
import { lockView } from "/js/pages/lock.js";

const PAGES = {
  today: ["/js/pages/today.js", tt("jdate.25")], chat: ["/js/pages/chat.js", tt("main.1")], tasks: ["/js/pages/tasks.js", tt("main.2")], notes: ["/js/pages/notes.js", tt("main.3")],
  goals: ["/js/pages/goals.js", tt("main.4")], health: ["/js/pages/health.js", tt("main.5")], monitor: ["/js/pages/monitor.js", tt("main.6")], servers: ["/js/pages/servers.js", tt("main.7")],
  approvals: ["/js/pages/approvals.js", tt("main.8")], news: ["/js/pages/news.js", tt("main.9")], content: ["/js/pages/content.js", tt("main.10")], reports: ["/js/pages/reports.js", tt("main.11")],
  automations: ["/js/pages/automations.js", tt("labels.51")], manager: ["/js/pages/manager.js", tt("main.12")], act: ["/js/pages/act.js", tt("main.13")], sections: ["/js/pages/sections.js", tt("main.14")], settings: ["/js/pages/settings.js", tt("main.15")], share: ["/js/pages/share.js", tt("main.16")],
};
let shell, cleanups = [], token = 0, ptrOn = false;

export function parseHash() {
  const [path, qs] = (location.hash.replace(/^#\/?/, "") || "today").split("?");
  const [page, ...params] = path.split("/");
  return { page, params, q: Object.fromEntries(new URLSearchParams(qs || "")) };
}
let lastRouteKey = "";
async function route() {
  const my = ++token;
  cleanups.forEach((f) => f()); cleanups = [];
  let { page, params, q } = parseHash();
  if (!PAGES[page]) page = "today";
  const nav = NAV.find((n) => n.id === page);
  if (nav && !moduleOn(nav.module)) page = "today";
  const [file, title] = PAGES[page];
  shell.setActive(page); shell.setTitle(title);
  const view = shell.view;
  const key = page + "/" + (params || []).join("/");
  const swap = (node) => { view.replaceChildren(node); if (key !== lastRouteKey && !isEditing()) window.scrollTo(0, 0); lastRouteKey = key; };      // only a real navigation scrolls to the top (not a refresh/reload of the same page)
  view.replaceChildren(h("div", { class: "grid" }, [1, 2, 3].map(() => h("div", { class: "card" }, Skeleton(4)))));
  const ctx = { params, q, setTitle: shell.setTitle, onCleanup: (f) => cleanups.push(f), every: (ms, f) => { const t = setInterval(() => { if (isEditing() || document.querySelector(".overlay")) return; f(); }, ms); cleanups.push(() => clearInterval(t)); }, view, reload: route };
  try {
    await runDo(q, page, params);
    const mod = await import(file);
    const node = await mod.render(ctx);
    if (my !== token) return;
    swap(node);
    if (!ptrOn) { ptrOn = true; pullToRefresh(document.body, async () => { await pollState(); await route(); }); }
  } catch (e) {
    console.error(e);
    if (my === token) view.replaceChildren(ErrorState(route, tt("main.17")));
  }
}

// ---- service worker, updates, deep links from notifications
async function setupSW() {
  if (!("serviceWorker" in navigator)) return;
  const hl = await jget("/api/health", {});
  const reg = await navigator.serviceWorker.register("/sw.js?b=" + (hl.build || "dev")).catch(() => null);
  if (!reg) return;
  const prompt = () => { if (document.querySelector(".updatebar")) return; const bar = h("div", { class: "updatebar", role: "status" }, h("span", { class: "grow" }, tt("main.18")), Button({ label: tt("main.19"), size: "sm", variant: "primary", onclick: () => { (reg.waiting || reg.active).postMessage({ type: "skip" }); setTimeout(() => location.reload(), 300); } })); document.body.append(bar); };
  if (reg.waiting && navigator.serviceWorker.controller) prompt();
  reg.addEventListener("updatefound", () => { const w = reg.installing; w && w.addEventListener("statechange", () => { if (w.state === "installed" && navigator.serviceWorker.controller) prompt(); }); });
  navigator.serviceWorker.addEventListener("controllerchange", () => { if (document.querySelector(".updatebar")) location.reload(); });
  navigator.serviceWorker.addEventListener("message", (e) => { if (e.data && e.data.type === "navigate" && e.data.url) { const h_ = String(e.data.url).split("#")[1]; if (h_) location.hash = "#" + h_; } });
  // server upgraded under an open (older) shell: fetch the new worker and ask before reloading
  let known = hl.build;
  setInterval(async () => { const n = await jget("/api/health", {}); if (n.build && known && n.build !== known) { known = n.build; reg.update().catch(() => {}); prompt(); } }, 5 * 60000);
}

async function startApp() {
  await loadCfg();
  document.body.replaceChildren();
  shell = buildShell();
  const a2 = a2hsBanner(); if (a2) shell.view.before(a2);
  window.addEventListener("hashchange", route);
  await pollState(); setInterval(pollState, 60000);
  flush(); announce();
  window.addEventListener("katix:synced", (e) => { toast(tt("main.20", { detail: e.detail })); pollState(); });
  onNet((on) => { if (on) flush(); });
  if (!store.cfg.wizard_done) { const w = await import("/js/pages/wizard.js"); w.wizard(async () => { await loadCfg(); route(); }); return; }
  if (!location.hash) location.hash = "#/" + store.cfg.ui.home;
  route();
}
window.addEventListener("katix:locked", () => { if (!document.querySelector(".authwrap")) lockView(() => location.reload()); });
document.addEventListener("visibilitychange", async () => { if (document.visibilityState === "visible" && net.csrf && !document.querySelector(".authwrap")) { const r = await api("/api/auth/me").catch(() => null); if (r && r.ok && (await r.json()).locked) window.dispatchEvent(new Event("katix:locked")); } });
window.addEventListener("katix:unauth", () => { if (!document.querySelector(".authwrap")) loginView(startApp); });
window.addEventListener("katix:logout", async () => { await wipeAll(); if (navigator.serviceWorker && navigator.serviceWorker.controller) navigator.serviceWorker.controller.postMessage({ type: "wipe" }); setBadge(0); location.hash = ""; location.reload(); });
initViewport();
(async () => {
  if (location.pathname === "/setup") { setupView(() => location.replace("/")); setupSW(); return; }
  const r = await api("/api/auth/me").catch(() => null);
  if (r && r.ok) { const me = await r.json(); net.csrf = me.csrf; if (me.locked) lockView(() => location.reload()); else startApp(); } else if (r) loginView(startApp); else { document.body.replaceChildren(h("div", { class: "authwrap" }, h("div", { class: "authcard" }, ErrorState(() => location.reload(), tt("main.21"))))); }
  setupSW();
})();
