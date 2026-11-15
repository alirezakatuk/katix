// REQ-005 guided enrolment: "راه‌اندازی Face ID" = create the passkey, then register it with the executor and the manager (each asks its own code ONCE).
import { t as tt } from "/js/i18n.js";
import { h, Card, Button, Badge, toast, totpDialog, withTotp } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send, errOf } from "/js/api.js";
import { createCredential, getAssertion, supported } from "/js/webauthn.js";
import { hostStatus, setPasskeyFlag, hostAssertion } from "/js/strong.js";

const SVC = { executor: ["Katix executor", tt("faceid.1")], manager: ["Katix manager", tt("faceid.2")] };

async function createAppPasskey() {
  const r0 = await withTotp("POST", "/api/auth/passkeys/options", {});
  if (!r0.ok) { toast(await errOf(r0), "bad"); return false; }
  const cred = await createCredential(await r0.json());
  const r = await send("POST", "/api/auth/passkeys/register", { ...cred, name: /iPhone|iPad/.test(navigator.userAgent) ? "iPhone" : tt("faceid.3") });
  if (!r.ok) { toast(await errOf(r), "bad"); return false; }
  setPasskeyFlag(true);
  return true;
}
async function importTo(svc, pid) {
  const c = await send("POST", `/api/hostpk/${svc}/import-challenge`, { passkey_id: pid });
  if (!c.ok) { toast(await errOf(c), "bad"); return false; }
  const asr = await getAssertion(await c.json());
  const code = await totpDialog(tt("faceid.4", { p0: SVC[svc][0] }), tt("faceid.5"), svc);
  if (!code) return false;
  const r = await send("POST", `/api/hostpk/${svc}/import`, { passkey_id: pid, code, assertion: asr });
  if (!r.ok) { toast(await errOf(r), "bad"); return false; }
  return true;
}

export function FaceIdSetup() {
  const body = h("div", { class: "col" });
  const draw = async () => {
    const pks = await jget("/api/auth/passkeys", []);
    const st = await hostStatus(true);
    const have = pks.length > 0;
    const rows = [[have, tt("faceid.6"), tt("faceid.7"), null]].concat(Object.keys(SVC).map((k) => [!!(st[k] && st[k].count), SVC[k][0], SVC[k][1], st[k] && st[k].available === false ? tt("faceid.8") : null]));
    const all = rows.every((r) => r[0]);
    body.replaceChildren(
      h("div", { class: "list" }, rows.map(([ok, t, d, note]) => h("div", { class: "li" }, h("span", { class: "badge " + (ok ? "ok" : note ? "bad" : "warn") }, icon(ok ? "check" : "lock")), h("div", { class: "grow" }, h("b", {}, t), h("div", { class: "muted", style: { fontSize: "var(--fs-cap)" } }, d)), note ? Badge(note, "bad") : null))),
      all ? h("div", { class: "badge ok" }, tt("faceid.9")) : Button({ label: have ? tt("faceid.10") : tt("faceid.11"), icon: "lock", variant: "primary", onclick: async () => {
        try {
          if (!have && !(await createAppPasskey())) return draw();
          const list = await jget("/api/auth/passkeys", []); const pid = list[list.length - 1].id;
          for (const k of Object.keys(SVC)) { const s2 = (await hostStatus(true))[k]; if (s2 && s2.available !== false && !s2.count) { if (!(await importTo(k, pid))) break; } }
          const fin = await hostStatus(true);
          toast(Object.keys(SVC).every((k) => fin[k] && fin[k].count) ? tt("faceid.12") : tt("faceid.13"));
        } catch { toast(tt("faceid.14"), "warn"); }
        draw();
      } }),
      supported() ? null : h("small", { class: "faint" }, tt("faceid.15")));
  };
  draw();
  return Card({ title: tt("faceid.11"), icon: "lock", desc: tt("faceid.16") }, body);
}
