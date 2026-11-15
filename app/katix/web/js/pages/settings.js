import { t as tt, LANGS } from "/js/i18n.js";
import { h, Card, Button, IconButton, Empty, Skeleton, Sheet, Field, Input, Textarea, Select, Segmented, Switch, Chips, Swatches, Badge, toast, confirmSheet, totpDialog, withTotp, copyText, GuideCard, guideSheet, clear, Tabs, Dot } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { api, send, jget, errOf } from "/js/api.js";
import { loadCfg } from "/js/store.js";
import { applyTheme, ACCENTS } from "/js/theme.js";
import { ago, fa, num, bytes } from "/js/fmt.js";
import { pushState, enablePush, disablePush, platform } from "/js/push.js";
import { createCredential, supported as passkeySupported } from "/js/webauthn.js";
import { FaceIdSetup } from "/js/faceid.js";
import { EVENT_FA, ACTOR_FA, detailFa, deviceName } from "/js/labels.js";
import { setPasskeyFlag } from "/js/strong.js";

const GICON = { owner: "user", brain: "spark", modules: "box", reports: "reports", notify: "bell", telegram: "send", monitoring: "monitor", servers: "servers", news: "news", content: "content", health: "health", voice: "mic", ui: "sun", security: "lock", data: "data", system: "cpu" };
const SPECIAL = [["push", tt("settings.1"), "bell"], ["memory", tt("settings.2"), "brain"], ["prompts", tt("settings.3"), "clock"], ["proposals", tt("settings.4"), "spark"], ["account", tt("settings.5"), "user"], ["config", tt("settings.6"), "history"], ["sysinfo", tt("settings.7"), "disk"], ["voicesetup", tt("settings.8"), "mic"]];
const ENUM = { formal: tt("settings.9"), informal: tt("settings.10"), friendly: tt("settings.10"), brief: tt("settings.11"), jalali: tt("settings.12"), gregorian: tt("settings.13"), saturday: tt("settings.14"), sunday: tt("settings.15"), monday: tt("settings.16"), tuesday: tt("settings.17"), wednesday: tt("settings.18"), thursday: tt("settings.19"), friday: tt("settings.20"), fa: tt("settings.21"), en: "English", ui: tt("enum.ui"), auto: tt("settings.22"), short: tt("settings.23"), normal: tt("settings.24"), long: tt("settings.25"), light: tt("settings.26"), dark: tt("settings.27"), small: tt("settings.28"), large: tt("settings.29"), comfortable: tt("settings.30"), compact: tt("settings.31"), low: tt("settings.32"), medium: tt("settings.33"), high: tt("settings.34"), "": tt("settings.35"), haiku: tt("settings.36"), sonnet: "Sonnet", opus: tt("settings.37"), tiny: tt("settings.38"), base: tt("settings.39"), kg: tt("settings.40"), lb: tt("settings.41"), today: tt("jdate.25"), chat: tt("main.1"), tasks: tt("main.2"), notes: tt("main.3"), goals: tt("main.4"), health: tt("main.5"), monitor: tt("main.6"), servers: tt("main.7"), news: tt("main.9"), content: tt("main.10"), reports: tt("main.11"), automations: tt("labels.51"), settings: tt("main.15"), "fa_IR-gyro-medium": tt("settings.42") };
const KINDS = { reminder: tt("settings.43"), report: tt("nav.3"), alert: tt("settings.44"), approval: tt("chat.29"), order: tt("settings.45"), info: tt("settings.46") }, CHANNELS = { web: tt("settings.47"), telegram: tt("content.21") };
const SECTIONS = {
  owner: [[tt("settings.48"), ["owner.name", "owner.addressing", "owner.reply_language"]], [tt("settings.49"), ["owner.timezone", "owner.calendar", "owner.week_start"]], [tt("settings.50"), ["quiet.*"]]],
  brain: [[tt("settings.51"), ["brain.tone", "brain.standing_instructions"]], [tt("settings.52"), ["brain.model_*", "brain.effort", "brain.max_turns", "brain.timeout_s", "brain.context_messages"]], [tt("settings.53"), ["brain.hourly_limit", "brain.daily_limit"]], [tt("settings.54"), ["brain.tools_enabled"]], [tt("settings.55"), ["brain.claude_token"]]],
  reports: [[tt("settings.56"), ["reports.*_time", "reports.weekly_day", "reports.*_enabled", "reports.morning_max_late_h"]], [tt("main.10"), ["reports.sections", "reports.length"]]],
  monitoring: [[tt("settings.57"), ["monitoring.http_timeout_s", "monitoring.alert_*", "monitoring.result_retention_days"]], [tt("settings.58"), ["monitoring.orders_*"]], [tt("labels.51"), ["automations.*"]]],
  servers: [[tt("settings.59"), ["servers.log_*"]], [tt("settings.60"), ["servers.approval_expiry_min", "servers.disabled_actions", "servers.own_containers", "servers.risk_overrides", "servers.deploy_recipes"]]],
  news: [[tt("news.2"), ["news.fetch_*"]], [tt("settings.61"), ["news.digest_*"]], [tt("settings.62"), ["news.include_keywords", "news.mute_keywords"]], [tt("settings.63"), ["news.retention_days"]]],
  content: [[tt("settings.64"), ["content.brand_voice", "content.do_rules", "content.dont_rules"]], [tt("settings.65"), ["content.hashtag_sets", "content.templates"]], [tt("settings.66"), ["content.post_window_*", "content.max_draft_chars"]]],
  health: [[tt("settings.67"), ["health.goals", "health.training_plan", "health.track"]], [tt("settings.68"), ["health.meal_*", "health.water_target", "health.weight_unit"]], [tt("settings.69"), ["health.sleep_*", "health.reminders", "health.nightly_questions"]]],
  ui: [[tt("settings.70"), ["ui.language", "ui.theme", "ui.accent", "ui.font_size", "ui.density"]], [tt("settings.71"), ["ui.home", "ui.dashboard_cards"]]],
  security: [[tt("settings.72"), ["security.*"]]],
  data: [[tt("settings.73"), ["data.backup_*"]], [tt("settings.74"), ["data.*_retention_days"]]],
  voice: [[tt("settings.75"), ["voice.stt_*"]], [tt("settings.76"), ["voice.tts_voice", "voice.speed", "voice.autoplay"]], [tt("settings.77"), ["voice.max_seconds"]]],
  telegram: [[tt("settings.78"), ["telegram.bot_token", "telegram.owner_id"]], [tt("settings.79"), ["telegram.voice_replies"]]],
  notify: [[tt("settings.80"), ["notify.routing"]], [tt("settings.81"), ["notify.snooze_minutes", "notify.sound"]]],
  system: [[tt("settings.82"), ["system.panic"]], [tt("settings.83"), ["system.public_url"]]],
};
const match = (pat, key) => (pat.endsWith("*") ? key.startsWith(pat.slice(0, -1)) : pat.startsWith("*") ? key.endsWith(pat.slice(1)) : pat.includes("*") ? new RegExp("^" + pat.replace(/\*/g, ".*") + "$").test(key) : key === pat);
const hlText = (t, q) => { if (!q) return t; const i = t.indexOf(q); return i < 0 ? t : [t.slice(0, i), h("span", { class: "mark" }, q), t.slice(i + q.length)]; };

