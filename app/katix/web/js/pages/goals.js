import { t as tt } from "/js/i18n.js";
import { h, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Textarea, Check, toast, confirmSheet, Badge } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { fa } from "/js/fmt.js";
import { ring } from "/js/charts.js";
import { datePicker } from "/js/jdate.js";

export async function render() {
  const root = h("div");
  const grid = h("div", { class: "grid" }, Skeleton(4));
  const load = async () => {
    const [goals, tasks] = await Promise.all([jget("/api/goals", []), jget("/api/tasks?status=open", [])]);
    grid.replaceChildren();
    if (!goals.length) grid.append(h("div", { class: "card" }, Empty({ icon: "goals", title: tt("goals.1"), text: tt("goals.2"), action: Button({ label: tt("goals.3"), icon: "plus", variant: "primary", onclick: () => edit() }) })));
    goals.forEach((g) => grid.append(card(g, tasks.filter((t) => t.goal_id === g.id))));
  };
  function card(g, subs) {
    const wrap = h("section", { class: "card gcard" });
    const slider = h("input", { type: "range", min: 0, max: 100, value: g.progress, "aria-label": tt("goals.4"), onchange: async (e) => { await send("PATCH", `/api/goals/${g.id}`, { progress: Number(e.target.value) }); load(); } });
    const quick = Input({ placeholder: tt("goals.5"), "aria-label": tt("goals.6"), onkeydown: async (e) => { if (e.key === "Enter" && quick.value.trim()) { await send("POST", "/api/tasks", { title: quick.value.trim(), goal_id: g.id }); load(); } } });
    wrap.append(h("div", { class: "gtop" }, h("div", { class: "gring" }, ring(g.progress, { size: 84, stroke: 8, label: g.title }), h("b", { class: "num" }, fa(g.progress) + tt("goals.7"))),
      h("div", { class: "grow" }, h("h3", { style: { fontSize: "var(--fs-h)", fontWeight: 650 } }, g.title), g.description ? h("p", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, g.description) : null,
        h("div", { class: "row wrap", style: { marginTop: "6px" } }, g.target_date_fa ? Badge(g.target_date_fa, "accent") : null, Badge(tt("goals.8", { p0: fa(g.tasks_done), p1: fa(g.tasks_open) })))), IconButton({ icon: "edit", title: tt("goals.9"), onclick: () => edit(g) })),
      slider, subs.length ? h("div", { class: "subtasks" }, subs.slice(0, 5).map((t) => h("div", { class: "li" }, Check(false, async () => { await send("PATCH", `/api/tasks/${t.id}`, { status: "done" }); toast(tt("goals.10")); load(); }, tt("act.2")), h("span", { class: "grow trunc" }, t.title)))) : null, quick);
    return wrap;
  }
  function edit(g) {
    const title = Input({ value: g ? g.title : "" }), desc = Textarea({ value: g ? g.description : "" });
    const date = datePicker({ value: g?.target_date || "", withTime: false, placeholder: tt("goals.11") });
    const s = Sheet({ title: g ? tt("goals.12") : tt("goals.3"), body: h("div", { class: "col" }, Field(tt("goals.13"), title), Field(tt("goals.14"), desc), Field(tt("goals.11"), date)),
      actions: [g ? Button({ label: tt("automations.18"), variant: "danger", onclick: async () => { if (await confirmSheet({ title: tt("goals.15"), text: g.title, confirm: tt("automations.18") })) { await send("DELETE", `/api/goals/${g.id}`); s.close(); load(); } } }) : null,
        Button({ label: tt("automations.34"), variant: "primary", onclick: async () => { const body = { title: title.value, description: desc.value, target_date: date.value ? date.value.slice(0, 10) : undefined }; const r = g ? await send("PATCH", `/api/goals/${g.id}`, body) : await send("POST", "/api/goals", body); if (r.ok) { s.close(); load(); } else toast(await errOf(r), "bad"); } })] });
  }
  root.append(h("div", { class: "page-h" }, h("div", {}, h("h2", {}, tt("main.4")), h("div", { class: "sub" }, tt("goals.16"))), h("div", { class: "grow" }), Button({ label: tt("goals.3"), icon: "plus", variant: "primary", onclick: () => edit() })), grid);
  await load();
  return root;
}
