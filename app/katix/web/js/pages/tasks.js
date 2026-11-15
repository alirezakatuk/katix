import { t as tt } from "/js/i18n.js";
import { h, Button, IconButton, Segmented, Check, Empty, ErrorState, Skeleton, Sheet, Field, Input, Textarea, Select, toast, confirmSheet, Badge } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { fa, timeOf, dateOf, todayIsoTehran } from "/js/fmt.js";
import { datePicker, labelOf } from "/js/jdate.js";

const VIEWS = [["today", tt("jdate.25")], ["upcoming", tt("tasks.1")], ["someday", tt("jdate.29")], ["done", tt("tasks.2")]];
const PRI = { 1: [tt("tasks.3"), "bad"], 2: [tt("settings.24"), ""], 3: [tt("tasks.4"), ""] };

export async function render(ctx) {
  let view = sessionStorage.getItem("tasks_view") || "today";
  const root = h("div");
  const listHost = h("div");
  let all = [], done = [], goals = [];
  const today = todayIsoTehran();
  const dayOf = (t) => (t.due_at ? new Date(t.due_at).toLocaleDateString("en-CA", { timeZone: "Asia/Tehran" }) : null);
  const bucket = (t) => { const d = dayOf(t); return !d ? "someday" : d <= today ? "today" : "upcoming"; };
  const reload = async () => {
    [all, done, goals] = await Promise.all([jget("/api/tasks?status=open", null), jget("/api/tasks?status=done", []), jget("/api/goals", [])]);
    if (all === null) { listHost.replaceChildren(ErrorState(reload)); return; }
    draw();
  };
  const counts = () => ({ today: all.filter((t) => bucket(t) === "today").length, upcoming: all.filter((t) => bucket(t) === "upcoming").length, someday: all.filter((t) => bucket(t) === "someday").length, done: done.length });
  const seg = h("div");
  function draw() {
    const c = counts();
    seg.replaceChildren(Segmented(VIEWS.map(([v, t]) => [v, `${t} ${fa(c[v])}`]), view, (v) => { view = v; sessionStorage.setItem("tasks_view", v); draw(); }, tt("tasks.5")));
    const items = view === "done" ? done.slice().reverse() : all.filter((t) => bucket(t) === view);
    listHost.replaceChildren();
    if (!items.length) { listHost.append(Empty({ icon: view === "done" ? "check" : "tasks", title: { today: tt("tasks.6"), upcoming: tt("tasks.7"), someday: tt("tasks.8"), done: tt("tasks.9") }[view], text: view === "done" ? tt("tasks.10") : tt("tasks.11") })); return; }
    let drag = null;
    items.forEach((t) => {
      const late = t.due_at && new Date(t.due_at) < new Date() && t.status === "open";
      const row = h("div", { class: "trow" + (t.status === "done" ? " done" : ""), draggable: view !== "done" ? "true" : null, dataset: { id: t.id } },
        view !== "done" ? h("span", { class: "grip", title: tt("tasks.12") }, icon("grip")) : null,
        h("span", { class: "pri p" + t.priority, style: { alignSelf: "stretch" } }),
        Check(t.status === "done", async (v) => { await send("PATCH", `/api/tasks/${t.id}`, { status: v ? "done" : "open" }); toast(v ? tt("goals.10") : tt("tasks.13")); reload(); }, tt("act.2")),
        h("div", { class: "t", onclick: () => edit(t) }, h("b", {}, t.title, t.priority === 1 ? h("span", { class: "pri-l p1", style: { marginInlineStart: "8px" } }, tt("tasks.3")) : t.priority === 3 ? h("span", { class: "pri-l p3", style: { marginInlineStart: "8px" } }, tt("tasks.4")) : null), t.notes ? h("small", { class: "faint trunc" }, t.notes) : null),
        t.goal_id ? h("span", { class: "badge accent trunc", style: { maxWidth: "130px" } }, goals.find((g) => g.id === t.goal_id)?.title || tt("tasks.14")) : null,
        t.due_at ? h("span", { class: "chip due num" + (late ? " late" : "") }, icon(late ? "alert" : "clock"), (late ? tt("tasks.15") : "") + `${labelOf(dayOf(t))} · ${timeOf(t.due_at)}`) : null);
      row.addEventListener("dragstart", () => { drag = row; row.classList.add("dragging"); });
      row.addEventListener("dragend", async () => { row.classList.remove("dragging"); drag = null; await send("POST", "/api/tasks/reorder", { ids: [...listHost.querySelectorAll(".trow")].map((r) => Number(r.dataset.id)) }); });
      row.addEventListener("dragover", (e) => { e.preventDefault(); if (drag && drag !== row) { const r = row.getBoundingClientRect(); listHost.insertBefore(drag, e.clientY < r.top + r.height / 2 ? row : row.nextSibling); } });
      listHost.append(row);
    });
  }
  function edit(t) {
    const title = Input({ value: t.title }), notes = Textarea({ value: t.notes || "" });
    let pri = t.priority, goal = t.goal_id || "";
    const due = datePicker({ value: t.due_at ? dayOf(t) + " " + timeOf(t.due_at).replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d)) : "", onpick: () => {} });
    const s = Sheet({ title: tt("tasks.16"), body: h("div", { class: "col" }, Field(tt("goals.13"), title), Field(tt("tasks.17"), notes), h("div", { class: "row wrap" }, Field(tt("tasks.18"), Segmented([[1, tt("tasks.3")], [2, tt("settings.24")], [3, tt("tasks.4")]], pri, (v) => (pri = Number(v)))), Field(tt("jdate.20"), due)),
      goals.length ? Field(tt("tasks.19"), Select([["", "—"], ...goals.map((g) => [g.id, g.title])], goal, (v) => (goal = v))) : null),
      actions: [Button({ label: tt("automations.18"), variant: "danger", onclick: async () => { if (await confirmSheet({ title: tt("tasks.20"), text: t.title, confirm: tt("automations.18") })) { await send("DELETE", `/api/tasks/${t.id}`); s.close(); reload(); } } }),
        Button({ label: tt("automations.34"), variant: "primary", onclick: async () => { const r = await send("PATCH", `/api/tasks/${t.id}`, { title: title.value, notes: notes.value, priority: pri, due: due.value || null, goal_id: goal ? Number(goal) : undefined }); if (r.ok) { s.close(); toast(tt("content.26")); reload(); } else toast(await errOf(r), "bad"); } })] });
  }
  // quick add
  const quick = Input({ placeholder: tt("tasks.21"), "aria-label": tt("manager.28") });
  let qdue = datePicker({ placeholder: tt("jdate.20"), onpick: () => {} }), qpri = 2;
  const add = async () => { const v = quick.value.trim(); if (!v) return; const r = await send("POST", "/api/tasks", { title: v, due: qdue.value || undefined, priority: qpri }); if (r.ok) { quick.value = ""; qdue.value = ""; toast(tt("tasks.22")); reload(); } else toast(await errOf(r), "bad"); };
  quick.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
  root.append(h("div", { class: "page-h" }, h("div", {}, h("h2", {}, tt("main.2")), h("div", { class: "sub" }, tt("tasks.23")))),
    h("div", { class: "addbar" }, quick, qdue, Segmented([[1, tt("tasks.3")], [2, tt("settings.24")]], 2, (v) => (qpri = Number(v)), tt("tasks.18")), Button({ label: tt("content.31"), icon: "plus", variant: "primary", onclick: add })),
    h("div", { class: "toolbar" }, seg), listHost);
  listHost.append(Skeleton(4, true));
  await reload();
  if (ctx.q.new) quick.focus();
  return root;
}