export async function render(ctx) {
  const schema = await jget("/api/settings/schema");
  if (!schema) return Empty({ icon: "alert", title: tt("settings.84") });
  const S = schema.settings, byKey = Object.fromEntries(S.map((s) => [s.key, s]));
  const draft = {}, orig = {};
  S.forEach((s) => (orig[s.key] = JSON.stringify(s.value)));
  const root = h("div", { class: "settings" }), nav = h("nav", { class: "snav card", "aria-label": tt("settings.85") }), pane = h("div", { class: "spane" });
  root.append(nav, pane);
  const bar = h("div", { class: "savebar hide" });
  document.body.append(bar); ctx.onCleanup(() => bar.remove());
  let cur = ctx.params[0] || (matchMedia("(min-width:900px)").matches ? schema.groups[0].id : ""), q = ctx.q.q || "";
  const go = (g) => { cur = g; q = ""; history.replaceState(null, "", "#/settings" + (g ? "/" + g : "")); draw(); };

  const search = Input({ type: "search", placeholder: tt("settings.86"), "aria-label": tt("chat.6"), value: q, oninput: (e) => { q = e.target.value.trim(); draw(); } });
  function drawNav() {
    nav.replaceChildren(h("div", { class: "snav-s" }, search), h("a", { href: "#/sections", class: "sectionslink" }, icon("menu"), h("span", {}, tt("settings.87"))), ...schema.groups.map((g) => h("a", { href: "#/settings/" + g.id, "aria-current": cur === g.id && !q ? "page" : null, onclick: (e) => { e.preventDefault(); go(g.id); } }, icon(GICON[g.id] || "settings"), h("span", {}, g.title), S.some((s) => s.group === g.id && s.key in draft) ? h("i", { class: "dirty" }) : null)),
      h("div", { class: "grp" }, tt("settings.88")), ...SPECIAL.map(([id, t, ic]) => h("a", { href: "#/settings/" + id, "aria-current": cur === id && !q ? "page" : null, onclick: (e) => { e.preventDefault(); go(id); } }, icon(ic), h("span", {}, t))));
  }
  function setVal(s, v) {
    if (JSON.stringify(v) === orig[s.key]) delete draft[s.key]; else draft[s.key] = v;
    if (s.key.startsWith("ui.")) applyTheme({ ...ui(), [s.key.slice(3)]: v });
    savebar();
  }
  const ui = () => Object.fromEntries(["theme", "accent", "font_size", "density"].map((k) => [k, k in draftUi() ? draftUi()[k] : byKey["ui." + k].value]));
  const draftUi = () => Object.fromEntries(Object.entries(draft).filter(([k]) => k.startsWith("ui.")).map(([k, v]) => [k.slice(3), v]));
  function savebar() {
    const n = Object.keys(draft).length;
    bar.classList.toggle("hide", !n);
    bar.replaceChildren(h("span", { class: "grow" }, h("b", { class: "num" }, fa(n)), tt("settings.89")), Button({ label: tt("settings.90"), variant: "ghost", onclick: () => { Object.keys(draft).forEach((k) => delete draft[k]); applyTheme(Object.fromEntries(["theme", "accent", "font_size", "density"].map((k) => [k, byKey["ui." + k].value]))); savebar(); draw(); } }), Button({ label: tt("settings.91"), icon: "check", variant: "primary", onclick: save }));
    drawNav();
  }
  async function save() {
    const keys = Object.keys(draft), exec = keys.some((k) => byKey[k].store === "executor"), sens = keys.some((k) => byKey[k].sens !== "normal");
    const body = { changes: { ...draft } };
    const r = sens ? await withTotp("PUT", "/api/settings", body, { exec }) : await send("PUT", "/api/settings", body);
    if (r.ok) { toast(tt("settings.92")); await loadCfg(); ctx.reload ? ctx.reload() : location.reload(); } else toast(await errOf(r), "bad");
  }

  // ----- controls
  function control(s) {
    const cur = () => (s.key in draft ? draft[s.key] : s.value), set = (v) => setVal(s, v);
    const T = s.type;
    if (T === "bool") return Switch(cur(), set, s.label);
    if (T === "enum") { const opts = s.key === "ui.language" ? LANGS : s.choices.map((c) => [c, ENUM[c] ?? c]); return opts.length <= 4 && opts.every(([, t]) => t.length < 14) ? Segmented(opts, cur(), set, s.label) : Select(opts, cur(), set, { "aria-label": s.label }); }
    if (T === "int") { const wrap = h("div", { class: "row" }); const num_ = Input({ type: "number", value: cur(), min: s.min, max: s.max, style: { width: "96px" }, "aria-label": s.label }); const slider = s.max - s.min <= 200 ? h("input", { type: "range", min: s.min, max: s.max, value: cur(), "aria-label": s.label }) : null;
      num_.addEventListener("input", () => { set(num_.value === "" ? "" : Number(num_.value)); if (slider) slider.value = num_.value; }); if (slider) slider.addEventListener("input", () => { num_.value = slider.value; set(Number(slider.value)); }); wrap.append(slider ? h("div", { class: "grow" }, slider) : null, num_); return wrap; }
    if (T === "time") return Input({ type: "time", value: cur(), style: { width: "120px" }, "aria-label": s.label, oninput: (e) => set(e.target.value) });
    if (T === "text") return Textarea({ value: cur() || "", rows: 4, "aria-label": s.label, oninput: (e) => set(e.target.value) });
    if (T === "multi") return Chips(s.choices.map((c) => [c, ENUM[c] ?? ({ water: tt("health.6"), sleep: tt("health.9"), meal: tt("health.22"), workout: tt("health.13"), mood: tt("settings.93"), weight: tt("settings.94") }[c] ?? c)]), cur(), set);
    if (T === "list" || T === "words") return listEditor(cur(), set, T === "words" ? tt("settings.95") : tt("settings.96"));
    if (s.key === "health.training_plan") {          // seven labelled rows instead of raw JSON
      const days = [["saturday", tt("settings.14")], ["sunday", tt("settings.15")], ["monday", tt("settings.16")], ["tuesday", tt("settings.17")], ["wednesday", tt("settings.18")], ["thursday", tt("settings.19")], ["friday", tt("settings.20")]];
      const plan = { ...(cur() || {}) };
      return h("div", { class: "col" }, days.map(([k, fa_]) => h("div", { class: "row" }, h("span", { style: { minWidth: "72px" } }, fa_), (() => { const i = Input({ value: plan[k] || "", placeholder: tt("settings.97"), "aria-label": fa_ }); i.addEventListener("input", () => { if (i.value.trim()) plan[k] = i.value.trim(); else delete plan[k]; set({ ...plan }); }); return i; })())));
    }
    if (T === "json" && s.default && typeof s.default === "object" && !Array.isArray(s.default) && ["health.reminders", "content.hashtag_sets", "servers.risk_overrides"].includes(s.key)) {
      // friendly "name -> value(s)" rows instead of raw JSON; list values are comma separated
      const isList = s.key !== "servers.risk_overrides";
      const map = { ...(cur() || {}) };
      const wrap = h("div", { class: "col" });
      const commit = () => set({ ...map });
      const draw = () => {
        wrap.replaceChildren(...Object.keys(map).map((k) => {
          const v = Input({ value: isList ? (map[k] || []).join(tt("labels.60")) : map[k], placeholder: isList ? tt("settings.98") : tt("settings.99"), "aria-label": k, dir: "auto" });
          v.addEventListener("input", () => { map[k] = isList ? v.value.split(/[,\u060c\n]/).map((x) => x.trim()).filter(Boolean) : v.value.trim(); commit(); });
          return h("div", { class: "row" }, h("b", { style: { minWidth: "84px" } }, k), h("div", { class: "grow" }, v), IconButton({ icon: "trash", title: tt("automations.18"), size: "sm", onclick: () => { delete map[k]; commit(); draw(); } }));
        }), (() => { const n = Input({ placeholder: isList ? tt("settings.100") : tt("settings.101"), "aria-label": tt("settings.102") }); const add = () => { const k = n.value.trim(); if (!k || k in map) return; map[k] = isList ? [] : "risky"; commit(); draw(); }; n.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); add(); } }); return h("div", { class: "row" }, h("div", { class: "grow" }, n), Button({ label: tt("content.31"), size: "sm", variant: "outline", onclick: add })); })());
      };
      draw();
      return wrap;
    }
    if (T === "json") { const t = Textarea({ rows: 6, dir: "ltr", class: "textarea ltr", "aria-label": s.label }); t.value = JSON.stringify(cur(), null, 2); t.addEventListener("input", () => { try { set(JSON.parse(t.value || "{}")); t.classList.remove("bad"); } catch { t.classList.add("bad"); } }); return t; }
    if (T === "matrix") { const m = JSON.parse(JSON.stringify(cur())); const tbl = h("table", { class: "matrix" }, h("tr", {}, h("th"), s.choices.map((c) => h("th", {}, CHANNELS[c] || c)))); Object.entries(KINDS).forEach(([k, lab]) => tbl.append(h("tr", {}, h("td", {}, lab), s.choices.map((c) => { const i = h("input", { type: "checkbox", "aria-label": `${lab} ← ${CHANNELS[c]}`, onchange: () => { m[k] = (m[k] || []).filter((x) => x !== c); if (i.checked) m[k].push(c); set(JSON.parse(JSON.stringify(m))); } }); i.checked = (m[k] || []).includes(c); return h("td", {}, i); })))); return tbl; }
    if (T === "secret") { const st = s.value || {}; const i = Input({ type: "password", autocomplete: "new-password", placeholder: tt("settings.103"), "aria-label": s.label, oninput: () => (i.value ? set(i.value) : setVal(s, undefined)) });
      const tests = { "telegram.bot_token": ["telegram", tt("settings.104")], "brain.claude_token": ["claude", tt("settings.105")] }[s.key];
      return h("div", { class: "col" }, h("div", { class: "row" }, st.set ? Badge(tt("settings.106", { last4: st.last4 }), "ok") : Badge(tt("settings.107"), "warn"), st.set ? h("small", { class: "faint" }, st.source === "env" ? tt("settings.108") : tt("settings.109")) : null), i,
        tests ? Button({ label: tests[1], icon: "refresh", variant: "outline", size: "sm", onclick: async () => { const r = await (await send("POST", "/api/settings/test/" + tests[0])).json(); if (r.guide) guideSheet(r.guide); else toast(r.message, r.ok ? "ok" : "bad"); } }) : null); }
    if (s.key === "ui.accent") return Swatches(ACCENTS, cur(), set);
    return Input({ value: cur() ?? "", "aria-label": s.label, dir: /url|id$|timezone/.test(s.key) ? "ltr" : null, oninput: (e) => set(e.target.value) });
  }
  function listEditor(initial, set, ph) {
    let items = [...(initial || [])]; const box = h("div", { class: "chips" }), inp = Input({ placeholder: ph, style: { maxWidth: "260px" } });
    const paint = () => box.replaceChildren(...items.map((x, i) => h("span", { class: "chip on" }, x, h("button", { type: "button", class: "chipx", "aria-label": tt("automations.18"), onclick: () => { items.splice(i, 1); set([...items]); paint(); } }, icon("x")))), inp);
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter" && inp.value.trim()) { e.preventDefault(); items.push(inp.value.trim()); set([...items]); paint(); inp.focus(); } });
    paint(); return box;
  }
  function row(s, qq = "") {
    const wide = ["text", "multi", "list", "words", "json", "matrix", "secret"].includes(s.type) || s.key === "ui.accent";
    const changed = s.key in draft || (s.changed && s.store !== "executor");
    const el = h("div", { class: "setrow" + (wide ? " wide" : "") }, h("div", { class: "stext" }, h("label", {}, changed ? h("i", { class: "dirty", title: tt("settings.110") }) : null, hlText(s.label, qq), s.sens !== "normal" ? h("span", { class: "lock", title: s.store === "executor" ? tt("settings.111") : tt("settings.112") }, icon("lock")) : null),
      s.help ? h("div", { class: "hint" }, s.help) : null, s.changed && s.store !== "executor" && s.type !== "secret" ? h("button", { class: "resetlink", type: "button", onclick: async () => { const r = await withTotp("POST", "/api/settings/reset", { key: s.key }); if (r.ok) { toast(tt("settings.113")); location.reload(); } } }, tt("settings.114")) : null), h("div", { class: "sctl" }, control(s)));
    return el;
  }
  function groupBody(g) {
    const items = S.filter((s) => s.group === g), used = new Set(), cards = [];
    if (g === "ui") cards.push(Card({ title: tt("settings.115"), cls: "setcard" }, h("div", { class: "textpreview" }, h("b", {}, tt("settings.116")), h("p", { class: "muted" }, tt("settings.117")))));
    for (const [title, pats] of SECTIONS[g] || []) { const m = items.filter((s) => pats.some((p) => match(p, s.key)) && !used.has(s.key)); m.forEach((s) => used.add(s.key)); if (m.length) cards.push(Card({ title, cls: "setcard" }, h("div", { class: "rows" }, m.map((s) => row(s))))); }
    const rest = items.filter((s) => !used.has(s.key)); if (rest.length) cards.push(Card({ title: cards.length ? tt("settings.118") : schema.groups.find((x) => x.id === g).title, cls: "setcard" }, h("div", { class: "rows" }, rest.map((s) => row(s)))));
    if (g === "modules") return [Card({ title: tt("settings.119"), desc: tt("settings.120"), cls: "setcard" }, h("div", { class: "rows" }, items.map((s) => row(s))))];
    return cards;
  }
  function draw() {
    drawNav();
    pane.replaceChildren();
    const back = IconButton({ icon: "back", title: tt("settings.121"), cls: "backbtn", onclick: () => go("") });
    if (q) {
      const m = S.filter((s) => (s.label + s.help + s.key).includes(q));
      pane.append(h("div", { class: "page-h" }, back, h("h2", {}, tt("settings.122", { q: q })), h("div", { class: "sub" }, tt("settings.123", { p0: fa(m.length) }))), m.length ? Card({ cls: "setcard" }, h("div", { class: "rows" }, m.map((s) => h("div", {}, h("small", { class: "faint" }, schema.groups.find((g) => g.id === s.group).title), row(s, q))))) : h("div", { class: "card" }, Empty({ icon: "search", title: tt("settings.124"), text: tt("settings.125") })));
      return;
    }
    const sp = SPECIAL.find(([id]) => id === cur);
    const title = sp ? sp[1] : (schema.groups.find((g) => g.id === cur) || {}).title;
    if (!cur) { pane.append(h("div", { class: "mobilehint muted" }, tt("settings.126"))); root.classList.remove("has-pane"); return; }
    root.classList.add("has-pane");
    pane.append(h("div", { class: "page-h" }, back, h("div", {}, h("h2", {}, title))));
    if (sp) panel(cur, pane); else groupBody(cur).forEach((c) => pane.append(c));
  }
  draw();
  if (Object.keys(draft).length) savebar();
  return root;
}

