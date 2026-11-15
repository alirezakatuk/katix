import { t } from "/js/i18n.js";
import { h, Card, Empty, Skeleton, Segmented, Badge, markdown, Button } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send } from "/js/api.js";
import { ago, fa, dateOf } from "/js/fmt.js";
import { labelOf } from "/js/jdate.js";

const KIND = { morning: [t("reports.1"), "sun"], night: [t("reports.2"), "moon"], weekly: [t("reports.3"), "reports"] };

export async function render(ctx) {
  const root = h("div", { class: "split" });
  const listCol = h("div", { class: "listcol" }), edCol = h("div", { class: "edcol" });
  root.append(listCol, edCol);
  let items = [], kind = "", sel = ctx.params[0] ? Number(ctx.params[0]) : null;
  async function load() {
    items = await jget("/api/reports" + (kind ? "?kind=" + kind : ""), []);
    drawList();
    if (!sel && items[0] && matchMedia("(min-width:900px)").matches) open(items[0].id);
  }
  function drawList() {
    const list = h("div", { class: "col", style: { gap: "var(--s2)" } });
    if (!items.length) list.append(h("div", { class: "card" }, Empty({ icon: "reports", title: t("reports.4"), text: t("reports.5") })));
    items.forEach((r) => list.append(h("button", { class: "noteitem" + (sel === r.id ? " on" : ""), type: "button", onclick: () => open(r.id) }, h("b", {}, icon(KIND[r.kind][1]), h("span", {}, KIND[r.kind][0])), h("small", { class: "faint num" }, labelOf(r.period_key) + " · " + ago(r.created_at)))));
    listCol.replaceChildren(h("div", { class: "row" }, Segmented([["", t("news.20")], ["morning", t("reports.6")], ["night", t("reports.7")], ["weekly", t("reports.8")]], kind, (v) => { kind = v; load(); }, t("reports.9")), h("div", { class: "grow" }), Button({ icon: "plus", variant: "outline", size: "sm", title: t("reports.10"), onclick: async (e) => { const r = await send("POST", "/api/reports/generate", { kind: kind || "morning" }); if (r.ok) { const j = await r.json(); sel = j.id; load(); open(j.id); } } })), list);
  }
  async function open(id) {
    sel = id; root.classList.add("in-editor");
    const r = await jget("/api/reports/" + id);
    if (!r) return;
    const lines = r.body.split("\n"), first = lines[0].replace(/[☀️🌙📈📌]/g, "").trim();
    edCol.replaceChildren(h("article", { class: "card article" }, h("div", { class: "row" }, Button({ icon: "back", variant: "ghost", title: t("notes.13"), cls: "backbtn", onclick: () => root.classList.remove("in-editor") }), Badge(KIND[r.kind][0], "accent"), r.source === "fallback" ? Badge(t("reports.11"), "warn") : null, h("div", { class: "grow" }), h("small", { class: "faint num" }, labelOf(r.period_key)), Button({ icon: "download", variant: "ghost", size: "sm", title: t("reports.12"), onclick: () => window.print() })),
      h("h2", { class: "atitle" }, first), markdown(lines.slice(1).join("\n").replace(/^(.+?)[:：]\s/gm, "**$1:** "))));
    drawList();
  }
  listCol.append(Skeleton(4, true));
  edCol.append(h("div", { class: "card", style: { height: "100%", justifyContent: "center" } }, Empty({ icon: "reports", title: t("reports.13") })));
  await load();
  if (sel) open(sel);
  return root;
}
