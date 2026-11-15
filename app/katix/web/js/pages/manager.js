import { t as tt } from "/js/i18n.js";
import { h, Card, Button, Empty, Skeleton, Badge, toast, totpDialog, Tabs, Textarea, Input, Field, Select, Segmented, confirmSheet, markdown } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { hostAssertion } from "/js/strong.js";
import { jget, send, errOf } from "/js/api.js";
import { fa, dateOf } from "/js/fmt.js";

// REQ-004 Manager. Everything here talks to /api/manager (a proxy); authority lives in the host service, which verifies the step-up code itself.
const ST = { queued: [tt("manager.1"), ""], planning: [tt("manager.2"), "warn"], working: [tt("manager.3"), "warn"], waiting: [tt("manager.4"), "bad"], done: [tt("act.2"), "ok"], failed: [tt("act.11"), "bad"], stopped: [tt("manager.5"), ""] };
const FIN = ["done", "failed", "stopped"];
const when = (t) => (t ? dateOf(new Date(t * 1000).toISOString(), { hour: "2-digit", minute: "2-digit", day: "numeric", month: "short" }) : "");
const SCOPE_FA = { full: tt("manager.6"), propose: tt("manager.7"), read: tt("manager.8") };

async function stepup() {
  const asr = await hostAssertion("manager", { kind: "stepup" });
  if (asr) { const r0 = await send("POST", "/api/manager/stepup", { assertion: asr }); if (r0.ok) return true; }
  const c = await totpDialog(tt("manager.9"), tt("manager.10"), "manager");
  if (!c) return false;
  const r = await send("POST", "/api/manager/stepup", { code: c });
  if (!r.ok) { toast(await errOf(r), "bad"); return false; }
  return true;
}
// Run a mutating call; if the service says step-up is needed, ask once and retry.
async function mut(method, path, body) {
  let r = await send(method, path, body);
  if (r.status === 403) {
    const j = await r.clone().json().catch(() => ({}));
    if (j.detail && j.detail.error === "stepup_required") { if (!(await stepup())) return null; r = await send(method, path, body); }
  }
  if (!r.ok) { toast(await errOf(r), "bad"); return null; }
  return r.json().catch(() => ({}));
}

