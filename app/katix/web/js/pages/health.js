import { t as tt } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Segmented, toast, Badge } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { fa, num } from "/js/fmt.js";
import { bars, meter, ring, levelKind } from "/js/charts.js";
import { labelOf } from "/js/jdate.js";

export async function render(ctx) {
  const root = h("div");
  const load = async () => {
    const [t, w] = await Promise.all([jget("/api/wellness/today"), jget("/api/wellness/week")]);
    if (!t) { root.replaceChildren(Empty({ icon: "alert", title: tt("health.1") })); return; }
    paint(t, w || []);
  };
  const log = (kind, fields, title) => () => {
    const ins = fields.map(([k, label, numeric]) => [k, numeric, Input({ placeholder: label, inputmode: numeric ? "decimal" : "text", "aria-label": label })]);
    const s = Sheet({ title, body: h("div", { class: "col" }, ins.map(([, , i]) => i)), actions: [Button({ label: tt("health.2"), variant: "primary", onclick: async () => {
      const value = {}; ins.forEach(([k, n, i]) => { if (i.value.trim()) value[k] = n ? Number(i.value.replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))) : i.value.trim(); });
      const r = await send("POST", "/api/wellness/log", { kind, value }); if (r.ok) { s.close(); toast(tt("act.3")); load(); } else toast(await errOf(r), "bad"); } })] });
  };
  function paint(t, week) {
    const s = t.summary;
    const tracker = (ic, k, big, sub, meterPct, actions) => h("div", { class: "card" }, h("div", { class: "row" }, h("span", { class: "badge accent", style: { height: "32px", width: "32px", justifyContent: "center", borderRadius: "10px" } }, icon(ic)), h("span", { class: "muted", style: { fontWeight: 600 } }, k), h("div", { class: "grow" }), actions || null),
      h("div", { class: "big num" }, big), meterPct != null ? meter(Math.min(100, meterPct), levelKind(100 - meterPct, 50, 80)) : null, h("small", { class: "faint" }, sub));
    const streak = (() => { let n = 0; for (const d of week.slice().reverse()) { if (d.workout_minutes > 0) n++; else break; } return n; })();
    const wlabels = week.map((d) => labelOf(d.day).split(" ")[0]);
    root.replaceChildren(
      h("div", { class: "page-h" }, h("div", {}, h("h2", {}, tt("main.5")), h("div", { class: "sub" }, s.plan ? tt("health.3", { plan: s.plan }) : tt("health.4"))), h("div", { class: "grow" }), streak ? Badge(tt("health.5", { p0: fa(streak) }), "ok") : null),
      h("div", { class: "grid trackers" },
        tracker("drop", tt("health.6"), `${fa(s.water)}/${fa(s.water_target)}`, tt("health.7"), (100 * s.water) / s.water_target, IconButton({ icon: "plus", variant: "outline", size: "sm", title: tt("health.8"), onclick: async () => { await send("POST", "/api/wellness/log", { kind: "water", value: { glasses: 1 } }); load(); } })),
        tracker("bed", tt("health.9"), s.sleep_hours != null ? fa(s.sleep_hours) : "—", tt("health.10"), s.sleep_hours != null ? (100 * s.sleep_hours) / 8 : null, IconButton({ icon: "plus", variant: "outline", size: "sm", title: tt("health.11"), onclick: log("sleep", [["hours", tt("health.12"), true]], tt("health.11")) })),
        tracker("flame", tt("health.13"), fa(Math.round(s.workout_minutes)), tt("health.14"), null, IconButton({ icon: "plus", variant: "outline", size: "sm", title: tt("health.15"), onclick: log("workout", [["name", tt("health.16")], ["minutes", tt("health.17"), true]], tt("health.15")) })),
        tracker("utensils", tt("health.18"), fa(Math.round(s.kcal)), s.kcal_target ? tt("health.19", { p0: fa(s.kcal_target), p1: fa(Math.round(s.protein)) }) : tt("health.20"), s.kcal_target ? (100 * s.kcal) / s.kcal_target : null, IconButton({ icon: "plus", variant: "outline", size: "sm", title: tt("health.21"), onclick: log("meal", [["name", tt("health.22")], ["kcal", tt("health.23"), true], ["protein", tt("health.24"), true]], tt("health.25")) }))),
      h("div", { class: "grid", style: { marginTop: "var(--s4)" } },
        Card({ title: tt("health.26"), icon: "flame" }, h("div", { class: "big num" }, fa(Math.round(week.reduce((a, d) => a + d.workout_minutes, 0)))), bars(week.map((d, i) => ({ value: d.workout_minutes, label: wlabels[i], title: tt("health.27", { p0: fa(d.workout_minutes) }) })), { h: 90, label: tt("health.28") })),
        Card({ title: tt("health.29"), icon: "drop" }, h("div", { class: "big num" }, fa(num(week.reduce((a, d) => a + d.water, 0) / 7, 1))), h("small", { class: "faint", style: { marginTop: "-8px" } }, tt("health.30")), bars(week.map((d, i) => ({ value: d.water, label: wlabels[i], title: tt("health.31", { p0: fa(d.water) }) })), { h: 90, label: tt("health.32") })),
        Card({ title: tt("health.33"), icon: "bed" }, h("div", { class: "big num" }, fa(num(week.filter((d) => d.sleep_hours).reduce((a, d) => a + d.sleep_hours, 0) / Math.max(1, week.filter((d) => d.sleep_hours).length), 1))), h("small", { class: "faint", style: { marginTop: "-8px" } }, tt("health.34")), bars(week.map((d, i) => ({ value: d.sleep_hours || 0, label: wlabels[i], title: d.sleep_hours ? tt("health.35", { p0: fa(d.sleep_hours) }) : tt("health.36") })), { h: 90, label: tt("health.37") }))),
      Card({ title: tt("health.38"), icon: "utensils", cls: "" }, t.entries.filter((e) => e.kind === "meal").length ? h("div", { class: "list" }, t.entries.filter((e) => e.kind === "meal").map((e) => h("div", { class: "li" }, h("span", { class: "grow" }, e.value.name), e.value.kcal ? h("span", { class: "badge num" }, fa(e.value.kcal) + tt("health.39")) : null, e.value.protein ? h("span", { class: "badge ok num" }, fa(e.value.protein) + tt("health.40")) : null))) : Empty({ icon: "utensils", title: tt("health.41"), text: tt("health.42") })));
    root.lastChild.classList.add("mt");
  }
  root.append(Skeleton(5, true));
  await load();
  return root;
}