// ---------------------------------------------------------------- special panels
function panel(kind, pane) {
  const P = { push, memory, prompts, proposals, account, config, sysinfo, voicesetup }[kind];
  const host = h("div", { class: "col" }); pane.append(host); P(host);
}
function memory(host) {
  const list = h("div", { class: "list" });
  const load = async () => { clear(list); const ms = await jget("/api/memories", []);
    if (!ms.length) list.append(Empty({ icon: "brain" in {} ? "brain" : "spark", title: tt("settings.127"), text: tt("settings.128") }));
    ms.forEach((m) => list.append(h("div", { class: "li" }, m.pinned ? icon("pin") : null, h("span", { class: "grow" }, m.text), Badge(m.source === "katix" ? tt("settings.129") : tt("labels.47"), m.source === "katix" ? "accent" : ""), IconButton({ icon: "pin", size: "sm", title: tt("notes.15"), onclick: async () => { await send("PATCH", `/api/memories/${m.id}`, { pinned: !m.pinned }); load(); } }), IconButton({ icon: "trash", size: "sm", title: tt("automations.18"), onclick: async () => { await send("DELETE", `/api/memories/${m.id}`); load(); } })))); };
  const t = Input({ placeholder: tt("settings.130"), onkeydown: async (e) => { if (e.key === "Enter" && t.value.trim()) { await send("POST", "/api/memories", { text: t.value.trim() }); t.value = ""; load(); } } });
  host.append(Card({ title: tt("settings.131"), icon: "spark", desc: tt("settings.132") }, h("div", { class: "row" }, h("div", { class: "grow" }, t), Button({ icon: "plus", variant: "primary", title: tt("content.31"), onclick: async () => { if (t.value.trim()) { await send("POST", "/api/memories", { text: t.value.trim() }); t.value = ""; load(); } } })), list));
  load();
}
function prompts(host) {
  const WD = [tt("settings.14"), tt("settings.15"), tt("settings.16"), tt("settings.17"), tt("settings.18"), tt("settings.19"), tt("settings.20")];
  const list = h("div", { class: "list" });
  const load = async () => { clear(list); const ps = await jget("/api/prompts", []);
    if (!ps.length) list.append(Empty({ icon: "clock", title: tt("settings.133"), text: tt("settings.134") }));
    ps.forEach((p) => list.append(h("div", { class: "li" }, h("div", { class: "grow" }, h("b", {}, p.title), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, tt("settings.136", { p0: p.weekday == null ? tt("settings.135") : WD[p.weekday], p1: fa(p.at_time), prompt: p.prompt }))), Switch(!!p.enabled, async (v) => { await send("PATCH", `/api/prompts/${p.id}`, { enabled: v }); }, tt("automations.12")), IconButton({ icon: "trash", size: "sm", title: tt("automations.18"), onclick: async () => { await send("DELETE", `/api/prompts/${p.id}`); load(); } })))); };
  const title = Input({ placeholder: tt("goals.13") }), prompt = Textarea({ rows: 2, placeholder: tt("settings.137") }), time = Input({ type: "time", value: "18:00", style: { width: "120px" } }); let day = "";
  host.append(Card({ title: tt("settings.3"), icon: "clock", desc: tt("settings.138") }, list), Card({ title: tt("settings.139"), icon: "plus" }, Field(tt("goals.13"), title), Field(tt("settings.140"), prompt), h("div", { class: "row wrap" }, Field(tt("settings.141"), Select([["", tt("settings.135")], ...WD.map((d, i) => [i, d])], "", (v) => (day = v))), Field(tt("jdate.21"), time)),
    Button({ label: tt("content.31"), variant: "primary", onclick: async () => { const r = await send("POST", "/api/prompts", { title: title.value, prompt: prompt.value, weekday: day === "" ? null : Number(day), at_time: time.value }); if (r.ok) { title.value = prompt.value = ""; load(); } else toast(await errOf(r), "bad"); } })));
  load();
}
function proposals(host) {
  const list = h("div", { class: "list" });
  const load = async () => { clear(list); const ps = await jget("/api/settings/proposals", []); if (!ps.length) list.append(Empty({ icon: "spark", title: tt("settings.142"), text: tt("settings.143") }));
    ps.forEach((p) => list.append(h("div", { class: "li" }, h("div", { class: "grow" }, h("b", { class: "ltr" }, p.key), h("div", { class: "muted ltr" }, p.value), p.reason ? h("small", { class: "faint" }, p.reason) : null), Button({ label: tt("chat.27"), size: "sm", variant: "primary", onclick: async () => { await withTotp("POST", `/api/settings/proposals/${p.id}/approve`, {}); load(); } }), Button({ label: tt("approvals.23"), size: "sm", variant: "ghost", onclick: async () => { await send("POST", `/api/settings/proposals/${p.id}/reject`, {}); load(); } })))); };
  host.append(Card({ title: tt("settings.4"), icon: "spark" }, list)); load();
}
// Second and third authenticator entries ("Katix executor", "Katix manager"): each secret is shown ONCE after a fresh web code, as an otpauth link + copyable key.
function EnrollCard() {
  const body = h("div", { class: "col" });
  const names = { executor: ["Katix executor", tt("settings.144")], manager: ["Katix manager", tt("settings.145")] };
  const draw = async () => {
    const st = await jget("/api/account/enroll", {});
    body.replaceChildren(...Object.keys(names).map((k) => {
      const s = st[k] || {}; const row = h("div", { class: "li col", style: { alignItems: "stretch", gap: "8px" } },
        h("div", { class: "row" }, h("b", {}, names[k][0]), h("small", { class: "faint grow" }, names[k][1]), s.available === false ? Badge(tt("faceid.8"), "bad") : s.shown ? Badge(tt("settings.146"), "ok") : Badge(tt("settings.147"), "warn")));
      if (s.available !== false && !s.shown) row.append(Button({ label: tt("settings.148"), icon: "lock", variant: "outline", onclick: async () => {
        const r = await withTotp("POST", `/api/account/enroll/${k}`, {});
        if (!r.ok) { toast(await errOf(r), "bad"); return; }
        const j = await r.json();
        const sheet = Sheet({ title: tt("settings.149", { p0: names[k][0] }), body: h("div", { class: "col" }, h("p", { class: "muted" }, tt("settings.150")),
          h("a", { class: "btn primary lg", href: j.uri, style: { textAlign: "center" } }, icon("lock"), tt("settings.151")), h("div", { class: "muted", style: { fontSize: "13px" } }, tt("settings.152")),
          h("div", { class: "row" }, h("code", { class: "ltr", style: { flex: 1, wordBreak: "break-all" } }, j.secret), Button({ label: tt("settings.153"), size: "sm", onclick: () => copyText(j.secret) }))), onclose: draw });
      } }));
      else if (s.shown) row.append(h("small", { class: "faint" }, tt("settings.154")));
      return row;
    }));
  };
  draw();
  return Card({ title: tt("settings.155"), icon: "shield", desc: tt("settings.156") }, body);
}
let KEY_LABELS = null;
const keyLabel = (k) => (KEY_LABELS && KEY_LABELS[k]) || k;
async function loadKeyLabels() { if (KEY_LABELS) return; const sc = await jget("/api/settings/schema", null); KEY_LABELS = Object.fromEntries(((sc && sc.settings) || []).map((x) => [x.key, x.label])); }
function account(host) {
  const sess = h("div", { class: "list" }), audit = h("div", { class: "list" });
  const load = async () => { await loadKeyLabels(); clear(sess); clear(audit);
    (await jget("/api/security/sessions", [])).forEach((s) => sess.append(h("div", { class: "li" }, icon("globe"), h("span", { class: "grow trunc" }, deviceName(s.ua)), h("small", { class: "faint" }, ago(s.created_at)), IconButton({ icon: "logout", size: "sm", title: tt("settings.157"), onclick: async () => { await send("DELETE", `/api/security/sessions/${s.id}`); load(); } }))));
    const a = await jget("/api/security/audit?limit=40", { entries: [], chain_ok: true });
    audit.append(h("div", { class: "row " + (a.chain_ok ? "" : "err") }, icon(a.chain_ok ? "check" : "alert"), a.chain_ok ? tt("settings.158") : tt("settings.159")), ...a.entries.map((e) => h("div", { class: "li" }, h("div", { class: "grow" }, h("b", {}, EVENT_FA[e.event] || e.event), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, [ACTOR_FA[e.actor] || e.actor, detailFa(e.event, e.detail, keyLabel)].filter(Boolean).join(" · "))), h("small", { class: "faint num" }, ago(e.ts))))); };
  const pw = Input({ type: "password", placeholder: tt("settings.160"), autocomplete: "current-password" }), npw = Input({ type: "password", placeholder: tt("settings.161"), autocomplete: "new-password" });
  const pk = h("div", { class: "list" });
  const loadPk = async () => { clear(pk); const ps = await jget("/api/auth/passkeys", []);
    if (!ps.length) pk.append(Empty({ icon: "lock", title: tt("settings.162"), text: tt("settings.163") }));
    ps.forEach((p) => pk.append(h("div", { class: "li" }, icon("lock"), h("div", { class: "grow" }, h("b", {}, p.name), h("small", { class: "faint" }, p.last_used ? tt("settings.164") + ago(p.last_used) : tt("settings.165"))), IconButton({ icon: "trash", size: "sm", title: tt("automations.18"), onclick: async () => { const r = await withTotp("DELETE", `/api/auth/passkeys/${p.id}`, {}); toast(r.ok ? tt("settings.166") : await errOf(r), r.ok ? "ok" : "bad"); loadPk(); } })))); };
  host.append(
    Card({ title: tt("settings.167"), icon: "lock", desc: tt("settings.168") }, pk,
      h("div", { class: "row wrap" }, passkeySupported() ? Button({ label: tt("settings.169"), icon: "plus", variant: "primary", onclick: async () => { try { const r0 = await withTotp("POST", "/api/auth/passkeys/options", {}); if (!r0.ok) { toast(await errOf(r0), "bad"); return; } const cred = await createCredential(await r0.json()); const r = await send("POST", "/api/auth/passkeys/register", { ...cred, name: "Face ID" }); if (r.ok) setPasskeyFlag(true); toast(r.ok ? tt("settings.170") : await errOf(r), r.ok ? "ok" : "bad"); loadPk(); } catch { toast(tt("settings.171"), "warn"); } } }) : h("small", { class: "faint" }, tt("settings.172")),
        Button({ label: tt("settings.173"), icon: "lock", variant: "outline", onclick: async () => { await send("POST", "/api/auth/lock"); window.dispatchEvent(new Event("katix:locked")); } }))),
    Card({ title: tt("settings.174"), icon: "panic", desc: tt("settings.175") }, h("div", { class: "row" }, Button({ label: tt("settings.176"), variant: "danger", icon: "panic", onclick: async () => { await send("POST", "/api/security/panic", { on: true }); toast(tt("settings.177"), "warn"); loadCfg(); } }), Button({ label: tt("settings.178"), variant: "outline", onclick: async () => { const r = await withTotp("POST", "/api/security/panic", { on: false }); toast(r.ok ? tt("settings.179") : tt("act.11"), r.ok ? "ok" : "bad"); loadCfg(); } }))),
    Card({ title: tt("settings.180"), icon: "lock" }, Field(tt("settings.160"), pw), Field(tt("settings.181"), npw), Button({ label: tt("settings.180"), variant: "primary", onclick: async () => { const r = await withTotp("POST", "/api/account/password", { current: pw.value, new: npw.value }); if (r.ok) location.reload(); else toast(await errOf(r), "bad"); } })),
    FaceIdSetup(),
    EnrollCard(),
    Card({ title: tt("settings.182"), icon: "shield", desc: tt("settings.183") }, Button({ label: tt("settings.184"), variant: "outline", onclick: async () => { const r = await withTotp("POST", "/api/account/recovery-codes", {}); if (r.ok) Sheet({ title: tt("settings.185"), body: h("div", { class: "col" }, h("p", { class: "muted" }, tt("settings.186")), h("pre", { class: "ltr cmd" }, (await r.json()).codes.join("\n"))) }); } })),
    Card({ title: tt("settings.187"), icon: "globe" }, sess), Card({ title: tt("settings.188"), icon: "history" }, audit)); load(); loadPk();
}
function config(host) {
  const hist = h("div", { class: "list" }), pass = Input({ type: "password", placeholder: tt("settings.189") }), file = h("input", { type: "file", accept: "application/json", class: "input" });
  const download = (obj, name) => { const a = h("a", { href: URL.createObjectURL(new Blob([JSON.stringify(obj, null, 2)], { type: "application/json" })), download: name }); document.body.append(a); a.click(); a.remove(); };
  const load = async () => { clear(hist); (await jget("/api/settings/history", [])).slice(0, 30).forEach((x) => hist.append(h("div", { class: "li" }, h("div", { class: "grow" }, h("b", { class: "ltr", style: { fontFamily: "var(--font)" } }, x.key), h("div", { class: "muted ltr trunc" }, `${x.old_value ?? tt("settings.35")} ← ${x.new_value ?? tt("settings.35")}`)), h("small", { class: "faint" }, ago(x.ts)), x.old_value === "(secret)" || x.reverted ? null : Button({ label: tt("settings.190"), size: "sm", variant: "ghost", onclick: async () => { const r = await withTotp("POST", `/api/settings/history/${x.id}/revert`, {}); toast(r.ok ? tt("settings.191") : await errOf(r), r.ok ? "ok" : "bad"); load(); } })))); };
  host.append(Card({ title: tt("settings.192"), icon: "download", desc: tt("settings.193") }, h("div", { class: "row wrap" }, Button({ label: tt("settings.194"), icon: "download", variant: "outline", onclick: async () => download(await (await send("POST", "/api/settings/export", {})).json(), "katix-config.json") }),
    Button({ label: tt("settings.195"), icon: "lock", variant: "outline", onclick: async () => { if (pass.value.length < 8) { toast(tt("settings.196"), "warn"); return; } const r = await withTotp("POST", "/api/settings/export", { include_secrets: true, passphrase: pass.value }); if (r.ok) download(await r.json(), "katix-config-secrets.json"); else toast(await errOf(r), "bad"); } })), pass, file,
    Button({ label: tt("settings.197"), variant: "primary", onclick: async () => { const f = file.files[0]; if (!f) return; const r = await withTotp("POST", "/api/settings/import", { doc: JSON.parse(await f.text()), passphrase: pass.value || undefined }); toast(r.ok ? tt("settings.198") : await errOf(r), r.ok ? "ok" : "bad"); load(); } })),
    Card({ title: tt("settings.199"), icon: "history" }, hist)); load();
}
function sysinfo(host) {
  const stat = h("div", { class: "col" }), bk = h("div", { class: "list" }), logs = h("pre", { class: "ltr cmd scroll", style: { maxHeight: "220px" } }), stor = h("div", { class: "kv" });
  const load = async () => {
    const st = await jget("/api/system/status");
    if (st) stat.replaceChildren(h("div", { class: "tiles" }, [[tt("settings.200"), st.version], [tt("servers.13"), fa(Math.round(st.uptime_s / 60)) + tt("manager.15")], [tt("servers.10"), fa(st.memory_mb) + " MB"], [tt("settings.201"), bytes(st.db_bytes)], [tt("settings.202"), fa(st.data_free_gb) + " GB"], [tt("approvals.11"), st.audit_chain_ok ? tt("settings.203") : tt("settings.204")]].map(([k, v]) => h("div", { class: "tile" }, h("span", { class: "k" }, k), h("span", { class: "v num", style: { fontSize: "1rem" } }, v)))),
      h("div", { class: "list" }, st.jobs.map((j) => h("div", { class: "li" }, Dot(j.error ? "bad" : "ok"), h("span", { class: "grow" }, j.name), h("small", { class: "faint num" }, tt("settings.205", { p0: fa(j.every_s) })), j.error ? Badge(j.error, "bad") : null))));
    clear(bk); (await jget("/api/system/backups", [])).forEach((b) => bk.append(h("div", { class: "li" }, icon("data"), h("span", { class: "grow ltr", style: { fontFamily: "var(--font)" } }, b.name), h("small", { class: "faint" }, bytes(b.bytes || 0)),
      Button({ label: tt("settings.206"), size: "sm", variant: "ghost", onclick: async () => { const r = await (await send("POST", `/api/system/backups/${b.name}/verify`)).json(); toast(r.restorable ? tt("settings.207") : tt("settings.208"), r.restorable ? "ok" : "bad"); } }),
      IconButton({ icon: "download", size: "sm", title: tt("settings.209"), onclick: async () => { const r = await withTotp("POST", `/api/system/backups/${b.name}/download`, {}); if (r.ok) { const a = h("a", { href: URL.createObjectURL(await r.blob()), download: b.name }); document.body.append(a); a.click(); a.remove(); } } }), IconButton({ icon: "trash", size: "sm", title: tt("automations.18"), onclick: async () => { await send("DELETE", `/api/system/backups/${b.name}`); load(); } }))));
    if (!bk.children.length) bk.append(Empty({ icon: "data", title: tt("settings.210") }));
    const sg = await jget("/api/system/storage"); if (sg) stor.replaceChildren(h("span", {}, tt("settings.211", { p0: bytes(sg.backups_bytes), p1: bytes(sg.models_bytes) })));
    logs.textContent = (await jget("/api/system/logs?n=40", [])).map((l) => `${new Date(l.ts * 1000).toISOString().slice(11, 19)} ${l.level} ${l.msg}`).join("\n") || tt("servers.23");
  };
  let mod = "tasks", conf = Input({ placeholder: tt("settings.212"), dir: "ltr" });
  host.append(Card({ title: tt("settings.213"), icon: "cpu", actions: Button({ icon: "refresh", variant: "ghost", size: "sm", title: tt("servers.8"), onclick: load }) }, stat, Button({ label: tt("settings.214"), icon: "refresh", variant: "outline", onclick: async () => { const r = await send("POST", "/api/system/restart"); toast(r.ok ? tt("settings.215") : tt("settings.216"), r.ok ? "ok" : "bad"); } })),
    Card({ title: tt("settings.217"), icon: "data", desc: tt("settings.218") }, bk, stor, Button({ label: tt("settings.219"), icon: "plus", variant: "primary", onclick: async () => { const r = await send("POST", "/api/system/backups"); toast(r.ok ? tt("labels.33") : tt("act.11"), r.ok ? "ok" : "bad"); load(); } })),
    Card({ title: tt("settings.220"), icon: "trash", desc: tt("settings.221") }, h("div", { class: "row wrap" }, Select(["tasks", "notes", "goals", "reminders", "reports", "chat", "memories", "health", "news", "monitoring", "content", "events", "notifications"].map((m) => [m, m]), mod, (v) => (mod = v)), h("div", { class: "grow" }, conf), Button({ label: tt("settings.222"), variant: "danger", onclick: async () => { const r = await withTotp("POST", "/api/system/wipe", { module: mod, confirm: conf.value }); toast(r.ok ? tt("settings.223", { p0: fa((await r.json()).deleted_rows) }) : await errOf(r), r.ok ? "ok" : "bad"); load(); } }))),
    Card({ title: tt("settings.224"), icon: "notes" }, logs)); load();
}
function voicesetup(host) {
  const out = h("div", { class: "tiles" });
  const load = async () => { const st = await jget("/api/voice/status"); if (!st) return; out.replaceChildren(...[[tt("settings.75"), st.stt_installed ? tt("settings.225") : tt("settings.226"), st.stt_installed], [tt("settings.227"), st.tts_installed ? tt("settings.225") : tt("settings.226"), st.tts_installed], [tt("settings.228"), st.stt_effective, true], [tt("settings.229"), st.memory_limit_mb ? fa(st.memory_limit_mb) + " MB" : "—", true]].map(([k, v, ok]) => h("div", { class: "tile" }, h("span", { class: "k" }, k), h("span", { class: "v", style: { fontSize: "1rem", color: ok ? "var(--ok)" : "var(--warn)" } }, v)))); };
  host.append(Card({ title: tt("settings.230"), icon: "mic", desc: tt("settings.231") }, out, h("div", { class: "row wrap" }, Button({ label: tt("settings.232"), icon: "download", variant: "primary", onclick: async () => { await send("POST", "/api/voice/install"); toast(tt("settings.233")); } }), Button({ label: tt("servers.8"), variant: "outline", icon: "refresh", onclick: load }),
    Button({ label: tt("settings.234"), variant: "outline", icon: "play", onclick: async () => { toast(tt("settings.235")); const r = await (await send("POST", "/api/voice/test")).json(); toast(r.ok ? tt("settings.236", { heard: r.heard }) : r.message || r.error, r.ok ? "ok" : "bad"); } })))); load();
}

