import { t } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, ErrorState, Skeleton, Sheet, Field, Input, Select, Badge, Dot, toast, Tabs } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf, api } from "/js/api.js";
import { fa, num } from "/js/fmt.js";
import { meter, levelKind } from "/js/charts.js";

export async function render(ctx) {
  const root = h("div");
  const load = async () => {
    const [st, ex, acts, cfg] = await Promise.all([api("/api/servers/status"), jget("/api/servers/executor", { connected: false }), jget("/api/servers/actions", { actions: [] }), jget("/api/settings/schema", { settings: [] })]);
    if (!st.ok) { root.replaceChildren(h("div", { class: "page-h" }, h("h2", {}, t("main.7"))), h("div", { class: "card" }, Empty({ icon: "servers", title: t("servers.1"), text: t("servers.2"), action: Button({ label: t("servers.3"), icon: "refresh", variant: "outline", onclick: load }) }))); return; }
    const d = await st.json();
    const diskPct = parseInt((/(\d+)%/.exec(d.disk || "") || [])[1] || "0", 10);
    const memM = /Mem:\s+(\d+)\s+(\d+)\s+\d+\s+\d+\s+\d+\s+(\d+)/.exec(d.memory || ""); const memUsedPct = memM ? Math.round((100 * (+memM[1] - +memM[3])) / +memM[1]) : 0;
    const load1 = parseFloat((d.load || "0").split(" ")[0]);
    const logSources = (cfg.settings.find((s) => s.key === "servers.log_sources") || { value: [] }).value;
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("main.7")), h("div", { class: "sub" }, t("servers.4"))), h("div", { class: "grow" }), Badge(ex.connected ? t("servers.5") : t("servers.6"), ex.connected ? "ok" : "bad"), ex.panic ? Badge(t("servers.7"), "bad") : null, Button({ icon: "refresh", variant: "outline", title: t("servers.8"), onclick: load })),
      h("div", { class: "grid" },
        h("div", { class: "card" }, h("header", {}, h("h3", {}, icon("disk"), t("servers.9"))), h("div", { class: "big num" }, fa(diskPct) + t("goals.7")), meter(diskPct, levelKind(diskPct, 75, 90)), h("pre", { class: "ltr cmd", style: { fontSize: ".72rem" } }, d.disk)),
        h("div", { class: "card" }, h("header", {}, h("h3", {}, icon("cpu"), t("servers.10"))), h("div", { class: "big num" }, fa(memUsedPct) + t("goals.7")), meter(memUsedPct, levelKind(memUsedPct, 75, 90)), h("pre", { class: "ltr cmd", style: { fontSize: ".72rem" } }, d.memory)),
        h("div", { class: "card" }, h("header", {}, h("h3", {}, icon("monitor"), t("servers.11"))), h("div", { class: "big num" }, fa(load1)), h("small", { class: "faint" }, t("servers.12")), h("div", { class: "kv" }, h("span", {}, t("servers.13")), h("b", { class: "ltr" }, d.uptime || "—")))),
      Card({ title: t("servers.14"), icon: "box" }, h("div", { class: "list" }, d.containers.map((c) => h("div", { class: "li" }, Dot(c.up && c.healthy ? "ok" : "bad"), h("b", { class: "grow ltr", style: { fontFamily: "var(--font)" } }, c.name), h("small", { class: "faint ltr" }, c.image), h("span", { class: "badge " + (c.up && c.healthy ? "ok" : "bad") }, c.status))))),
      Card({ title: t("servers.15"), icon: "notes", desc: logSources.length ? t("servers.16") + logSources.join(t("labels.60")) : "" }, logsPanel(d.containers)),
      Card({ title: t("servers.17"), icon: "shield", desc: t("servers.18") }, h("div", { class: "list" }, acts.actions.map((a) => h("div", { class: "li" }, h("span", { class: "badge " + ({ read: "ok", low: "warn", risky: "bad" }[a.risk]) }, { read: t("servers.19"), low: t("approvals.20"), risky: t("approvals.19") }[a.risk]), h("b", { class: "grow" }, a.fa), h("small", { class: "faint ltr" }, a.name),
        a.risk !== "read" && !a.disabled ? Button({ label: t("servers.20"), size: "sm", variant: "outline", onclick: () => proposeSheet(a) }) : null)))));
    root.lastChild.classList.add("mt");
    root.querySelectorAll(".card").forEach((c, i) => i > 2 && c.classList.add("mt"));
  }
  function logsPanel(containers) {
    const sel = Select(containers.map((c) => [c.name, c.name]), containers[0]?.name, () => {}), out = h("pre", { class: "ltr cmd scroll", style: { maxHeight: "260px", minHeight: "80px" } }, t("servers.21"));
    return h("div", { class: "col" }, h("div", { class: "row" }, h("div", { class: "grow" }, sel), Button({ label: t("servers.22"), icon: "eye", variant: "outline", onclick: async () => { out.textContent = "…"; const r = await send("POST", "/api/servers/read", { action: "docker_logs", params: { container: sel.value, lines: 50 } }); out.textContent = r.ok ? (await r.json()).output || t("servers.23") : await errOf(r); } })), out);
  }
  function proposeSheet(a) {
    const param = a.params[0] ? Input({ placeholder: a.params[0] === "container" ? t("monitor.11") : a.params[0], dir: "ltr" }) : null, why = Input({ placeholder: t("servers.24") });
    const s = Sheet({ title: a.fa, body: h("div", { class: "col" }, h("p", { class: "muted" }, a.risk === "risky" ? t("servers.25") : t("servers.26")), param ? Field(t("automations.33"), param) : null, Field(t("servers.27"), why)),
      actions: [Button({ label: t("servers.28"), variant: "primary", onclick: async () => { const r = await send("POST", "/api/approvals/propose", { action: a.name, params: a.params[0] ? { [a.params[0]]: param.value.trim() } : {}, reason: why.value }); if (r.ok) { s.close(); toast(t("servers.29")); location.hash = "#/approvals"; } else toast(await errOf(r), "bad"); } })] });
  }
  root.append(Skeleton(5, true));
  await load();
  return root;
}
