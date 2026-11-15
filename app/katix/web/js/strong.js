// REQ-005: Face ID instead of typing codes. Every helper returns null/false on ANY problem (unsupported, cancelled, not enrolled) so the caller falls back to the code dialog.
import { api, send } from "/js/api.js";
import { supported, getAssertion } from "/js/webauthn.js";

const FLAG = "katix_has_passkey";
export const hasPasskeyFlag = () => { try { return localStorage.getItem(FLAG) === "1"; } catch { return false; } };
export const setPasskeyFlag = (v) => { try { v ? localStorage.setItem(FLAG, "1") : localStorage.removeItem(FLAG); } catch { /* private mode */ } };

// Web step-up: opens the short window (security.stepup_minutes) in which sensitive settings need no code.
export async function faceStepup() {
  if (!supported() || !hasPasskeyFlag()) return false;
  try {
    const o = await api("/api/auth/stepup/options");
    if (!o.ok) return false;
    const r = await send("POST", "/api/auth/stepup", await getAssertion(await o.json()));
    return r.ok;
  } catch { return false; }
}

let cache = { t: 0, v: null };
export async function hostStatus(force = false) {
  if (!force && cache.v && Date.now() - cache.t < 30000) return cache.v;
  try { const r = await api("/api/hostpk/status"); cache = { t: Date.now(), v: r.ok ? await r.json() : {} }; } catch { cache = { t: Date.now(), v: {} }; }
  return cache.v;
}
// An assertion over a challenge issued by the HOST SERVICE (executor|manager) for exactly this action; verified there. body: {kind, id?, changes?, name?}
export async function hostAssertion(svc, body) {
  if (!supported()) return null;
  try {
    const st = await hostStatus();
    if (!st[svc] || !st[svc].count) return null;
    const r = await send("POST", `/api/hostpk/${svc}/challenge`, body);
    if (!r.ok) return null;
    return await getAssertion(await r.json());
  } catch { return null; }
}
