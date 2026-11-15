import { t as tt } from "/js/i18n.js";
import { h, Card, Button, Check, Badge, Dot, Empty, ErrorState, Skeleton, toast, Input, IconButton } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send } from "/js/api.js";
import { fa, num, ago, until, timeOf, dateOf, detail } from "/js/fmt.js";
import { sparkline, bars, ring, meter, levelKind } from "/js/charts.js";
import { store } from "/js/store.js";

const link = (href, kids, cls = "", label = "") => h("a", Object.assign({ href, class: cls }, /\bicon\b/.test(cls) ? { "aria-label": label || tt("today.1"), title: label || tt("today.1") } : {}), kids);

export async function render(ctx) {
  const root = h("div");
  const grid = h("div", { class: "grid" }, [1, 2, 3, 4].map(() => h("div", { class: "card" }, Skeleton(4))));
  root.append(grid);
  const load = async () => {
    const d = await jget("/api/dashboard");
    if (!d) { grid.replaceChildren(ErrorState(load)); return; }
    paint(d);
  };
  const paint = (d) => {
    const g = d.greeting, n = d.now;
    const pills = [];
    if (n.next_reminder) pills.push(link("#/tasks", [icon("clock"), h("span", {}, tt("today.2")), h("b", {}, n.next_reminder.text), h("span", { class: "faint" }, until(n.next_reminder.fire_at))], "pill"));
    if (n.pending_approvals) pills.push(link("#/approvals", [icon("shield"), h("b", { class: "num" }, fa(n.pending_approvals)), tt("today.3")], "pill warn"));
    if (n.open_alerts) pills.push(link("#/monitor", [icon("alert"), h("b", { class: "num" }, fa(n.open_alerts)), tt("monitor.23")], "pill bad"));
    if (n.digest_today) pills.push(link("#/news", [icon("news"), tt("today.4")], "pill accent"));
    if (n.unread) pills.push(h("span", { class: "pill" }, icon("bell"), h("b", { class: "num" }, fa(n.unread)), tt("today.5")));
    if (!pills.length) pills.push(h("span", { class: "pill" }, icon("check"), tt("today.6")));
    const cards = { tasks: tasksCard, systems: systemsCard, business: businessCard, goals: goalsCard, health: healthCard, news: newsCard, report: reportCard, brain: brainCard };
    const order = d.cards.length ? d.cards : Object.keys(cards);
    root.replaceChildren(
      h("div", { class: "hello" }, h("h2", {}, g.line), h("p", { class: "num" }, `${g.date_fa} — ${g.time}`)),
      h("div", { class: "strip" }, pills),
      setupCard(d.setup),
      h("div", { class: "grid" }, order.map((k) => cards[k] && cards[k](d, load)).filter(Boolean)));
  };
  await load();
  ctx.every(60000, load);
  return root;
}

// First-run guidance: what is not configured yet, why it matters, and the exact place to fix it. Disappears when everything is done.
function setupCard(st) {
  if (!st || !st.pending) return null;
  const todo = st.items.filter((i) => !i.done);
  return h("section", { class: "card setupcard" }, h("header", {}, h("h3", {}, icon("spark"), tt("today.7")), h("div", { class: "grow" }), Badge(tt("today.8", { p0: fa(todo.length) }), st.pending_required ? "warn" : "")),
    h("div", { class: "list" }, todo.map((i) => h("div", { class: "li col", style: { alignItems: "stretch", gap: "6px" } },
      h("div", { class: "row" }, h("b", {}, i.title), h("div", { class: "grow" }), Badge(i.required ? tt("today.9") : tt("today.10"), i.required ? "warn" : "")),
      h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, i.text), h("a", { class: "btn outline sm", href: i.link, style: { alignSelf: "flex-start" } }, i.action)))));
}