async function push(host) {
  const body = h("div", { class: "col" }); host.append(body);
  const load = async () => {
    const [st, srv, devs, log] = await Promise.all([pushState(), jget("/api/push/status", {}), jget("/api/push/devices", []), jget("/api/push/log?limit=15", [])]);
    const item = (ok, text, hint) => h("div", { class: "li" }, h("span", { class: "badge " + (ok ? "ok" : "bad") }, icon(ok ? "check" : "x")), h("div", { class: "grow" }, h("div", {}, text), hint && !ok ? h("small", { class: "faint" }, hint) : null));
    const steps = st.ios ? [tt("settings.237"), tt("settings.238"), tt("settings.239"), tt("settings.240"), tt("settings.241")] :
      st.android ? [tt("settings.242"), tt("settings.243"), tt("settings.244"), tt("settings.245")] : [tt("settings.246"), tt("settings.247")];
    body.replaceChildren(
      Card({ title: tt("settings.248"), icon: "bell", desc: tt("settings.249") },
        h("div", { class: "list" }, item(st.secure, tt("settings.250"), tt("settings.251")), item(st.supported, tt("settings.252"), st.ios ? tt("settings.253") : tt("settings.254")),
          st.ios ? item(st.standalone, tt("settings.255"), tt("settings.256")) : item(true, st.standalone ? tt("settings.257") : tt("settings.258")),
          item(st.permission === "granted", st.permission === "denied" ? tt("settings.259") : tt("settings.260"), st.permission === "denied" ? tt("settings.261") : tt("settings.262")), item(st.subscribed, tt("settings.263")), item(!!srv.enabled, tt("settings.264"))),
        h("div", { class: "row wrap" }, st.subscribed ? [Button({ label: tt("settings.265"), icon: "bell", variant: "primary", onclick: async () => { const r = await send("POST", "/api/push/test", {}); const j = await r.json().catch(() => ({})); toast(r.ok ? tt("settings.266", { p0: fa(j.accepted), p1: fa(j.sent) }) : (j.detail && j.detail.message) || tt("act.11"), r.ok && j.accepted ? "ok" : "bad"); load(); } }), Button({ label: tt("settings.267"), variant: "outline", onclick: async () => { await disablePush(); toast(tt("settings.179")); load(); } })] :
          Button({ label: tt("settings.268"), icon: "bell", variant: "primary", onclick: async () => { try { await enablePush(); toast(tt("settings.269")); } catch (e) { toast({ needInstall: tt("settings.270"), denied: tt("settings.271"), unsupported: tt("settings.272") }[e.code] || tt("settings.273"), "bad"); } load(); } }))),
      st.subscribed ? null : Card({ title: st.ios ? tt("settings.274") : st.android ? tt("settings.275") : tt("settings.276"), icon: "globe" }, h("ol", { class: "steps-list" }, steps.map((x) => h("li", {}, x))), st.ios ? h("small", { class: "faint" }, tt("settings.277")) : null),
      Card({ title: tt("settings.278"), icon: "servers" }, devs.length ? h("div", { class: "list" }, devs.map((d) => h("div", { class: "li" }, icon(d.platform === "ios" || d.platform === "android" ? "chat" : "monitor"), h("div", { class: "grow" }, h("b", {}, d.name), h("div", { class: "faint", style: { fontSize: "var(--fs-xs)" } }, tt("settings.280", { p0: d.last_ok ? ago(d.last_ok) : "—", p1: d.fail_count ? tt("settings.279") + fa(d.fail_count) : "" }))),
        Button({ label: tt("automations.9"), size: "sm", variant: "ghost", onclick: async () => { const r = await send("POST", "/api/push/test", { id: d.id }); toast(r.ok ? tt("settings.281") : tt("act.11"), r.ok ? "ok" : "bad"); load(); } }), IconButton({ icon: "trash", size: "sm", title: tt("settings.282"), onclick: async () => { await send("DELETE", `/api/push/devices/${d.id}`); load(); } })))) : Empty({ icon: "bell", title: tt("settings.283"), text: tt("settings.284") })),
      Card({ title: tt("settings.285"), icon: "history" }, log.length ? h("div", { class: "list" }, log.map((l) => h("div", { class: "li" }, h("span", { class: "badge " + ({ accepted: "ok", clicked: "accent", failed: "bad", gone: "warn" }[l.status] || "") }, { sent: tt("chat.34"), accepted: tt("settings.286"), failed: tt("act.11"), gone: tt("settings.287"), clicked: tt("settings.288"), dismissed: tt("settings.289") }[l.status] || l.status), h("span", { class: "grow trunc" }, `${l.kind} · ${l.device || ""}`), h("small", { class: "faint" }, ago(l.ts))))) : Empty({ icon: "history", title: tt("settings.290") })),
      Card({ title: tt("settings.291"), icon: "lock", desc: tt("settings.292") }, Button({ label: tt("settings.293"), variant: "outline", onclick: async () => { if (!(await confirmSheet({ title: tt("settings.294"), text: tt("settings.295"), confirm: tt("settings.296") }))) return; const r = await withTotp("POST", "/api/push/rotate-key", {}); toast(r.ok ? tt("settings.297") : tt("act.11"), r.ok ? "ok" : "bad"); load(); } })),
      h("a", { class: "btn outline", href: "#/settings/notify" }, icon("settings"), tt("settings.298")));
    body.lastChild.classList.add("sm");
  };
  load();
}
