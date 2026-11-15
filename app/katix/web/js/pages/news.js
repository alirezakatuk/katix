import { t } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Textarea, Select, Badge, toast, Chips } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { ago, fa } from "/js/fmt.js";

export async function render(ctx) {
  const root = h("div");
  let filter = "";
  const load = async () => {
    const [digests, items, sources] = await Promise.all([jget("/api/news/digests", []), jget("/api/news/items?limit=80", []), jget("/api/news/sources", [])]);
    const d = digests[0];
    const lines = d ? d.body.split("\n").filter((l) => l.trim()) : [];
    const srcNames = [...new Set(items.map((i) => i.source).filter(Boolean))];
    const shown = items.filter((i) => !filter || i.source === filter);
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("main.9")), h("div", { class: "sub" }, t("news.1", { p0: fa(sources.length) }))), h("div", { class: "grow" }),
        Button({ label: t("news.2"), icon: "refresh", variant: "outline", onclick: async (e) => { const r = await (await send("POST", "/api/news/fetch")).json(); toast(t("news.3", { p0: fa(r.new ?? 0) })); load(); } }),
        Button({ label: t("news.4"), icon: "spark", variant: "primary", onclick: async () => { const r = await send("POST", "/api/news/digest"); if (r.ok) { toast(t("news.5")); load(); } else toast(await errOf(r), "bad"); } }), Button({ icon: "settings", variant: "outline", title: t("news.6"), onclick: () => sourcesSheet(sources, load) })),
      h("div", { class: "grid" },
        h("section", { class: "card span2" }, h("header", {}, h("h3", {}, icon("spark"), t("news.7")), h("div", { class: "grow" }), d ? Badge(t("news.8", { p0: fa(d.item_count), p1: ago(d.created_at) })) : null),
          d ? h("div", {}, lines.map((l, i) => { const m = /^([^:：]{2,14})[:：]\s*(.*)$/.exec(l); return h("div", { class: "hl" }, h("span", { class: "n num" }, fa(i + 1)), h("div", { class: "grow" }, m ? [h("b", { class: "accentword" }, m[1] + ": "), m[2]] : l), IconButton({ icon: "notes", size: "sm", title: t("news.9"), onclick: async () => { await send("POST", "/api/notes", { body: l, title: t("news.10"), tags: t("news.10") }); toast(t("news.11")); } }), IconButton({ icon: "content", size: "sm", title: t("news.12"), onclick: () => { sessionStorage.setItem("content_topic", l); location.hash = "#/content"; } })); })) : Empty({ icon: "news", title: t("news.13"), text: t("news.14") })),
        h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("globe"), t("news.6"))), h("div", { class: "list" }, sources.slice(0, 8).map((s) => h("div", { class: "li" }, h("span", { class: "dot " + (s.last_error ? "bad" : "ok") }), h("span", { class: "grow trunc" }, s.title || s.url), h("small", { class: "faint" }, s.last_error ? s.last_error : s.kind === "telegram" ? t("content.21") : t("news.15"))))), sources.length ? null : Empty({ icon: "globe", title: t("news.16"), text: t("news.17") }), Button({ label: t("news.18"), variant: "outline", size: "sm", onclick: () => sourcesSheet(sources, load) }))),
      h("section", { class: "card mt" }, h("header", {}, h("h3", {}, icon("news"), t("news.19")), h("div", { class: "grow" })), srcNames.length ? h("div", { class: "chips" }, [h("button", { class: "chip", "aria-pressed": String(!filter), onclick: () => { filter = ""; load(); } }, t("news.20")), ...srcNames.map((n) => h("button", { class: "chip", "aria-pressed": String(filter === n), onclick: () => { filter = n; load(); } }, n))]) : null,
        h("div", { class: "list" }, shown.slice(0, 30).map((i) => h("div", { class: "li" }, h("span", { class: "grow" }, i.title), h("small", { class: "faint" }, (i.source || "") + " · " + ago(i.fetched_at)))), shown.length ? null : Empty({ icon: "news", title: t("news.21") }))));
  };
  function sourcesSheet(sources, reload) {
    const url = Input({ placeholder: t("news.22"), dir: "ltr" }), paste = Textarea({ rows: 4, placeholder: t("news.23"), dir: "ltr" });
    const s = Sheet({ title: t("news.24"), wide: true, body: h("div", { class: "col" }, h("div", { class: "list" }, sources.map((x) => h("div", { class: "li" }, h("span", { class: "grow trunc ltr" }, x.url), IconButton({ icon: "trash", size: "sm", title: t("automations.18"), onclick: async () => { await send("DELETE", `/api/news/sources/${x.id}`); s.close(); reload(); } })))),
      Field(t("news.25"), h("div", { class: "row" }, h("div", { class: "grow" }, url), Button({ label: t("content.31"), variant: "primary", onclick: async () => { const r = await send("POST", "/api/news/sources", { url: url.value }); if (r.ok) { s.close(); reload(); } else toast(await errOf(r), "bad"); } }))),
      Field(t("news.26"), paste), h("div", { class: "row" }, Button({ label: t("news.27"), variant: "outline", onclick: async () => { const r = await (await send("POST", "/api/news/import", { text: paste.value })).json(); toast(t("news.28", { p0: fa(r.added), p1: fa(r.skipped), p2: fa(r.own_channels) })); s.close(); reload(); } }),
        Button({ label: t("news.29"), variant: "ghost", onclick: async () => { const r = await send("POST", "/api/news/import-file"); if (r.ok) { toast(t("news.30")); s.close(); reload(); } else toast(t("news.31"), "warn"); } }))) });
  }
  root.append(Skeleton(5, true));
  await load();
  return root;
}