function tasksCard(d, reload) {
  const t = d.tasks; if (!t) return null;
  const quick = Input({ placeholder: tt("tasks.21"), "aria-label": tt("manager.28") });
  const add = async () => { const v = quick.value.trim(); if (!v) return; const r = await send("POST", "/api/tasks", { title: v }); if (r.ok) { quick.value = ""; reload(); } else toast(tt("settings.216"), "bad"); };
  quick.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
  const list = h("div", { class: "list" });
  t.items.slice(0, 6).forEach((x) => {
    const late = x.due_at && new Date(x.due_at) < new Date();
    list.append(h("div", { class: "li" }, h("span", { class: "pri p" + x.priority }), Check(false, async () => { await send("PATCH", `/api/tasks/${x.id}`, { status: "done" }); toast(tt("goals.10")); reload(); }, tt("act.2")),
      h("span", { class: "ttl grow trunc" }, x.title), x.priority === 1 ? h("span", { class: "pri-l p1" }, tt("tasks.3")) : null, x.due_at ? h("span", { class: "due num" + (late ? " late" : "") }, late ? tt("today.11") : timeOf(x.due_at)) : null));
  });
  if (!t.items.length) list.append(Empty({ icon: "tasks", title: tt("today.12"), text: tt("today.13") }));
  return h("section", { class: "card span2" }, h("header", {}, h("h3", {}, icon("tasks"), tt("today.14")), h("div", { class: "grow" }), Badge(tt("today.15", { p0: fa(t.today), p1: fa(t.done_today) }), "accent"), link("#/tasks", icon("chevron"), "btn ghost sm icon")), list, h("div", { class: "qa" }, quick, Button({ icon: "plus", variant: "primary", title: tt("content.31"), onclick: add })));
}

const avg = (a) => { const k = a.filter((x) => x != null); return k.length ? Math.round(k.reduce((x, y) => x + y, 0) / k.length) : 100; };

function systemsCard(d) {
  const s = d.systems; if (!s) return null;
  const bad = s.fail > 0;
  const tiles = h("div", { class: "tiles" },
    s.disk_pct != null ? h("div", { class: "tile" }, h("span", { class: "k" }, icon("disk"), tt("servers.9")), h("span", { class: "v num" }, fa(s.disk_pct) + tt("goals.7")), meter(s.disk_pct, levelKind(s.disk_pct, 75, 90))) : null,
    s.mem_free_mb != null ? h("div", { class: "tile" }, h("span", { class: "k" }, icon("cpu"), tt("today.16")), h("span", { class: "v num" }, num(s.mem_free_mb / 1024, 1)), h("small", {}, tt("today.17"))) : null,
    s.load1 != null ? h("div", { class: "tile" }, h("span", { class: "k" }, icon("monitor"), tt("today.18")), h("span", { class: "v num" }, fa(s.load1)), h("small", {}, tt("today.19"))) : null,
    h("div", { class: "tile" }, h("span", { class: "k" }, icon("check"), tt("settings.57")), h("span", { class: "v num" }, `${fa(s.ok)}/${fa(s.ok + s.fail + s.unknown)}`), h("small", {}, bad ? tt("today.20", { p0: fa(s.fail) }) : tt("monitor.1"))));
  const failing = s.checks.filter((c) => c.state === "fail");
  return h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("servers"), tt("today.21")), h("div", { class: "grow" }), Badge(bad ? tt("today.22") : tt("today.23"), bad ? "bad" : "ok"), link("#/monitor", icon("chevron"), "btn ghost sm icon")),
    tiles,
    h("div", {}, h("div", { class: "row between" }, h("span", { class: "chart-title" }, tt("today.24")), h("b", { class: "num" }, fa(avg(s.spark)) + tt("goals.7"))), sparkline(s.spark, { w: 300, h: 40, label: tt("today.25") })),
    failing.length ? h("div", { class: "col" }, failing.map((c) => h("div", { class: "row" }, Dot("bad"), h("b", {}, c.name), h("span", { class: "faint trunc" }, detail(c.detail))))) : s.containers ? h("div", { class: "kv" }, h("span", {}, tt("servers.14")), h("b", {}, s.containers)) : null);
}

function businessCard(d) {
  const b = d.business; if (!b) return null;
  const last = b.last;
  return h("section", { class: "card span2" }, h("header", {}, h("h3", {}, icon("cart"), tt("today.26")), h("div", { class: "grow" }), Badge(tt("today.27", { p0: fa(b.week_total) }), "accent")),
    h("div", { class: "row wrap", style: { alignItems: "flex-end", gap: "var(--s6)" } },
      h("div", {}, h("div", { class: "chart-title" }, tt("today.28")), h("div", { class: "big num" }, fa(b.today))),
      h("div", { class: "grow", style: { minWidth: "220px" } }, h("div", { class: "chart-title" }, tt("today.29")), bars(b.week.map((x) => ({ value: x.count, label: x.label, title: tt("today.30", { p0: fa(x.count) }) })), { h: 96, label: tt("today.29") }))),
    last ? h("div", { class: "kv" }, h("span", {}, icon("cart"), tt("today.31")), h("b", { class: "num" }, `${last.customer || "—"} · ${fa(last.total || "")} · ${ago(b.last_ts)}`)) : null);
}

