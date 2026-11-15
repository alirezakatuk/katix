import { t } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Select, Segmented, Badge, Dot, toast, confirmSheet, guideSheet } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { fa, ago, num, detail, ltr } from "/js/fmt.js";
import { line, sparkline } from "/js/charts.js";

const STATE = { ok: [t("monitor.1"), "ok", "check"], fail: [t("monitor.2"), "bad", "alert"], unknown: [t("monitor.3"), "", "info"] };
const PARAMS = { http: [["url", t("monitor.4")], ["expect_status", t("monitor.5"), 1], ["max_ms", t("monitor.6"), 1]], tls_expiry: [["host", t("monitor.7")], ["port", t("monitor.8"), 1], ["warn_days", t("monitor.9"), 1]],
  tcp: [["host", t("monitor.10")], ["port", t("monitor.8"), 1]], container: [["name", t("monitor.11")]], containers_all: [], disk: [["max_used_pct", t("monitor.12"), 1]], memory: [["min_available_mb", t("monitor.13"), 1]],
  load: [["max_load1", t("monitor.14"), 1]], exec_read: [["action", t("monitor.15")], ["expect", t("monitor.16")]] };

export async function render(ctx) {
  const root = h("div");
  const load = async () => {
    const ov = await jget("/api/monitor/overview");
    if (!ov) { root.replaceChildren(Empty({ icon: "alert", title: t("monitor.17") })); return; }
    const alerts = await jget("/api/monitor/alerts", []);
    const bad = ov.checks.filter((c) => c.state === "fail"), okc = ov.checks.filter((c) => c.state === "ok");
    const series = await Promise.all(ov.checks.map((c) => jget(`/api/monitor/checks/${c.id}/series`)));
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("main.6")), h("div", { class: "sub" }, t("monitor.18"))), h("div", { class: "grow" }),
        Button({ label: t("monitor.19"), icon: "spark", variant: "outline", onclick: async () => { const r = await (await send("POST", "/api/monitor/checks/suggested")).json(); toast(t("monitor.20", { p0: fa(r.added) })); load(); } }), Button({ label: t("monitor.21"), icon: "plus", variant: "primary", onclick: addSheet })),
      h("div", { class: "strip" }, h("span", { class: "pill " + (bad.length ? "warn" : "accent") }, icon(bad.length ? "alert" : "check"), h("b", { class: "num" }, fa(okc.length)), t("monitor.22", { p0: fa(ov.checks.length) })), ov.open_alerts.length ? h("span", { class: "pill bad" }, icon("alert"), h("b", { class: "num" }, fa(ov.open_alerts.length)), t("monitor.23")) : null,
        h("button", { class: "pill", onclick: maintSheet }, icon("tool"), t("monitor.24"))),
      ov.open_alerts.length ? Card({ title: t("monitor.25"), icon: "alert", cls: "alertcard" }, h("div", { class: "list" }, ov.open_alerts.map((a) => h("div", { class: "li" }, Dot("bad"), h("div", { class: "grow" }, h("b", {}, a.check), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, detail(a.summary))), h("small", { class: "faint" }, ago(a.opened_at)),
        Button({ label: t("monitor.26"), size: "sm", variant: "outline", icon: "spark", onclick: async (e) => { const r = await send("POST", `/api/monitor/alerts/${a.id}/explain`); const j = await r.json(); if (!r.ok && j.detail && j.detail.guide) { guideSheet(j.detail.guide); return; } Sheet({ title: t("monitor.27"), body: h("p", { class: "muted", style: { whiteSpace: "pre-line" } }, r.ok ? j.explanation : t("monitor.28")) }); } }))))) : null,
      ov.checks.length ? h("div", { class: "grid", style: { marginTop: "var(--s4)" } }, ov.checks.map((c, i) => checkCard(c, series[i]))) : h("div", { class: "card" }, Empty({ icon: "monitor", title: t("monitor.29"), text: t("monitor.30"), action: null })),
      Card({ title: t("monitor.31"), icon: "history" }, alerts.length ? h("div", { class: "timeline" }, alerts.slice(0, 12).map((a) => h("div", { class: "tl" }, h("span", { class: "dot " + (a.resolved_at ? "ok" : "bad") }), h("div", { class: "grow" }, h("b", {}, a.check_name), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, detail(a.summary))), h("small", { class: "faint num" }, a.resolved_at ? t("monitor.32") + ago(a.resolved_at) : t("monitor.33") + ago(a.opened_at))))) : Empty({ icon: "check", title: t("monitor.34") })));
    root.lastChild.classList.add("mt");
  }
  function checkCard(c, s) {
    const [lbl, kind, ic] = STATE[c.state];
    const pts = s ? s.points : [];
    const ticks = h("div", { class: "uptime", role: "img", "aria-label": t("monitor.35") }, pts.slice(-48).map((p) => h("i", { class: p.ok === 1 ? "ok" : p.ok === 0 ? "bad" : "" })));
    const hasMs = pts.some((p) => p.ms);
    return h("section", { class: "card" }, h("header", {}, h("h3", {}, c.name), h("div", { class: "grow" }), Badge(lbl, kind), IconButton({ icon: "refresh", title: t("monitor.36"), size: "sm", onclick: async () => { await send("POST", `/api/monitor/checks/${c.id}/run`); load(); } })),
      h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, `${c.kind_fa} — ${c.last_detail ? detail(c.last_detail) : t("monitor.37")}`),
      hasMs ? h("div", {}, h("div", { class: "row between" }, h("span", { class: "chart-title" }, t("monitor.38")), h("b", { class: "num" }, s.avg_ms ? fa(s.avg_ms) + t("fmt.14") : "")), line(pts.map((p) => ({ y: p.ms, bad: p.ok === 0 })), { w: 320, h: 70, label: t("monitor.39") + c.name })) : null,
      h("div", {}, h("div", { class: "row between" }, h("span", { class: "chart-title" }, t("monitor.40")), h("b", { class: "num" }, s && s.uptime_pct != null ? fa(s.uptime_pct) + t("goals.7") : "—")), ticks),
      h("div", { class: "row" }, h("small", { class: "faint grow" }, c.last_run ? t("monitor.41") + ago(c.last_run) : ""), IconButton({ icon: "trash", title: t("automations.18"), size: "sm", onclick: async () => { if (await confirmSheet({ title: t("monitor.42"), text: c.name, confirm: t("automations.18") })) { await send("DELETE", `/api/monitor/checks/${c.id}`); load(); } } })));
  }
  async function addSheet() {
    const kinds = await jget("/api/monitor/kinds", {});
    let kind = "http"; const name = Input({ placeholder: t("monitor.43") }), box = h("div", { class: "col" }), ins = {};
    const draw = () => { box.replaceChildren(); Object.keys(ins).forEach((k) => delete ins[k]); (PARAMS[kind] || []).forEach(([k, ph, n]) => { ins[k] = Input({ placeholder: ph, dir: "ltr", "data-num": n ? "1" : "" }); box.append(ins[k]); }); };
    const s = Sheet({ title: t("monitor.21"), body: h("div", { class: "col" }, Field(t("monitor.44"), Select(Object.entries(kinds), kind, (v) => { kind = v; draw(); })), Field(t("automations.27"), name), box),
      actions: [Button({ label: t("content.31"), variant: "primary", onclick: async () => { const params = {}; Object.entries(ins).forEach(([k, i]) => { if (i.value.trim()) params[k] = i.dataset.num ? Number(i.value) : i.value.trim(); }); const r = await send("POST", "/api/monitor/checks", { name: name.value, kind, params }); if (r.ok) { s.close(); load(); } else toast(await errOf(r), "bad"); } })] });
    draw();
  }
  function maintSheet() {
    const mins = Input({ value: "30", inputmode: "numeric", "aria-label": t("health.17") });
    const s = Sheet({ title: t("monitor.24"), body: h("div", { class: "col" }, h("p", { class: "muted" }, t("monitor.45")), Field(t("monitor.46"), mins)),
      actions: [Button({ label: t("monitor.47"), variant: "primary", onclick: async () => { await send("POST", "/api/monitor/maintenance", { minutes: Number(mins.value) }); s.close(); toast(t("monitor.48")); } })] });
  }
  root.append(Skeleton(5, true));
  await load();
  ctx.every(30000, load);
  return root;
}
