import { t as tt } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Textarea, Select, Segmented, Badge, toast, totpDialog, withTotp, confirmSheet } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { ago, fa, timeOf, ltr } from "/js/fmt.js";
import { datePicker, labelOf } from "/js/jdate.js";

const COLS = [["draft", tt("content.1"), "edit"], ["approved", tt("content.2"), "clock"], ["published", tt("content.3"), "check"], ["failed", tt("act.11"), "alert"]];

export async function render(ctx) {
  const root = h("div");
  const load = async () => {
    const [chs, drafts] = await Promise.all([jget("/api/content/channels", []), jget("/api/content/drafts", [])]);
    const byCol = (k) => drafts.filter((d) => d.status === k);
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, tt("main.10")), h("div", { class: "sub" }, tt("content.4"))), h("div", { class: "grow" }),
        Button({ icon: "settings", variant: "outline", title: tt("content.5"), onclick: () => channelsSheet(chs, load) }), Button({ label: tt("content.6"), icon: "plus", variant: "primary", onclick: () => compose(chs, null, load) })),
      !chs.length ? h("div", { class: "card" }, Empty({ icon: "content", title: tt("content.7"), text: tt("content.8"), action: Button({ label: tt("content.9"), variant: "primary", onclick: () => channelsSheet(chs, load) }) })) :
        h("div", { class: "board" }, COLS.map(([k, t, ic]) => h("section", { class: "col-b" }, h("header", { class: "row" }, icon(ic), h("b", {}, t), h("span", { class: "badge num" }, fa(byCol(k).length))), h("div", { class: "col" }, byCol(k).length ? byCol(k).map((d) => post(d, chs)) : [h("div", { class: "empty-col" }, tt("content.10"))])))),
      weekStrip(drafts));
  };
  const post = (d, chs) => h("button", { class: "post", type: "button", onclick: () => compose(chs, d, load) }, h("div", { class: "row" }, h("span", { class: "badge " + (d.kind === "telegram" ? "info" : "accent") }, icon(d.kind === "telegram" ? "telegram" : "image"), ltr(d.handle.replace("https://instagram.com/", ""))), h("div", { class: "grow" }), d.scheduled_for ? h("small", { class: "faint num" }, labelOf(d.scheduled_for.slice(0, 10)) + " · " + timeOf(d.scheduled_for)) : null), h("p", {}, d.body), d.error ? h("small", { class: "err" }, d.error) : null);
  function weekStrip(drafts) {
    const sch = drafts.filter((d) => d.scheduled_for && d.status === "approved");
    return h("section", { class: "card mt" }, h("header", {}, h("h3", {}, icon("calendar"), tt("content.11"))), sch.length ? h("div", { class: "list" }, sch.map((d) => h("div", { class: "li" }, h("span", { class: "badge accent num" }, labelOf(d.scheduled_for.slice(0, 10)) + " · " + timeOf(d.scheduled_for)), h("span", { class: "grow trunc" }, d.body), h("small", { class: "faint" }, d.handle)))) : Empty({ icon: "calendar", title: tt("content.12"), text: tt("content.13") }));
  }
  function compose(chs, d, reload) {
    let channel = d ? d.channel_id : chs[0]?.id;
    const ta = Textarea({ value: d ? d.body : sessionStorage.getItem("content_topic") || "", rows: 7, "aria-label": tt("content.14"), placeholder: tt("content.15") });
    sessionStorage.removeItem("content_topic");
    const topic = Input({ placeholder: tt("content.16") });
    const sched = datePicker({ value: d && d.scheduled_for ? "" : "", placeholder: tt("content.17") });
    const prev = h("div", { class: "preview" });
    const chOf = () => chs.find((c) => c.id === Number(channel));
    const paintPreview = () => { const c = chOf(); prev.replaceChildren(c && c.kind === "instagram" ? h("div", { class: "igp" }, h("div", { class: "row" }, h("span", { class: "igav" }), h("b", { class: "ltr", style: { fontFamily: "var(--font)" } }, c.handle.replace("https://instagram.com/", ""))), h("div", { class: "igimg" }, icon("image")), h("p", {}, h("b", {}, c.title || "my.shop"), " ", ta.value || "…")) : h("div", { class: "tgp" }, h("div", { class: "tgbub" }, h("b", { class: "accentword" }, c ? c.title || c.handle : tt("content.18")), h("p", {}, ta.value || "…"), h("small", { class: "faint" }, tt("content.19"))))); };
    ta.addEventListener("input", paintPreview);
    const s = Sheet({ title: d ? tt("content.20") : tt("content.6"), wide: true, body: h("div", { class: "col" }, Field(tt("content.18"), Select(chs.map((c) => [c.id, `${c.kind === "telegram" ? tt("content.21") : tt("content.22")} ${c.handle}`]), channel, (v) => { channel = v; paintPreview(); })),
      Field(tt("automations.32"), ta), h("div", { class: "row" }, h("div", { class: "grow" }, topic), Button({ label: tt("content.23"), icon: "spark", variant: "outline", onclick: async () => { const r = await send("POST", "/api/content/drafts/generate", { channel_id: Number(channel), topic: topic.value, use_news: true }); if (r.ok) { s.close(); toast(tt("content.24")); reload(); } else toast(await errOf(r), "bad"); } })),
      d ? Field(tt("content.25"), sched) : null, prev),
      actions: [d && d.status !== "published" ? Button({ label: tt("approvals.23"), variant: "danger", onclick: async () => { await send("POST", `/api/content/drafts/${d.id}/reject`); s.close(); reload(); } }) : null,
        Button({ label: tt("automations.34"), variant: "outline", onclick: async () => { const r = d ? await send("PATCH", `/api/content/drafts/${d.id}`, { body: ta.value, scheduled_for: sched.value || undefined }) : await send("POST", "/api/content/drafts", { channel_id: Number(channel), body: ta.value }); if (r.ok) { s.close(); toast(tt("content.26")); reload(); } else toast(await errOf(r), "bad"); } }),
        d && (d.status === "draft" || d.status === "failed") ? Button({ label: tt("content.27"), icon: "check", variant: "primary", onclick: async () => { const r = await withTotp("POST", `/api/content/drafts/${d.id}/approve`, {}); if (r.ok) { s.close(); toast(tt("content.28")); reload(); } else toast(await errOf(r), "bad"); } }) : null,
        d && d.status === "approved" ? Button({ label: tt("content.29"), variant: "primary", onclick: async () => { const r = await (await send("POST", `/api/content/drafts/${d.id}/publish-now`)).json(); toast(r.result); s.close(); reload(); } }) : null] });
    paintPreview();
  }
  function channelsSheet(chs, reload) {
    let kind = "telegram"; const handle = Input({ placeholder: tt("content.30"), dir: "ltr" });
    const s = Sheet({ title: tt("content.5"), body: h("div", { class: "col" }, h("div", { class: "list" }, chs.map((c) => h("div", { class: "li" }, icon(c.kind === "telegram" ? "telegram" : "image"), h("span", { class: "grow ltr", style: { fontFamily: "var(--font)" } }, c.handle), IconButton({ icon: "trash", size: "sm", title: tt("automations.18"), onclick: async () => { await send("DELETE", `/api/content/channels/${c.id}`); s.close(); reload(); } })))),
      h("div", { class: "row" }, Segmented([["telegram", tt("content.21")], ["instagram", tt("content.22")]], kind, (v) => (kind = v)), h("div", { class: "grow" }, handle), Button({ label: tt("content.31"), variant: "primary", onclick: async () => { const r = await send("POST", "/api/content/channels", { kind, handle: handle.value }); if (r.ok) { s.close(); reload(); } else toast(await errOf(r), "bad"); } })), h("small", { class: "faint" }, tt("content.32"))) });
  }
  root.append(Skeleton(5, true));
  await load();
  return root;
}
