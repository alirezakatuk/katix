import { t } from "/js/i18n.js";
import { h, Button, Field, Input, CodeInput, toast, copyText } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { LOGO } from "/js/shell.js";
import { api, net } from "/js/api.js";
import { LangSwitch } from "/js/langswitch.js";
import { lang } from "/js/i18n.js";

// First-run onboarding (/setup#<token>): password -> authenticator -> confirm code -> recovery codes -> wizard. Public; useless without the one-time token.
export function setupView(onDone) {
  // the one-time token lives in the URL hash only until this page has read it; a language switch reloads the page, so it is parked in this tab's sessionStorage for that one reload
  const stash = (() => { try { const v = sessionStorage.getItem("katix.setup.token"); sessionStorage.removeItem("katix.setup.token"); return v || ""; } catch { return ""; } })();
  const token = decodeURIComponent((location.hash || "").replace(/^#/, "")) || stash;
  history.replaceState(null, "", "/setup");               // the token must not stay in the address bar / history
  const wrap = h("div", { class: "authwrap" });
  const err = h("div", { class: "err", role: "alert" });
  let step = 1, info = null, password = "", codes = null;
  const post = (p, b) => api(p, { method: "POST", body: JSON.stringify(b) }).catch(() => null);
  const say = async (r, fallback) => { err.textContent = !r ? t("chat.24") : ((await r.json().catch(() => ({}))).detail?.message || fallback); };
  const frame = (...kids) => { wrap.replaceChildren(h("form", { class: "authcard", onsubmit: (e) => e.preventDefault() }, LOGO(), h("h1", {}, "Katix"), h("div", { class: "tag" }, t("setup.1")),
    h("div", { class: "steps" }, [1, 2, 3].map((i) => h("i", { class: step >= i ? "on" : "" }))), ...kids)); };

  async function start() {
    if (!token) return frame(h("p", { class: "muted" }, t("setup.2")), h("pre", { class: "ltr cmd" }, "docker compose exec app python -m katix.admin setup-link"));
    const r = await post("/api/setup/begin", { token });
    if (!r || !r.ok) { await say(r, t("setup.3")); return frame(err); }
    info = await r.json(); step = 1; draw();
  }
  function draw() {
    err.textContent = "";
    if (step === 1) {
      const pw = Input({ type: "password", autocomplete: "new-password", id: "pw", placeholder: t("setup.4"), "aria-label": t("login.3") }), pw2 = Input({ type: "password", autocomplete: "new-password", id: "pw2", placeholder: t("setup.5"), "aria-label": t("setup.5") });
      frame(LangSwitch({ before: () => { try { sessionStorage.setItem("katix.setup.token", token); } catch { /* private mode */ } } }), h("p", { class: "muted" }, t("setup.6")), Field(t("login.3"), pw), Field(t("setup.5"), pw2), err,
        Button({ label: t("login.11"), variant: "primary", size: "lg", onclick: () => { if (pw.value.length < 12) { err.textContent = t("setup.7"); return; } if (pw.value !== pw2.value) { err.textContent = t("setup.8"); return; } password = pw.value; step = 2; draw(); } }));
      setTimeout(() => pw.focus(), 30);
    } else if (step === 2) {
      const code = CodeInput({ id: "otp" });
      frame(h("p", { class: "muted" }, t("setup.9")),
        h("a", { class: "btn primary lg", href: info.uri, style: { textAlign: "center" } }, icon("lock"), t("settings.151")),
        h("div", { class: "muted", style: { fontSize: "13px" } }, t("setup.10")), h("div", { class: "row" }, h("code", { class: "ltr", style: { flex: 1, wordBreak: "break-all" } }, info.secret), Button({ label: t("settings.153"), size: "sm", onclick: () => copyText(info.secret) })),
        Field(t("setup.11"), code), err,
        Button({ label: t("setup.12"), variant: "primary", size: "lg", onclick: async () => {
          const r = await post("/api/setup/finish", { token, password, totp: code.value.trim(), lang });
          if (!r || !r.ok) { await say(r, t("setup.13")); return; }
          const j = await r.json(); net.csrf = j.csrf; codes = j.recovery_codes; step = 3; draw(); } }));
      setTimeout(() => code.focus(), 30);
    } else {
      const ok = h("input", { type: "checkbox", id: "saved" });
      const go = Button({ label: t("setup.14"), variant: "primary", size: "lg", onclick: () => { if (!ok.checked) { err.textContent = t("setup.15"); return; } onDone(); } });
      frame(h("p", { class: "muted" }, t("setup.16")),
        h("div", { class: "codegrid ltr" }, codes.map((c) => h("code", {}, c))), Button({ label: t("setup.17"), size: "sm", onclick: () => copyText(codes.join("\n")) }),
        h("label", { class: "row" }, ok, h("span", {}, t("setup.18"))), err, go);
    }
  }
  document.body.replaceChildren(wrap);
  start();
}
