// Notification action deep links (…?do=rem_snooze&id=5): executed HERE, by the opened app with the user's session — never by the service worker.
import { t } from "/js/i18n.js";
import { send } from "/js/api.js";
import { toast } from "/js/ui.js";

export async function runDo(q, page, params) {
  if (q.l && q.t) { try { await fetch("/api/push/ack", { method: "POST", credentials: "omit", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: Number(q.l), token: q.t, event: "clicked" }) }); } catch { /* offline */ } }
  if (!q.do && !(q.l && q.t)) return;
  if (!q.do) { const rest0 = new URLSearchParams(Object.entries(q).filter(([k]) => k !== "l" && k !== "t")).toString(); history.replaceState(null, "", `${location.pathname}#/${[page, ...params].join("/")}${rest0 ? "?" + rest0 : ""}`); return; }
  const id = Number(q.id || 0);
  try {
    if (q.do === "rem_done") toast(t("actions.1"));
    else if (q.do === "rem_snooze") { const r = await send("POST", `/api/reminders/${id}/snooze`, { minutes: 60 }); toast(r.ok ? t("actions.2") : t("actions.3"), r.ok ? "ok" : "bad"); }
    else if (q.do === "ack") { await send("POST", `/api/notifications/${id}/read`); toast(t("actions.4")); }
    else if (q.do === "speak") sessionStorage.setItem("katix_speak", "1");
  } finally {
    const rest = new URLSearchParams(Object.entries(q).filter(([k]) => !["do", "id", "l", "t"].includes(k))).toString();
    history.replaceState(null, "", `${location.pathname}#/${[page, ...params].join("/")}${rest ? "?" + rest : ""}`);
  }
}
