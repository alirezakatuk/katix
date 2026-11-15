// Page side of Web Push: capability detection, the enable flow (must run from a user gesture), device registration.
import { t } from "/js/i18n.js";
import { api, send, jget } from "/js/api.js";
import { put, get, del } from "/js/idb.js";

export function platform() {
  const ua = navigator.userAgent || "";
  const ios = /iPhone|iPad|iPod/.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const android = /Android/.test(ua);
  const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const supported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  return { ios, android, standalone, supported, secure: window.isSecureContext };
}
// `serviceWorker.ready` never settles when no worker is registered/active (headless WebKit, first load, blocked SW): never await it bare.
const swReady = (ms = 2500) => Promise.race([navigator.serviceWorker.ready, new Promise((_, rej) => setTimeout(() => rej(new Error("sw_not_ready")), ms))]);
const FLAG = "katix_push_on";
const flag = () => { try { return localStorage.getItem(FLAG) === "1"; } catch { return false; } };
const setFlag = (v) => { try { v ? localStorage.setItem(FLAG, "1") : localStorage.removeItem(FLAG); } catch { /* private mode */ } };
export async function pushState() {
  const p = platform();
  let sub = null, reg = null;
  // PushManager.getSubscription() blocks the main thread in headless desktop WebKit (found by the screenshot run). So it is only called when this device was
  // enabled before (flag) or is an installed iOS app; elsewhere the page shows "not enabled" and the enable button performs the real check on a user gesture.
  const probe = p.supported && (flag() || (p.ios && p.standalone));
  if (probe) { try { reg = await swReady(); sub = await reg.pushManager.getSubscription(); } catch { /* not ready */ } }
  // iOS: push only works for a PWA added to the Home Screen (16.4+), opened from its icon
  const needInstall = p.ios && !p.standalone;
  return { ...p, permission: "Notification" in window ? Notification.permission : "denied", subscribed: !!sub, needInstall, reg, sub };
}
const urlB64 = (s) => { const raw = atob(s.replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from(raw, (c) => c.charCodeAt(0)); };
export async function enablePush(deviceName) {
  const st = await pushState();
  if (!st.supported) throw Object.assign(new Error("unsupported"), { code: "unsupported" });
  if (st.needInstall) throw Object.assign(new Error("install"), { code: "needInstall" });
  const perm = await Notification.requestPermission();                  // called from a click handler: required on iOS
  if (perm !== "granted") throw Object.assign(new Error("denied"), { code: perm });
  const { public_key } = await (await api("/api/push/key")).json();
  const reg = await swReady(8000);
  let sub = await reg.pushManager.getSubscription();
  if (sub) { const cur = new Uint8Array(sub.options.applicationServerKey || []); const want = urlB64(public_key); if (cur.length !== want.length || cur.some((v, i) => v !== want[i])) { await sub.unsubscribe(); sub = null; } }
  sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlB64(public_key) });
  const r = await send("POST", "/api/push/subscribe", { subscription: sub.toJSON(), name: deviceName || guessName() });
  if (!r.ok) throw Object.assign(new Error("server"), { code: "server", res: r });
  const j = await r.json();
  await put("kv", "device_token", j.token); await put("kv", "vapid_key", public_key); await put("kv", "device_id", j.id);   // the service worker reads these to re-subscribe
  setFlag(true);
  return j;
}
export async function disablePush() {
  const st = await pushState();
  const id = await get("kv", "device_id");
  if (st.sub) await st.sub.unsubscribe();
  if (id) await send("DELETE", "/api/push/devices/" + id);
  await del("kv", "device_token"); await del("kv", "device_id");
  setFlag(false);
}
export function guessName() {
  const ua = navigator.userAgent;
  const dev = /iPhone/.test(ua) ? t("push.1") : /iPad/.test(ua) ? t("push.2") : /Android/.test(ua) ? t("push.3") : /Windows/.test(ua) ? t("labels.65") : /Mac/.test(ua) ? t("push.4") : t("push.5");
  const br = /Edg\//.test(ua) ? "Edge" : /Firefox/.test(ua) ? "Firefox" : /Chrome/.test(ua) ? "Chrome" : /Safari/.test(ua) ? "Safari" : "";
  return `${dev}${br ? " · " + br : ""}`;
}
export async function setBadge(n) { try { if ("setAppBadge" in navigator) { n ? await navigator.setAppBadge(n) : await navigator.clearAppBadge(); } } catch { /* unsupported */ } }
