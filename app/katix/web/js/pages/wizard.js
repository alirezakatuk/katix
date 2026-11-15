import { t as tt } from "/js/i18n.js";
import { fa } from "/js/fmt.js";
import { h, Button, Field, Input, Select, Segmented, Badge, toast, withTotp } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { LOGO } from "/js/shell.js";
import { api, send, jget, errOf } from "/js/api.js";
import { lang, setLang, LANGS } from "/js/i18n.js";

export async function wizard(done) {
  const schema = await jget("/api/settings/schema");
  const by = Object.fromEntries(schema.settings.map((s) => [s.key, s]));
  const draft = { "system.wizard_done": true };
  const get = (k) => (k in draft ? draft[k] : by[k].value);
  let step = 0;
  const wrap = h("div", { class: "authwrap" });
  const STEPS = [[tt("labels.47"), tt("wizard.1")], [tt("wizard.2"), tt("wizard.3")], [tt("main.11"), tt("wizard.4")], [tt("wizard.5"), tt("wizard.6")]];
  const render = () => {
    const card = h("div", { class: "authcard wizcard" });
    card.append(h("div", { class: "row" }, LOGO(), h("div", { class: "grow" }, h("b", { style: { fontSize: "1.2rem" } }, tt("setup.1")), h("div", { class: "faint", style: { fontSize: "var(--fs-cap)" } }, fa(tt("wizard.7", { p0: step + 1, length: STEPS.length }))))), h("div", { class: "steps" }, STEPS.map((_, i) => h("i", { class: i <= step ? "on" : "" }))), h("div", {}, h("h1", { style: { textAlign: "start", fontSize: "1.3rem" } }, STEPS[step][0]), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, STEPS[step][1])));
    const body = h("div", { class: "col" });
    if (step === 0) body.append(Field(tt("wizard.lang"), Segmented(LANGS, lang, async (v) => { await send("PUT", "/api/settings", { changes: { "ui.language": v } }); setLang(v); })), Field(tt("wizard.8"), Input({ value: get("owner.name"), placeholder: tt("wizard.9"), oninput: (e) => (draft["owner.name"] = e.target.value) })), Field(tt("wizard.10"), Segmented([["formal", tt("wizard.11")], ["informal", tt("wizard.12")]], get("owner.addressing"), (v) => (draft["owner.addressing"] = v))), Field(tt("wizard.13"), Segmented([["friendly", tt("settings.10")], ["formal", tt("settings.9")], ["brief", tt("settings.11")]], get("brain.tone"), (v) => (draft["brain.tone"] = v))));
    if (step === 1) body.append(Field(tt("wizard.14"), Input({ type: "password", placeholder: tt("wizard.15"), autocomplete: "off", oninput: (e) => e.target.value ? (draft["brain.claude_token"] = e.target.value) : delete draft["brain.claude_token"] }), tt("wizard.16")), Field(tt("wizard.17"), Input({ type: "password", placeholder: tt("wizard.18"), autocomplete: "off", oninput: (e) => e.target.value ? (draft["telegram.bot_token"] = e.target.value) : delete draft["telegram.bot_token"] })), Field(tt("wizard.19"), Input({ placeholder: tt("wizard.20"), dir: "ltr", oninput: (e) => e.target.value ? (draft["telegram.owner_id"] = e.target.value) : delete draft["telegram.owner_id"] }), tt("wizard.21")), h("small", { class: "faint" }, tt("wizard.22")));
    if (step === 2) body.append(Field(tt("reports.1"), Input({ type: "time", value: get("reports.morning_time"), oninput: (e) => (draft["reports.morning_time"] = e.target.value) })), Field(tt("reports.2"), Input({ type: "time", value: get("reports.night_time"), oninput: (e) => (draft["reports.night_time"] = e.target.value) })));
    if (step === 3) body.append(h("div", { class: "col" }, [[tt("wizard.23"), "lock"], [tt("wizard.24"), "shield"], [tt("wizard.25"), "settings"]].map(([t, ic]) => h("div", { class: "row" }, h("span", { class: "badge accent", style: { height: "32px", width: "32px", justifyContent: "center", borderRadius: "10px" } }, icon(ic)), h("span", {}, t)))));
    if (step === 3) body.append(h("div", { class: "card", style: { marginTop: "var(--s3)" } }, h("b", {}, tt("wizard.26")), h("p", { class: "muted" }, tt("wizard.27")), h("a", { class: "btn outline", href: "#/settings/account", onclick: () => { try { sessionStorage.setItem("katix_wizard_to_account", "1"); } catch {} } }, tt("wizard.28"))));
    card.append(body);
    const err = h("div", { class: "err", role: "alert" });
    card.append(err, h("div", { class: "row" }, step ? Button({ label: tt("wizard.29"), variant: "ghost", icon: "back", onclick: () => { step--; render(); } }) : Button({ label: tt("a2hs.9"), variant: "ghost", onclick: async () => { await send("PUT", "/api/settings", { changes: { "system.wizard_done": true } }); done(); } }), h("div", { class: "grow" }),
      step < STEPS.length - 1 ? Button({ label: tt("login.11"), variant: "primary", onclick: () => { step++; render(); } }) : Button({ label: tt("wizard.30"), variant: "primary", icon: "check", onclick: async () => { const sens = Object.keys(draft).some((k) => by[k] && by[k].sens !== "normal"); const r = sens ? await withTotp("PUT", "/api/settings", { changes: draft }) : await send("PUT", "/api/settings", { changes: draft }); if (r.ok) done(); else err.textContent = await errOf(r); } })));
    wrap.replaceChildren(card);
  };
  render();
  document.body.append(wrap);
  const prev = wrap; const orig = done; done = () => { prev.remove(); orig(); };
}