export async function render(ctx) {
  const root = h("div", { class: "mgr" });
  let tab = "jobs", openJob = null;
  root.append(Skeleton(4, true));

  async function shell() {
    const st = await jget("/api/manager/status", null);
    if (!st || !st.available) { root.replaceChildren(h("div", { class: "card" }, Empty({ icon: "alert", title: tt("manager.11"), text: tt("manager.12") }))); return; }
    const pend = (await jget("/api/manager/approvals", { approvals: [] })).approvals;
    const body = h("div");
    const bar = h("div", { class: "row mgr-bar" }, st.panic ? Badge(tt("manager.13"), "bad") : st.stepup_active ? Badge(tt("manager.14") + fa(Math.ceil(st.stepup_expires_in / 60)) + tt("manager.15"), "ok") : Badge(tt("manager.16"), "warn"),
      h("div", { class: "grow" }), !st.stepup_active && !st.panic ? Button({ label: tt("manager.17"), icon: "lock", size: "sm", onclick: async () => { if (await stepup()) shell(); } }) : null,
      st.panic ? Button({ label: tt("manager.18"), size: "sm", onclick: async () => { const asr = await hostAssertion("manager", { kind: "release" }); let c = ""; if (!asr) { c = await totpDialog(tt("manager.19"), "", "manager"); if (!c) return; } const r = await send("POST", "/api/manager/release", asr ? { assertion: asr } : { code: c }); r.ok ? (toast(tt("manager.20")), shell()) : toast(await errOf(r), "bad"); } }) : null);
    root.replaceChildren(h("div", { class: "page-h" }, h("div", {}, h("h2", {}, tt("main.12")), h("div", { class: "sub" }, tt("manager.21"))), h("div", { class: "grow" }), pend.length ? Badge(tt("manager.22", { p0: fa(pend.length) }), "bad") : null),
      bar, Tabs([["jobs", tt("nav.1")], ["wait", tt("manager.4") + (pend.length ? ` (${fa(pend.length)})` : "")], ["projects", tt("manager.23")], ["rules", tt("manager.24")]], tab, (v) => { tab = v; openJob = null; draw(); }), h("div", { style: { height: "var(--s4)" } }), body);
    async function draw() {
      body.replaceChildren(Skeleton(3));
      if (tab === "jobs") body.replaceChildren(...(openJob ? [await jobView(openJob)] : await jobsList()));
      else if (tab === "wait") body.replaceChildren(...(await waiting()));
      else if (tab === "projects") body.replaceChildren(...(await projects()));
      else body.replaceChildren(...(await rules(st)));
    }
    shell.draw = draw;
    await draw();
  }

  async function jobsList() {
    const ta = Textarea({ rows: 3, placeholder: tt("manager.25"), style: { width: "100%" } });
    const go = Button({ label: tt("manager.26"), icon: "send", variant: "primary", onclick: async () => {
      if (!ta.value.trim()) return;
      const r = await mut("POST", "/api/manager/jobs", { prompt: ta.value.trim() });
      if (r) { toast(tt("manager.27")); openJob = r.id; shell.draw(); }
    } });
    const { jobs } = await jget("/api/manager/jobs", { jobs: [] });
    return [Card({ title: tt("manager.28"), icon: "spark", desc: tt("manager.29") }, ta, h("div", { class: "row", style: { justifyContent: "flex-end", marginTop: "var(--s3)" } }, go)),
      h("div", { style: { height: "var(--s4)" } }),
      jobs.length ? h("div", { class: "list card" }, jobs.map((j) => h("button", { class: "li jobrow", onclick: () => { openJob = j.id; shell.draw(); } },
        h("span", { class: "grow trunc jt", dir: "auto" }, j.title), h("span", { class: "jm" }, h("span", { class: "badge " + (ST[j.status]?.[1] || "") }, ST[j.status]?.[0] || j.status), h("small", { class: "faint" }, when(j.created_at))))))
        : h("div", { class: "card" }, Empty({ icon: "spark", title: tt("manager.30"), text: tt("manager.31") }))];
  }

  async function jobView(id) {
    const wrap = h("div", { class: "col" });
    let after = 0;
    const log = h("div", { class: "mgr-log" });
    const head = h("div", { class: "card" });
    const steerIn = Input({ placeholder: tt("manager.32") });
    async function refresh() {
      const j = await jget(`/api/manager/jobs/${id}`, null);
      if (!j) return;
      head.replaceChildren(h("div", { class: "row" }, h("button", { class: "btn ghost sm", onclick: () => { openJob = null; shell.draw(); } }, icon("back") || "←", tt("manager.33")), h("div", { class: "grow" }), h("span", { class: "badge " + (ST[j.status]?.[1] || "") }, ST[j.status]?.[0] || j.status)),
        h("h3", {}, j.title), h("small", { class: "faint" }, `${when(j.created_at)}${j.usage && j.usage !== "{}" ? tt("manager.34") + fa(JSON.parse(j.usage).turns || "") + tt("manager.35") : ""}`),
        FIN.includes(j.status) ? null : h("div", { class: "row", style: { marginTop: "var(--s3)" } }, steerIn, Button({ label: tt("chat.34"), size: "sm", onclick: async () => { if (steerIn.value.trim() && await mut("POST", `/api/manager/jobs/${id}/steer`, { text: steerIn.value })) { steerIn.value = ""; refresh(); } } }),
          Button({ label: tt("manager.36"), variant: "danger", size: "sm", icon: "stop", onclick: async () => { await send("POST", `/api/manager/jobs/${id}/stop`); toast(tt("manager.37")); refresh(); } })),
        j.report ? h("div", { class: "mgr-report" }, h("h4", {}, tt("manager.38")), markdown(j.report)) : null, j.error ? h("div", { class: "badge bad" }, j.error) : null);
      const { events } = await jget(`/api/manager/jobs/${id}/events?after=${after}`, { events: [] });
      for (const e of events) { after = e.id; log.append(evRow(e)); }
      if (events.length && !document.activeElement?.matches?.("input,textarea")) log.scrollTop = log.scrollHeight;     // scroll only the log box, never the page, never while typing
    }
    wrap.append(head, h("details", { class: "card", open: true }, h("summary", {}, tt("manager.39")), log));
    await refresh();
    ctx.every(2500, () => (openJob === id ? refresh() : null));
    return wrap;
  }
  const evRow = (e) => {
    const d = e.data || {};
    if (e.kind === "text") return h("p", {}, d.text);
    if (e.kind === "tool") return h("div", { class: "mgr-tool" + (d.allowed === false ? " denied" : "") }, h("small", { class: "faint" }, d.tool + (d.allowed === false ? tt("manager.40") : "")), h("pre", { class: "ltr cmd" }, typeof d.input === "string" ? d.input : JSON.stringify(d.input)), d.message ? h("small", { class: "muted ltr" }, d.message) : null);
    if (e.kind === "tool_result") return h("pre", { class: "ltr cmd muted" }, d.text || "");
    if (e.kind === "approval_needed") return h("div", { class: "badge warn" }, tt("manager.41") + (d.plan || "").slice(0, 120));
    if (e.kind === "rate_limited") return h("div", { class: "badge" }, tt("manager.42", { p0: fa(d.wait_s) }));
    if (e.kind === "steer") return h("div", { class: "badge" }, tt("manager.43") + d.text);
    return h("small", { class: "faint" }, e.kind);
  };

  async function waiting() {
    const { approvals } = await jget("/api/manager/approvals", { approvals: [] });
    if (!approvals.length) return [h("div", { class: "card" }, Empty({ icon: "shield", title: tt("manager.44"), text: tt("manager.45") }))];
    return [h("div", { class: "grid" }, approvals.map((a) => h("section", { class: "card apcard2" },
      h("header", {}, h("h3", {}, icon("shield"), a.kind === "guard_edit" ? tt("manager.46") : tt("chat.29")), h("div", { class: "grow" }), Badge(tt("manager.4"), "warn")),
      h("div", { class: "chart-title" }, tt("manager.47")), h("pre", { class: "ltr cmd" }, a.plan),
      a.risk ? h("div", { class: "muted" }, tt("manager.48") + a.risk) : null, a.rollback ? h("div", { class: "muted" }, tt("manager.49") + a.rollback) : null,
      h("div", { class: "row", style: { justifyContent: "flex-end" } },
        Button({ label: tt("approvals.23"), variant: "ghost", onclick: async () => { if (await mut("POST", `/api/manager/approvals/${a.id}/reject`, {})) { toast(tt("approvals.3")); shell(); } } }),
        Button({ label: tt("chat.27"), icon: "check", variant: "primary", onclick: async () => {
          if (a.kind === "guard_edit" && !(await confirmSheet({ title: tt("manager.50"), text: tt("manager.51"), confirm: tt("manager.52") }))) return;
          if (await mut("POST", `/api/manager/approvals/${a.id}/approve`, { confirm_critical: a.kind === "guard_edit" })) { toast(tt("manager.53")); shell(); } } }))))) ];
  }

  async function projects() {
    const { projects: ps } = await jget("/api/manager/projects", { projects: [] });
    const name = Input({ placeholder: tt("manager.54") }), goal = Input({ placeholder: tt("manager.55") });
    return [Card({ title: tt("manager.56"), icon: "goals", desc: tt("manager.57") },
      h("div", { class: "col" }, name, goal, Button({ label: tt("content.31"), icon: "plus", onclick: async () => { if (name.value.trim() && await mut("POST", "/api/manager/projects", { name: name.value.trim(), goal: goal.value, scope: "propose" })) { toast(tt("manager.58")); shell.draw(); } } }))),
      h("div", { style: { height: "var(--s4)" } }),
      ps.length ? h("div", { class: "grid" }, ps.map((p) => Card({ title: p.name, icon: "goals" }, h("div", { class: "muted" }, p.goal || "—"), h("div", { class: "row" }, Badge(SCOPE_FA[p.scope] || p.scope, p.scope === "full" ? "warn" : ""), Badge(p.status)),
        p.last_report ? h("small", { class: "faint" }, p.last_report.slice(0, 160)) : null, p.next_step ? h("small", { class: "muted" }, tt("manager.59") + p.next_step) : null,
        h("div", { class: "row", style: { justifyContent: "flex-end" } }, Button({ label: tt("automations.18"), variant: "ghost", size: "sm", onclick: async () => { if (await mut("DELETE", `/api/manager/projects/${p.id}`)) shell.draw(); } }))))) : h("div", { class: "card" }, Empty({ icon: "goals", title: tt("manager.60") }))];
  }

  async function rules(st) {
    const pol = st.policy, au = await jget("/api/manager/audit?n=40", null), cl = (await jget("/api/system/changelog", { entries: [] })).entries;
    const row = (k, v) => h("div", { class: "li" }, h("span", { class: "grow" }, k), h("b", {}, v));
    const changeScope = (key, label) => Select([["full", tt("manager.6")], ["propose", tt("manager.7")]], pol[key], async (v) => {
      const changes = { [key]: v }; const asr = await hostAssertion("manager", { kind: "policy", changes }); let c = "";
      if (!asr) { c = await totpDialog(tt("manager.61"), "", "manager"); if (!c) return shell.draw(); }
      const r = await mut("PUT", "/api/manager/policy", asr ? { assertion: asr, changes } : { code: c, changes }); r ? (toast(tt("content.26")), shell()) : shell.draw(); });
    return [Card({ title: tt("manager.62"), icon: "shield", desc: tt("manager.63") },
      h("div", { class: "list" }, h("div", { class: "li" }, h("span", { class: "grow" }, tt("manager.64")), changeScope("scope_katix")), h("div", { class: "li" }, h("span", { class: "grow" }, tt("manager.65")), changeScope("scope_new_projects")),
        row(tt("manager.66"), tt("manager.67")), row(tt("manager.68"), fa(pol.stepup_minutes) + tt("manager.15")), row(tt("manager.69"), fa(pol.max_concurrent_jobs)), row(tt("manager.70"), fa(pol.day_budget_jobs)), row(tt("manager.71"), pol.telegram_control ? tt("manager.72") : tt("manager.73")))),
      h("div", { style: { height: "var(--s4)" } }),
      Card({ title: tt("manager.74"), icon: "lock", desc: tt("manager.75") }, h("ul", { class: "muted" }, [tt("manager.76"), tt("manager.77"), tt("manager.78"), "force-push", tt("manager.79"), tt("manager.80"), tt("manager.81")].map((t) => h("li", {}, t)))),
      h("div", { style: { height: "var(--s4)" } }),
      Card({ title: tt("manager.82"), icon: "refresh", desc: tt("manager.83") }, cl.length ? h("div", { class: "list" }, cl.map((e) => h("div", { class: "li col" }, h("b", {}, e.date + " · " + e.tag), h("ul", { class: "muted" }, e.items.map((t) => h("li", {}, t)))))) : Empty({ icon: "history", title: tt("manager.84") })),
      h("div", { style: { height: "var(--s4)" } }),
      Card({ title: tt("manager.85"), icon: "history", desc: au ? (au.chain_ok ? tt("approvals.16") : tt("approvals.17")) : "" }, au ? h("div", { class: "list" }, au.entries.slice().reverse().map((e) => h("div", { class: "li" }, h("b", { style: { minWidth: "100px" } }, e.event), h("span", { class: "muted grow ltr trunc" }, JSON.stringify(e.detail)), h("small", { class: "faint" }, when(e.ts))))) : Empty({ icon: "alert", title: tt("faceid.8") }))];
  }

  await shell();
  ctx.every(8000, async () => { if (!openJob && tab !== "rules") { /* light refresh of the badge only */ } });
  return root;
}
