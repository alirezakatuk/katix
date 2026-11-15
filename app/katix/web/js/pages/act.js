import { t } from "/js/i18n.js";
import { h, Button, Empty, toast, Badge } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { send, jget, errOf } from "/js/api.js";

// One-tap action screens that notifications deep-link to (iOS has no notification buttons): #/act/reminder/5, #/act/alert/12
export async function render(ctx) {
  const [kind, idRaw] = ctx.params; const id = Number(idRaw);
  const wrap = (title, sub, ...btns) => h("div", { class: "col actpage" }, h("div", { class: "card" }, h("div", { class: "art" }, icon(kind === "alert" ? "alert" : "clock")), h("h2", {}, title), sub ? h("p", { class: "muted" }, sub) : null, h("div", { class: "col", style: { width: "100%" } }, btns)));
  if (kind === "reminder") {
    const r = await jget("/api/reminders/" + id);
    if (!r) return h("div", { class: "card" }, Empty({ icon: "clock", title: t("act.1"), action: Button({ label: t("jdate.25"), variant: "outline", onclick: () => { location.hash = "#/today"; } }) }));
    return wrap(r.text, r.fire_at_fa,
      Button({ label: t("act.2"), icon: "check", variant: "primary", size: "lg", onclick: () => { toast(t("act.3")); location.hash = "#/today"; } }),
      Button({ label: t("act.4"), icon: "clock", variant: "outline", size: "lg", onclick: async () => { const x = await send("POST", `/api/reminders/${id}/snooze`, { minutes: 60 }); toast(x.ok ? t("act.5") : await errOf(x), x.ok ? "ok" : "bad"); location.hash = "#/today"; } }),
      Button({ label: t("act.6"), variant: "outline", size: "lg", onclick: async () => { const x = await send("POST", `/api/reminders/${id}/snooze`, { minutes: 1440 }); toast(x.ok ? t("act.7") : await errOf(x), x.ok ? "ok" : "bad"); location.hash = "#/today"; } }));
  }
  if (kind === "alert") {
    const a = (await jget("/api/monitor/alerts", [])).find((x) => x.id === id);
    if (!a) return h("div", { class: "card" }, Empty({ icon: "check", title: t("act.8"), action: Button({ label: t("main.6"), variant: "outline", onclick: () => { location.hash = "#/monitor"; } }) }));
    return wrap(a.check_name, a.summary, a.resolved_at ? Badge(t("act.9"), "ok") : null,
      Button({ label: t("act.10"), icon: "check", variant: "primary", size: "lg", onclick: async () => { const x = await send("POST", `/api/monitor/alerts/${id}/ack`); toast(x.ok ? t("act.3") : t("act.11"), x.ok ? "ok" : "bad"); location.hash = "#/monitor"; } }),
      Button({ label: t("act.12"), icon: "monitor", variant: "outline", size: "lg", onclick: () => { location.hash = "#/monitor"; } }));
  }
  return h("div", { class: "card" }, Empty({ icon: "info", title: t("act.13") }));
}
