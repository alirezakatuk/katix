import { t as tt } from "/js/i18n.js";
import { h, $, Sheet, Button, toast, confirmSheet, totpDialog, withTotp, clear, Empty, Skeleton, Segmented, Dot } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { api, send, jget, onNet, net } from "/js/api.js";
import { store, subscribe, moduleOn, loadCfg, pollState } from "/js/store.js";
import { NAV, TABS } from "/js/nav.js";
import { fa, ago } from "/js/fmt.js";
import { openPalette } from "/js/palette.js";
import { pending } from "/js/queue.js";

export const LOGO = () => { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); const p = document.createElementNS("http://www.w3.org/2000/svg", "path"); p.setAttribute("d", "M7 4v16M7 12l9-8M10.5 10l6.5 10"); s.append(p); return h("div", { class: "logo", "aria-hidden": "true" }, s); };

export function buildShell() {
  const links = new Map();
  const navLinks = () => {
    const nav = h("nav", { class: "nav", "aria-label": tt("shell.1") });
    let grp = null;
    NAV.filter((n) => n.group).forEach((n) => {
      if (n.group !== grp) { grp = n.group; nav.append(h("div", { class: "grp" }, grp)); }
      const a = h("a", { href: "#/" + n.id, dataset: { nav: n.id } }, icon(n.icon), h("span", {}, n.label));
      if (n.id === "approvals") a.append(h("span", { class: "badge bad cnt hide", dataset: { appr: "1" } }));
      if (n.id === "monitor") a.append(h("span", { class: "badge bad cnt hide", dataset: { alr: "1" } }));
      links.set(n.id, a); nav.append(a);
    });
    return nav;
  };
  const settings = h("a", { href: "#/settings", dataset: { nav: "settings" } }, icon("settings"), h("span", {}, tt("main.15")));
  links.set("settings", settings);
  const side = h("aside", { class: "side" }, h("div", { class: "brand" }, LOGO(), h("div", {}, h("b", {}, "Katix"), h("small", {}, tt("shell.2")))), navLinks(), h("div", { class: "nav foot" }, settings));
  const title = h("h1", {}, "");
  const bellCount = h("span", { class: "count hide" });
  const bell = h("button", { class: "topbtn", "aria-label": tt("shell.3"), title: tt("shell.3"), onclick: () => openNotifications() }, icon("bell"), bellCount);
  const panicBtn = h("button", { class: "topbtn panic", "aria-label": tt("settings.174"), title: tt("settings.174"), onclick: () => togglePanic() }, icon("panic"));
  const dot = h("span", { class: "dot ok" }), stateLbl = h("span", {}, tt("monitor.1"));
  const state = h("div", { class: "state", title: tt("shell.4") }, dot, stateLbl);
  const cmd = h("button", { class: "cmdbtn", onclick: () => openPalette(), "aria-label": tt("shell.5") }, icon("search"), h("span", {}, tt("shell.6")), h("span", { class: "kbd" }, "Ctrl K"));
  const banner = h("div", { class: "banner hide", role: "alert" });
  const pend = h("span", { class: "badge warn hide", title: tt("shell.7") }, icon("refresh"), h("span", {}));
  const acct = h("button", { class: "topbtn", "aria-label": tt("shell.8"), title: tt("shell.8"), onclick: () => openAccount() }, icon("user"));
  const top = h("header", { class: "top" }, title, h("div", { class: "grow" }), pend, cmd, state, panicBtn, bell, acct);
  window.addEventListener("katix:queue", (e) => { pend.classList.toggle("hide", !e.detail); pend.lastChild.textContent = fa(e.detail) + tt("shell.9"); });
  pending().then((p) => p.length && window.dispatchEvent(new CustomEvent("katix:queue", { detail: p.length })));
  const view = h("main", { id: "view", tabindex: "-1" });
  const main = h("div", { class: "main" }, top, banner, view);
  const tabbar = h("nav", { class: "tabbar", "aria-label": tt("shell.10") });
  TABS.forEach((id) => { const n = NAV.find((x) => x.id === id);
    if (id === "chat") tabbar.append(h("a", { href: "#/chat", class: "centre", dataset: { nav: id }, "aria-label": tt("shell.11") }, h("span", { class: "orb" }, icon("spark")), h("span", {}, tt("shell.12"))));
    else tabbar.append(h("a", { href: "#/" + id, dataset: { nav: id } }, icon(n.icon), n.label)); });
  tabbar.append(h("button", { onclick: () => openMore(), "aria-label": tt("shell.13") }, icon("more"), tt("shell.13")));
  const fab = { classList: { toggle() {} } };   // the floating button was replaced by the centre tab-bar action
  const root = h("div", { class: "app" }, side, main);
  document.body.append(root, tabbar);

  const paint = () => {
    NAV.forEach((n) => { const a = links.get(n.id); if (a) a.classList.toggle("hide", !moduleOn(n.module)); });
    tabbar.querySelectorAll("a").forEach((a) => { const n = NAV.find((x) => x.id === a.dataset.nav); a.classList.toggle("hide", !moduleOn(n.module)); });
    const c = store.unread; bellCount.textContent = fa(c > 99 ? "99+" : c); bellCount.classList.toggle("hide", !c);
    const ap = $('[data-appr]', side), al = $('[data-alr]', side);
    ap.textContent = fa(store.approvals || 0); ap.classList.toggle("hide", !store.approvals);
    al.textContent = fa(store.alerts || 0); al.classList.toggle("hide", !store.alerts);
    const st = net.online ? store.state : "offline";
    dot.className = "dot " + ({ ok: "ok", bad: "bad", panic: "warn", offline: "" }[st]);
    stateLbl.textContent = { ok: tt("monitor.1"), bad: tt("today.22"), panic: tt("settings.82"), offline: tt("shell.14") }[st];
    panicBtn.classList.toggle("on", store.cfg && store.cfg.panic);
    banner.classList.toggle("hide", !(store.cfg && store.cfg.panic) && net.online);
    clear(banner);
    if (!net.online) banner.append(icon("alert"), h("span", {}, tt("shell.15")));
    else if (store.cfg && store.cfg.panic) banner.append(icon("panic"), h("span", { class: "grow" }, tt("shell.16")), Button({ label: tt("settings.178"), size: "sm", variant: "outline", onclick: () => togglePanic() }));
    banner.classList.toggle("hide", net.online && !(store.cfg && store.cfg.panic));
    document.body.classList.toggle("hide-fab", false);
  };
  subscribe(paint); onNet(paint); paint();
  return {
    setActive(id) {
      document.querySelectorAll("[data-nav]").forEach((a) => (a.dataset.nav === id || (id === "approvals" && false) ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
      fab.classList.toggle("hide", id === "chat");
    },
    setTitle(t) { title.textContent = t || ""; document.title = (t ? t + " — " : "") + "Katix"; },
    view,
  };
}

async function togglePanic() {
  if (store.cfg.panic) {
    const r = await withTotp("POST", "/api/security/panic", { on: false });
    if (r.ok) { toast(tt("labels.32")); await loadCfg(); } else toast(tt("shell.17"), "bad");
  } else {
    if (!(await confirmSheet({ title: tt("shell.18"), text: tt("shell.19"), confirm: tt("shell.20") }))) return;
    const r = await send("POST", "/api/security/panic", { on: true });
    if (r.ok) { toast(tt("settings.177"), "warn"); await loadCfg(); }
  }
}

async function openNotifications() {
  let filter = "all";
  const list = h("div", { class: "list" }, Skeleton(4));
  const seg = h("div");
  const s = Sheet({ title: tt("shell.3"), wide: true, body: h("div", { class: "col" }, seg, list), actions: [Button({ label: tt("shell.21"), variant: "ghost", onclick: async () => { await send("POST", "/api/notifications/read"); s.close(); pollState(); } })] });
  const items = await jget("/api/notifications", []);
  const ic = { alert: "alert", order: "cart", approval: "shield", report: "reports", reminder: "clock", info: "info" }, tone = { alert: "bad", order: "ok", approval: "warn" };
  const draw = () => {
    clear(list); clear(seg);
    seg.append(Segmented([["all", tt("news.20")], ["unread", tt("shell.22")], ["alert", tt("settings.44")], ["order", tt("shell.23")], ["reminder", tt("settings.43")]], filter, (v) => { filter = v; draw(); }, tt("settings.62")));
    const shown = items.filter((n) => filter === "all" || (filter === "unread" ? !n.read : n.kind === filter)).slice(0, 40);
    if (!shown.length) list.append(Empty({ icon: "bell", title: tt("shell.24"), text: tt("shell.25") }));
    shown.forEach((n) => list.append(h("div", { class: "li click", onclick: async () => { await send("POST", `/api/notifications/${n.id}/read`); s.close(); if (n.link) location.hash = n.link.replace(/^\/#/, "#"); pollState(); } },
      h("span", { class: `badge ${tone[n.kind] || ""}` }, icon(ic[n.kind] || "info")), h("div", { class: "grow" }, h("div", { style: { fontWeight: n.read ? 400 : 650 } }, n.title ? h("b", {}, n.title + " — ") : null, n.text), h("div", { class: "faint num", style: { fontSize: "var(--fs-xs)" } }, ago(n.ts))), n.read ? null : Dot("accent"))));
  };
  draw();
}

function openAccount() {
  const theme = store.cfg.ui.theme;
  const s = Sheet({ title: tt("shell.26"), body: h("div", { class: "col" },
    h("div", { class: "col" }, h("div", { class: "label" }, tt("shell.27")), Segmented([["auto", tt("settings.22")], ["light", tt("settings.26")], ["dark", tt("settings.27")]], theme, async (v) => { await send("PUT", "/api/settings", { changes: { "ui.theme": v } }); loadCfg(); }, tt("shell.27"))),
    h("div", { class: "more-grid" }, h("a", { href: "#/settings/push", onclick: () => s.close() }, icon("bell"), tt("settings.1")), h("a", { href: "#/settings/account", onclick: () => s.close() }, icon("lock"), tt("shell.28")), h("a", { href: "#/settings", onclick: () => s.close() }, icon("settings"), tt("main.15"))),
    Button({ label: tt("shell.29"), icon: "logout", variant: "danger", onclick: async () => { await send("POST", "/api/auth/logout"); window.dispatchEvent(new Event("katix:logout")); } })) });
}

function openMore() {
  const hidden = NAV.filter((n) => n.group && !TABS.includes(n.id) && moduleOn(n.module));
  const s = Sheet({ title: tt("shell.13"), body: h("div", { class: "more-grid" }, hidden.map((n) => h("a", { href: "#/" + n.id, onclick: () => s.close() }, icon(n.icon), n.label)).concat([h("a", { href: "#/settings", onclick: () => s.close() }, icon("settings"), tt("main.15"))])) });
}
