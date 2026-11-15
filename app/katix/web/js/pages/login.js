import { t } from "/js/i18n.js";
import { h, Button, Field, Input, CodeInput } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { LOGO } from "/js/shell.js";
import { api, net } from "/js/api.js";
import { a2hsBanner } from "/js/a2hs.js";
import { supported, getAssertion } from "/js/webauthn.js";
import { hasPasskeyFlag, setPasskeyFlag } from "/js/strong.js";
import { LangSwitch, chosenExplicitly } from "/js/langswitch.js";
import { lang } from "/js/i18n.js";

export function loginView(onOk) {
  let step = 1, password = "";
  const wrap = h("div", { class: "authwrap" });
  const err = h("div", { class: "err", role: "alert" });
  const render = () => {
    const card = h("form", { class: "authcard", onsubmit: (e) => e.preventDefault() });
    const steps = h("div", { class: "steps", "aria-label": t("login.1", { step: step }) }, h("i", { class: "on" }), h("i", { class: step === 2 ? "on" : "" }));
    card.append(LOGO(), h("h1", {}, "Katix"), h("div", { class: "tag" }, t("login.2")), steps);
    if (step === 1) {
      const pw = Input({ type: "password", autocomplete: "current-password", id: "pw", placeholder: t("login.3"), "aria-label": t("login.3") });
      const faceLogin = async () => {
        err.textContent = "";
        try {
          const o = await api("/api/auth/passkey/options", { method: "POST", body: "{}" });
          if (!o.ok) { err.textContent = o.status === 409 ? t("login.4") : o.status === 429 ? t("login.5") : t("login.6"); return; }
          const asr = await getAssertion(await o.json());
          const r = await api("/api/auth/passkey/login", { method: "POST", body: JSON.stringify(asr) });
          if (r.ok) { net.csrf = (await r.json()).csrf; setPasskeyFlag(true); onOk(); return; }
          err.textContent = t("login.7");
        } catch { err.textContent = t("login.8"); }
      };
      if (supported()) card.append(Button({ label: t("login.9"), icon: "lock", variant: hasPasskeyFlag() ? "primary" : "outline", size: "lg", onclick: faceLogin }), h("div", { class: "muted", style: { textAlign: "center", fontSize: "13px" } }, t("login.10")));
      card.append(Field(t("login.3"), pw), err, Button({ label: t("login.11"), variant: "primary", size: "lg", type: "submit", onclick: () => { if (!pw.value) { err.textContent = t("login.12"); return; } password = pw.value; err.textContent = ""; step = 2; render(); } }));
      card.addEventListener("submit", () => card.querySelector(".btn").click());
      setTimeout(() => pw.focus(), 30);
    } else {
      let recovery = false;
      const submit = async (code) => {
        const r = await api("/api/auth/login", { method: "POST", body: JSON.stringify({ password, totp: code, ...(chosenExplicitly() ? { lang } : {}) }) }).catch(() => null);
        if (r && r.ok) { net.csrf = (await r.json()).csrf; onOk(); return; }
        err.textContent = !r ? t("chat.24") : r.status === 429 ? t("login.5") : t("login.13");
        if (r && r.status === 401) { (field.reset ? field.reset() : (field.value = "")); field.focus(); }
      };
      const codeIn = CodeInput({ onComplete: submit, id: "otp" });
      const recIn = Input({ type: "text", dir: "ltr", autocomplete: "off", placeholder: t("login.14"), "aria-label": t("login.15") });
      recIn.addEventListener("keydown", (e) => { if (e.key === "Enter" && recIn.value.trim()) submit(recIn.value.trim()); });
      const field = recovery ? recIn : codeIn;
      card.append(h("div", { class: "row muted", style: { justifyContent: "center" } }, icon("lock"), h("span", {}, t("login.16"))), codeIn, err,
        Button({ label: t("login.17"), variant: "ghost", size: "sm", onclick: () => { codeIn.replaceWith(recIn); recIn.focus(); } }),
        Button({ label: t("login.18"), variant: "ghost", icon: "back", onclick: () => { step = 1; err.textContent = ""; render(); } }));
      setTimeout(() => codeIn.focus(), 30);
    }
    card.append(LangSwitch());
    wrap.replaceChildren(card);
  };
  render();
  const a2 = a2hsBanner(); document.body.replaceChildren(...(a2 ? [a2] : []), wrap);
}
