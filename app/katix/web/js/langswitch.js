// Language switch (REQ-006): a pair of buttons, each language named in its own script. Used on the login screen and in the first-run flow;
// Settings → Appearance has the same choice as a normal setting. Picking one stores it on this device and reloads.
import { h } from "/js/ui.js";
import { lang, setLang, LANGS, t } from "/js/i18n.js";

export const EXPLICIT = "katix.lang.explicit";
/** true when the owner switched language on this device during this session (login then also stores it on the server). */
export const chosenExplicitly = () => { try { return sessionStorage.getItem(EXPLICIT) === "1"; } catch { return false; } };
export function LangSwitch({ before } = {}) {
  return h("div", { class: "langsw", role: "group", "aria-label": t("lang.label") }, LANGS.map(([code, name]) =>
    h("button", { type: "button", class: "chip" + (code === lang ? " on" : ""), "aria-pressed": String(code === lang), lang: code, dir: code === "fa" ? "rtl" : "ltr", "data-lang": code,
      onclick: () => { try { sessionStorage.setItem(EXPLICIT, "1"); } catch { /* private mode */ } if (before) before(); setLang(code); } }, name)));
}
