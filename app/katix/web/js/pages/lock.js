import { t } from "/js/i18n.js";
import { h, Button } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { LOGO } from "/js/shell.js";
import { api, send, net } from "/js/api.js";
import { getAssertion, supported } from "/js/webauthn.js";
import { loginView } from "/js/pages/login.js";

// Locked session (auto-lock / "lock now"): Face ID reopens it; the password+code login is always available as a fallback.
export function lockView(onUnlocked) {
  const err = h("div", { class: "err", role: "alert" });
  const wrap = h("div", { class: "authwrap" });
  const unlock = async () => {
    err.textContent = "";
    try {
      const o = await api("/api/auth/unlock/options"); if (!o.ok) { err.textContent = t("lock.1"); return; }
      const a = await getAssertion(await o.json());
      const r = await send("POST", "/api/auth/unlock", a);
      if (r.ok) { wrap.remove(); onUnlocked(); } else err.textContent = t("lock.2");
    } catch { err.textContent = t("lock.3"); }
  };
  const card = h("div", { class: "authcard" }, LOGO(), h("h1", {}, t("lock.4")), h("div", { class: "tag" }, t("lock.5")),
    supported() ? Button({ label: t("lock.6"), icon: "lock", variant: "primary", size: "lg", onclick: unlock }) : null, err,
    Button({ label: t("lock.7"), variant: "ghost", onclick: async () => { await send("POST", "/api/auth/logout"); loginView(onUnlocked); } }));
  wrap.append(card);
  document.body.append(wrap);
  if (supported()) setTimeout(unlock, 350);
}