function goalsCard(d) {
  if (!d.goals) return null;
  return h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("goals"), tt("main.4")), h("div", { class: "grow" }), link("#/goals", icon("chevron"), "btn ghost sm icon")),
    d.goals.length ? h("div", { class: "rings" }, d.goals.map((g) => h("div", { class: "ringitem" }, h("div", { class: "rw" }, ring(g.progress, { size: 72, stroke: 7, label: g.title }), h("b", { class: "num" }, fa(g.progress) + tt("goals.7"))), h("small", {}, g.title)))) : Empty({ icon: "goals", title: tt("today.32"), text: tt("today.33") }));
}

function healthCard(d, reload) {
  const x = d.health; if (!x) return null;
  const tr = (ic, k, v, sub, extra) => h("div", { class: "tile" }, h("span", { class: "k" }, icon(ic), k), h("span", { class: "v num" }, v), h("small", {}, sub), extra || null);
  const plus = IconButton({ icon: "plus", title: tt("today.34"), variant: "outline", size: "sm", onclick: async () => { await send("POST", "/api/wellness/log", { kind: "water", value: { glasses: 1 } }); reload(); } });
  return h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("health"), tt("today.35")), h("div", { class: "grow" }), link("#/health", icon("chevron"), "btn ghost sm icon")),
    h("div", { class: "tiles" }, tr("drop", tt("health.6"), `${fa(x.water)}/${fa(x.water_target)}`, tt("today.36"), plus), tr("bed", tt("health.9"), x.sleep_hours != null ? fa(x.sleep_hours) : "—", tt("health.10")), tr("flame", tt("health.13"), fa(Math.round(x.workout_minutes)), tt("health.17")), tr("utensils", tt("health.18"), fa(Math.round(x.kcal)), x.kcal_target ? tt("today.37", { p0: fa(x.kcal_target) }) : tt("health.18"))),
    x.plan ? h("div", { class: "kv" }, h("span", {}, tt("today.38")), h("b", {}, x.plan)) : null);
}

function newsCard(d) {
  const n = d.news;
  return h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("news"), tt("today.39")), h("div", { class: "grow" }), link("#/news", icon("chevron"), "btn ghost sm icon")),
    n ? h("div", {}, n.lines.slice(0, 4).map((l, i) => h("div", { class: "hl" }, h("span", { class: "n num" }, fa(i + 1)), h("span", {}, l)))) : Empty({ icon: "news", title: tt("today.40"), text: tt("today.41") }));
}

function reportCard(d) {
  const r = d.report; if (d.report === undefined) return null;
  const kinds = { morning: tt("reports.1"), night: tt("reports.2"), weekly: tt("reports.3") };
  return h("section", { class: "card" }, h("header", {}, h("h3", {}, icon("reports"), r ? kinds[r.kind] : tt("main.11")), h("div", { class: "grow" }), r ? Badge(ago(r.created_at)) : null),
    r ? h("p", { class: "muted clamp" }, r.excerpt) : Empty({ icon: "reports", title: tt("reports.4") }),
    r ? link("#/reports/" + r.id, tt("today.42"), "btn outline sm") : null);
}

function brainCard(d) {
  const b = d.brain; const pct = Math.round((100 * b.day_used) / b.day_limit);
  return h("section", { class: "card wide" }, h("header", {}, h("h3", {}, icon("spark"), tt("today.43")), h("div", { class: "grow" }), Badge(tt("today.44", { p0: fa(b.hour_used), p1: fa(b.hour_limit) }))),
    h("div", { class: "brainrow" },
      h("div", { class: "col" }, h("div", { class: "chart-title" }, tt("today.45")), h("div", { class: "chart-val num" }, tt("today.46", { p0: fa(b.day_used), p1: fa(b.day_limit) })), meter(pct, levelKind(pct, 60, 85)), h("small", { class: "faint" }, tt("today.47"))),
      h("div", {}, h("div", { class: "chart-title" }, tt("today.48")), bars(b.week.map((v) => ({ value: v })), { h: 56, label: tt("today.49") }))));
}
