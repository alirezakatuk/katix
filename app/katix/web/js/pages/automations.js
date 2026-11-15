import { t } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Select, Switch, Badge, toast, confirmSheet } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { ago, fa } from "/js/fmt.js";

export async function render(ctx) {
  const root = h("div");
  const load = async () => {
    const [meta, autos, log] = await Promise.all([jget("/api/automations/meta", { events: {}, actions: {}, ops: [] }), jget("/api/automations", []), jget("/api/automations/log", [])]);
    root.replaceChildren(h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("labels.51")), h("div", { class: "sub" }, t("automations.1"))), h("div", { class: "grow" }), Button({ label: t("automations.2"), icon: "plus", variant: "primary", onclick: () => builder(meta) })),
      autos.length ? h("div", { class: "col" }, autos.map((a) => rule(a, meta))) : h("div", { class: "card" }, Empty({ icon: "automations", title: t("automations.3"), text: t("automations.4"), action: Button({ label: t("automations.5"), variant: "primary", onclick: () => builder(meta) }) })),
      Card({ title: t("automations.6"), icon: "history", cls: "mt" }, log.length ? h("div", { class: "list" }, log.slice(0, 15).map((l) => h("div", { class: "li" }, h("span", { class: "badge " + ({ done: "ok", error: "bad", rate_limited: "warn", dry_run: "info" }[l.outcome] || "") }, { done: t("act.2"), error: t("automations.7"), rate_limited: t("automations.8"), dry_run: t("automations.9") }[l.outcome] || l.outcome), h("span", { class: "grow muted trunc" }, l.detail), h("small", { class: "faint" }, ago(l.ts))))) : Empty({ icon: "history", title: t("automations.10") })));
  };
  const rule = (a, meta) => {
    const cond = a.cond_field ? [t("automations.11"), h("span", { class: "tok ltr" }, a.cond_field), " ", h("span", { class: "tok ltr" }, a.cond_op), " ", h("span", { class: "tok ltr" }, a.cond_value)] : [];
    const detail = a.action_params.text || a.action_params.title || a.action_params.prompt || a.action_params.action || "";
    return h("section", { class: "card rule" }, h("div", { class: "row" }, h("b", { class: "grow" }, a.name), Switch(!!a.enabled, async (v) => { await send("PATCH", `/api/automations/${a.id}`, { enabled: v }); }, t("automations.12")), IconButton({ icon: "play", title: t("automations.13"), onclick: async () => { const r = await (await send("POST", `/api/automations/${a.id}/dry-run`, { data: { id: 1, total: "9000000", customer: t("automations.14"), check: t("automations.14"), kind: a.cond_value } })).json(); Sheet({ title: t("automations.15"), body: h("div", { class: "col" }, Badge(r.matches ? t("automations.16") : t("automations.17"), r.matches ? "ok" : ""), h("pre", { class: "ltr cmd" }, r.would_do)) }); load(); } }), IconButton({ icon: "trash", title: t("automations.18"), onclick: async () => { if (await confirmSheet({ title: t("automations.19"), text: a.name, confirm: t("automations.18") })) { await send("DELETE", `/api/automations/${a.id}`); load(); } } })),
      h("p", { class: "sentence" }, h("span", { class: "kw" }, t("automations.20")), " ", h("span", { class: "tok" }, meta.events[a.event_type] || a.event_type), ...cond, h("span", { class: "kw" }, t("automations.21")), h("span", { class: "tok accent" }, meta.actions[a.action] || a.action), detail ? [" ← ", h("span", { class: "ltr tokq" }, detail)] : null));
  };
  function builder(meta) {
    const name = Input({ placeholder: t("automations.22") }); let ev = Object.keys(meta.events)[0], act = Object.keys(meta.actions)[0], op = "=";
    const cf = Input({ placeholder: t("automations.23"), dir: "ltr" }), cv = Input({ placeholder: t("automations.24"), dir: "ltr" }), p1 = Input({ placeholder: t("automations.25") }), p2 = Input({ placeholder: t("automations.26"), dir: "ltr" });
    const sentence = h("p", { class: "sentence" });
    const paint = () => { sentence.replaceChildren(h("span", { class: "kw" }, t("automations.20")), " ", h("span", { class: "tok" }, meta.events[ev]), cf.value ? [t("automations.11"), h("span", { class: "tok ltr" }, cf.value), " ", op, " ", h("span", { class: "tok ltr" }, cv.value || "…")] : "", h("span", { class: "kw" }, t("automations.21")), h("span", { class: "tok accent" }, meta.actions[act])); };
    [cf, cv, p1].forEach((i) => i.addEventListener("input", paint));
    const s = Sheet({ title: t("automations.2"), wide: true, body: h("div", { class: "col" }, sentence, Field(t("automations.27"), name), Field(t("automations.20"), Select(Object.entries(meta.events), ev, (v) => { ev = v; paint(); })), h("div", { class: "row wrap" }, h("div", { class: "grow" }, Field(t("automations.28"), cf)), Field(t("automations.29"), Select(meta.ops.map((o) => [o, o]), op, (v) => { op = v; paint(); })), h("div", { class: "grow" }, Field(t("automations.24"), cv))),
      Field(t("automations.30"), Select(Object.entries(meta.actions), act, (v) => { act = v; paint(); })), Field(act === "propose_action" ? t("automations.31") : t("automations.32"), p1), act === "propose_action" ? Field(t("automations.33"), p2) : null),
      actions: [Button({ label: t("automations.34"), variant: "primary", onclick: async () => { const ap = act === "notify" ? { text: p1.value } : act === "create_task" ? { title: p1.value } : act === "run_prompt" ? { prompt: p1.value } : { action: p1.value, params: p2.value ? { container: p2.value } : {}, reason: t("labels.51") };
        const r = await send("POST", "/api/automations", { name: name.value, event_type: ev, cond_field: cf.value || null, cond_op: cf.value ? op : null, cond_value: cf.value ? cv.value : null, action: act, action_params: ap }); if (r.ok) { s.close(); load(); } else toast(await errOf(r), "bad"); } })] });
    paint();
  }
  root.append(Skeleton(4, true));
  await load();
  return root;
}
