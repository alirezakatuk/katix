import { t } from "/js/i18n.js";
// Persian labels for the audit log and friendly device names for sessions (the API returns raw event names and user-agent strings).
export const EVENT_FA = {
  login_ok: t("labels.1"), login_failed: t("labels.2"), login_locked: t("labels.3"), logout: t("labels.4"), logout_all: t("labels.5"),
  setting_changed: t("labels.6"), setting_reset: t("labels.7"), totp_check_failed: t("labels.8"), stepup_ok: t("labels.9"), totp_reenrolled: t("labels.10"),
  password_changed: t("labels.11"), password_reset: t("labels.12"), recovery_codes_generated: t("labels.13"), owner_init: t("labels.14"), owner_setup_done: t("labels.15"),
  setup_link_issued: t("labels.16"), setup_bad_token: t("labels.17"), passkey_registered: t("labels.18"), passkey_deleted: t("labels.19"), passkey_login_failed: t("labels.20"),
  unlocked_with_passkey: t("labels.21"), unlock_failed: t("labels.22"), hostpk_imported: t("labels.23"), hostpk_removed: t("labels.24"),
  enroll_revealed: t("labels.25"), approval_proposed: t("labels.26"), approval_denied: t("labels.27"), approval_executed: t("labels.28"), approval_failed: t("labels.29"),
  executor_policy_changed: t("labels.30"), panic_on: t("labels.31"), panic_off: t("labels.32"), backup_created: t("labels.33"), backup_downloaded: t("labels.34"), data_wiped: t("labels.35"),
  content_approved: t("labels.36"), content_published: t("labels.37"), push_subscribed: t("labels.38"), push_revoked: t("labels.39"), vapid_rotated: t("labels.40"),
  tool_call: t("labels.41"), unauthorized_update_dropped: t("labels.42"), manager_job_start: t("labels.43"), manager_stepup: t("labels.44"), manager_approve: t("labels.45"), manager_reject: t("labels.46"),
};
export const ACTOR_FA = { owner: t("labels.47"), system: t("labels.48"), anon: t("labels.49"), cli: t("labels.50"), brain: "Katix", automation: t("labels.51"), import: t("labels.52") };
const REASON_FA = { wrong: t("labels.53"), replayed: t("labels.54"), expired: t("labels.55"), format: t("labels.56"), other_entry: t("labels.57") };
const FACTOR_FA = { passkey: "Face ID", totp: t("labels.58"), "password+totp": t("labels.59") };

export function detailFa(ev, raw, keyLabel = (k) => k) {
  let d = raw; if (typeof raw === "string") { try { d = JSON.parse(raw); } catch { return ""; } }
  if (!d || typeof d !== "object") return "";
  const out = [];
  if (d.key) out.push(keyLabel(d.key));
  if (d.keys && d.keys.length) out.push(d.keys.map(keyLabel).join(t("labels.60")));
  if (d.reason) out.push(REASON_FA[d.reason] || d.reason);
  if (d.factor) out.push(FACTOR_FA[d.factor] || d.factor);
  if (d.action) out.push(d.action);
  if (d.name) out.push(d.name);
  if (d.status && ev.startsWith("approval")) out.push(d.status);
  if (d.via) out.push(d.via === "web" ? t("labels.61") : d.via === "telegram" ? t("labels.62") : d.via);
  return out.filter(Boolean).slice(0, 3).join(" · ");
}

// "iPhone · Safari", "iPhone · برنامه‌ی نصب‌شده", "Mac · Chrome", …  An installed iOS web app has no "Safari/" token in its user agent.
export function deviceName(ua) {
  ua = String(ua || "");
  if (!ua) return t("labels.63");
  const os = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? t("labels.64") : /Macintosh/.test(ua) ? "Mac" : /Windows/.test(ua) ? t("labels.65") : /Linux/.test(ua) ? t("labels.66") : "";
  const ios = /iPhone|iPad/.test(ua);
  const app = ios && /AppleWebKit/.test(ua) && !/Safari\//.test(ua);
  const br = app ? t("labels.67") : /CriOS|Chrome\//.test(ua) && !/Edg\//.test(ua) ? "Chrome" : /FxiOS|Firefox\//.test(ua) ? "Firefox" : /Edg\//.test(ua) ? "Edge" : /Safari\//.test(ua) ? "Safari" : /AppleWebKit/.test(ua) ? t("labels.68") : "";
  const out = [os, br].filter(Boolean).join(" · ");
  return out || t("labels.63");
}
