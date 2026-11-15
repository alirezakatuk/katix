import { api, jget } from "/js/api.js";
import { applyTheme } from "/js/theme.js";
import { setTz, setCalendar } from "/js/fmt.js";
import { followServer } from "/js/i18n.js";
import { setBadge } from "/js/push.js";

export const store = { cfg: null, unread: 0, state: "ok", subs: new Set() };
export const subscribe = (fn) => { store.subs.add(fn); return () => store.subs.delete(fn); };
const notify = () => store.subs.forEach((f) => f(store));
export async function loadCfg() {
  store.cfg = await jget("/api/ui/config", store.cfg);
  if (store.cfg) { applyTheme(store.cfg.ui); setTz(store.cfg.timezone); setCalendar(store.cfg.calendar); followServer(store.cfg.language); }
  notify();
  return store.cfg;
}
export async function pollState() {
  const d = await jget("/api/dashboard");
  if (d) {
    store.unread = d.now.unread;
    store.state = store.cfg && store.cfg.panic ? "panic" : d.systems && d.systems.fail ? "bad" : "ok";
    store.alerts = d.now.open_alerts; store.approvals = d.now.pending_approvals;
    if (store.cfg && store.cfg.push_badge) setBadge(d.now.badge || 0);
  }
  notify();
}
export const moduleOn = (m) => !m || (store.cfg && store.cfg.modules[m]);
