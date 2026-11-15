import { t } from "/js/i18n.js";
import { h, Card, Switch, Empty, Skeleton, toast, withTotp, Badge } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { loadCfg } from "/js/store.js";
import { fa } from "/js/fmt.js";

// «بخش‌ها»: every part of Katix on one screen, one card each (icon, one line, switch) with its sub-features. Changes apply immediately everywhere (menu, Today, jobs, notifications).
export async function render(ctx) {
  const root = h("div", { class: "sections" });
  root.append(Skeleton(4, true));
  const apply = async (changes, sensitive) => {
    const r = sensitive ? await withTotp("PUT", "/api/settings", { changes }) : await send("PUT", "/api/settings", { changes });
    if (!r.ok) { toast(await errOf(r), "bad"); return false; }
    try { await loadCfg(); } catch { /* menu refresh is best effort */ }
    return true;
  };
  async function draw() {
    const j = await jget("/api/settings/sections", null);
    if (!j) { root.replaceChildren(Empty({ icon: "alert", title: t("sections.1") })); return; }
    const on = j.sections.filter((s) => s.on).length;
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("main.14")), h("div", { class: "sub" }, t("sections.2"))), h("div", { class: "grow" }), Badge(fa(t("sections.3", { on: on, length: j.sections.length })), "")),
      h("div", { class: "grid" }, j.sections.map((s) => {
        const card = h("section", { class: "card sec" + (s.on ? "" : " off") },
          h("header", {}, h("div", { class: "art sm" }, icon(s.icon)), h("div", { class: "grow" }, h("h3", {}, s.title), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, s.desc)),
            Switch(s.on, async (v) => { if (await apply({ [s.key]: v }, false)) { toast(v ? t("sections.4", { title: s.title }) : t("sections.5", { title: s.title })); draw(); } else draw(); }, s.title)));
        if (s.subs.length) card.append(h("div", { class: "list sub" }, s.subs.map((b) => h("div", { class: "li" }, h("span", { class: "grow" }, b.label),
          Switch(b.on, async (v) => {
            let changes;
            if (b.member) { const cur = (j.sections.flatMap((x) => x.subs).filter((x) => x.key === b.key && x.on).map((x) => x.member)); changes = { [b.key]: v ? [...new Set([...cur, b.member])] : cur.filter((m) => m !== b.member) }; }
            else changes = { [b.key]: v };
            if (await apply(changes, false)) draw(); else draw();
          }, b.label)))));
        if (s.classes) card.append(h("div", { class: "list sub" }, h("div", { class: "muted", style: { fontSize: "var(--fs-cap)", padding: "0 var(--s2)" } }, t("sections.6")), s.classes.map((c) => h("div", { class: "li" }, h("span", { class: "grow" }, c.label),
          Switch(c.on, async (v) => {
            const sch = await jget("/api/settings/schema"); const cur = JSON.parse(JSON.stringify((sch.settings.find((x) => x.key === "notify.routing") || {}).value || {}));
            const set = new Set(cur[c.kind] || []); v ? set.add("push") : set.delete("push"); cur[c.kind] = [...set];
            if (await apply({ "notify.routing": cur }, true)) draw(); else draw();
          }, c.label)))));
        return card;
      })));
  }
  await draw();
  return root;
}
