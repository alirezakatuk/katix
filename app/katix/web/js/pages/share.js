import { t } from "/js/i18n.js";
import { h, Card, Button, Empty, toast, Textarea } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { send } from "/js/api.js";
import { get, del } from "/js/idb.js";

export async function render() {
  const pend = await get("share", "pending").catch(() => null);
  if (!pend) return h("div", { class: "card" }, Empty({ icon: "send", title: t("share.1"), text: t("share.2") }));
  const text = [pend.title, pend.text, pend.url].filter(Boolean).join("\n");
  const ta = Textarea({ value: text, rows: 6, "aria-label": t("share.3") });
  const done = async (msg) => { await del("share", "pending"); toast(msg); location.hash = "#/today"; };
  const imgs = pend.files.filter((f) => f.type.startsWith("image/")).map((f) => h("img", { class: "shareimg", alt: f.name, src: URL.createObjectURL(f.blob) }));
  return h("div", { class: "col" }, h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("share.4")), h("div", { class: "sub" }, t("share.5")))),
    h("section", { class: "card" }, ta, imgs.length ? h("div", { class: "row wrap" }, imgs) : null),
    h("div", { class: "col" },
      Button({ label: t("news.9"), icon: "notes", variant: "primary", size: "lg", onclick: async () => { const r = await send("POST", "/api/notes", { body: ta.value || "—", title: pend.title || t("main.16"), tags: t("share.6") }); if (r.ok) done(r.status === 202 ? t("share.7") : t("news.11")); } }),
      Button({ label: t("share.8"), icon: "tasks", variant: "outline", size: "lg", onclick: async () => { const r = await send("POST", "/api/tasks", { title: (pend.title || pend.text || pend.url || t("manager.28")).split("\n")[0].slice(0, 200) }); if (r.ok) done(t("share.9")); } }),
      Button({ label: t("share.10"), icon: "spark", variant: "outline", size: "lg", onclick: async () => { sessionStorage.setItem("katix_prompt", t("share.11") + ta.value); await del("share", "pending"); location.hash = "#/chat"; } }),
      Button({ label: t("share.12"), variant: "ghost", onclick: () => done(t("share.13")) })));
}
