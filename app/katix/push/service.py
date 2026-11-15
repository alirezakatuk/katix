"""Push delivery: subscriptions, payload building (privacy mode, badge), sending with retries, 410 cleanup, delivery log, escalation + digest jobs."""
from katix.i18n import tr, lang
import asyncio
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

import httpx

from ..core import registry as R
from ..core import settings as ST
from ..core.db import utcnow
from ..core.jalali import fmt_utc, to_persian_digits as fa
from . import webpush as W

URGENCY = {"alert": "high", "approval": "high", "reminder": "high", "order": "normal", "report": "low", "info": "very-low"}
TITLE = {"alert": "هشدار", "approval": "درخواست تأیید", "reminder": "یادآوری", "order": "سفارش جدید", "report": "گزارش", "info": "اطلاع"}
BACKOFF = (1, 4, 15)


def platform_of(ua: str) -> str:
    u = (ua or "").lower()
    return "ios" if ("iphone" in u or "ipad" in u) else "android" if "android" in u else "desktop"


class PushService:
    def __init__(self, app):
        self.app, self.sleep = app, asyncio.sleep
        self.client_factory = lambda: httpx.AsyncClient(timeout=15)      # tests replace with a MockTransport client

    # ---- keys
    def vapid_private(self):
        S = ST.current()
        k = S.get("push.vapid_private")
        if not k:
            k = W.generate_vapid_private()
            S.apply({"push.vapid_private": k}, actor="system", totp_ok=True)
        return k

    def public_key(self):
        return W.public_key_b64u(self.vapid_private())

    def rotate_key(self):
        """New VAPID key: every existing subscription is bound to the old key and becomes invalid -> removed; devices re-subscribe."""
        con = self.app.state.db
        ST.current().apply({"push.vapid_private": W.generate_vapid_private()}, actor="owner", totp_ok=True)
        n = con.execute("DELETE FROM push_subscriptions").rowcount
        return n

    def ack_token(self, log_id):
        return hmac.new(self.vapid_private().encode(), f"ack:{log_id}".encode(), hashlib.sha256).hexdigest()[:32]

    # ---- subscriptions
    def subscribe(self, sub: dict, name: str, ua: str):
        con = self.app.state.db
        ep, keys = sub.get("endpoint", ""), sub.get("keys") or {}
        if not W.endpoint_allowed(ep):
            raise W.PushError("host_not_allowed", tr("این سرویس اعلان پشتیبانی نمی‌شود."))
        try:
            if len(W.unb64u(keys["p256dh"])) != 65 or len(W.unb64u(keys["auth"])) != 16:
                raise ValueError
        except Exception:
            raise W.PushError("bad_subscription", tr("کلیدهای اشتراک نامعتبر است."))
        token = secrets.token_urlsafe(24)
        th = hashlib.sha256(token.encode()).hexdigest()
        now = utcnow()
        con.execute("INSERT INTO push_subscriptions(endpoint,p256dh,auth,name,ua,platform,token_hash,created_at,last_seen) VALUES (?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth, name=excluded.name, ua=excluded.ua, token_hash=excluded.token_hash, last_seen=excluded.last_seen, fail_count=0",
                    (ep, keys["p256dh"], keys["auth"], (name or tr("دستگاه"))[:60], (ua or "")[:200], platform_of(ua), th, now, now))
        sid = con.execute("SELECT id FROM push_subscriptions WHERE endpoint=?", (ep,)).fetchone()[0]
        return sid, token

    def resubscribe(self, device_token: str, sub: dict):
        """pushsubscriptionchange: the service worker proves possession of the device token (no session needed)."""
        con = self.app.state.db
        th = hashlib.sha256((device_token or "").encode()).hexdigest()
        row = con.execute("SELECT * FROM push_subscriptions WHERE token_hash=?", (th,)).fetchone()
        if not row:
            raise W.PushError("unknown_device")
        ep, keys = sub.get("endpoint", ""), sub.get("keys") or {}
        if not W.endpoint_allowed(ep):
            raise W.PushError("host_not_allowed")
        con.execute("UPDATE push_subscriptions SET endpoint=?, p256dh=?, auth=?, last_seen=?, fail_count=0 WHERE id=?", (ep, keys.get("p256dh", ""), keys.get("auth", ""), utcnow(), row["id"]))
        return row["id"]

    def devices(self):
        return [dict(r) | {"token_hash": None} for r in self.app.state.db.execute("SELECT id,name,platform,ua,created_at,last_seen,last_ok,fail_count FROM push_subscriptions ORDER BY id")]

    # ---- payload
    def badge_count(self):
        con = self.app.state.db
        now = utcnow()
        return (con.execute("SELECT COUNT(*) FROM approvals WHERE status='pending'").fetchone()[0] + con.execute("SELECT COUNT(*) FROM alerts WHERE resolved_at IS NULL").fetchone()[0]
                + con.execute("SELECT COUNT(*) FROM reminders WHERE sent_at IS NULL AND fire_at<=?", (now,)).fetchone()[0])

    @staticmethod
    def _with_params(url, **kw):
        base, _, frag = url.partition("#")
        q = "&".join(f"{k}={v}" for k, v in kw.items())
        return f"{base}#{frag}{'&' if '?' in frag else '?'}{q}"

    def payload(self, kind, title, body, link, tag, nid, actions, log_id=None, platform=""):
        S = ST.current()
        hide = S.get("push.hide_details")
        p = {"t": tr(TITLE[kind]) if hide and kind in TITLE else ("Katix" if hide else (title or (tr(TITLE[kind]) if kind in TITLE else "Katix"))), "b": tr("اعلان تازه — برای دیدن جزئیات برنامه را باز کنید") if hide else body[:240],
             "tag": tag or f"{kind}-{nid}", "u": link or "/#/today", "k": kind, "lg": lang(), "n": nid, "ri": kind == "alert",
             "bd": self.badge_count() if S.get("push.badge") else None, "a": [] if hide else [{"action": a[0], "title": a[1], "url": a[2]} for a in (actions or [])][:2]}
        if log_id:
            p["ack"], p["l"] = self.ack_token(log_id), log_id
        if platform == "ios":
            # Declarative Web Push (Safari 18.4+): the system shows the notification itself, which is the most reliable path on iPhone and does not
            # depend on a service-worker wake-up. There are no action buttons on iOS, so the notification opens a screen where the action is one tap.
            # Click tracking has no worker here: the app acknowledges from the navigate URL parameters (l = log id, t = HMAC token).
            nav = self._with_params(S.get("system.public_url").rstrip("/") + p["u"], l=log_id, t=p["ack"]) if log_id else S.get("system.public_url").rstrip("/") + p["u"]
            return {"web_push": 8030, "notification": {"title": p["t"], "body": p["b"], "lang": lang(), "dir": "rtl" if lang() == "fa" else "ltr", "navigate": nav, "silent": False,
                                                       "tag": p["tag"], "app_badge": p["bd"] if p["bd"] is not None else 0}}
        return p

    # ---- delivery
    async def _post(self, sub, plaintext, kind, tag):
        S = ST.current()
        ttl = S.get("push.ttl_hours") * 3600
        urg = URGENCY.get(kind, "normal")
        ttl = {"low": 3600, "very-low": 1800}.get(urg, ttl)
        headers, body = W.build_request(sub["endpoint"], plaintext, sub["p256dh"], sub["auth"], self.vapid_private(), S.get("system.public_url"), ttl=ttl, urgency=urg, topic=tag)
        last = None
        async with self.client_factory() as c:
            for i in range(len(BACKOFF) + 1):
                try:
                    r = await c.post(sub["endpoint"], content=body, headers=headers)
                    last = r.status_code
                except httpx.HTTPError:
                    last = 0
                if last in (200, 201, 202) or last in (400, 401, 403, 404, 410, 413):
                    return last
                if i < len(BACKOFF):
                    await self.sleep(BACKOFF[i])
        return last

    async def send_to(self, sub, kind, title, body, link, tag, nid, actions=None):
        con = self.app.state.db
        log_id = con.execute("INSERT INTO push_log(ts,sub_id,notif_id,kind,tag,status) VALUES (?,?,?,?,?,'sent')", (utcnow(), sub["id"], nid, kind, tag or "")).lastrowid
        try:
            status = await self._post(sub, json.dumps(self.payload(kind, title, body, link, tag, nid, actions, log_id, sub.get("platform", "")), ensure_ascii=False).encode(), kind, tag or f"{kind}-{nid}")
        except W.PushError as e:
            con.execute("UPDATE push_log SET status='failed', detail=? WHERE id=?", (e.code, log_id))
            return False
        if status in (200, 201, 202):
            con.execute("UPDATE push_log SET status='accepted', http_status=? WHERE id=?", (status, log_id))
            con.execute("UPDATE push_subscriptions SET last_ok=?, fail_count=0 WHERE id=?", (utcnow(), sub["id"]))
            return True
        if status in (404, 410):  # the push service says this subscription is gone: remove it
            con.execute("UPDATE push_log SET status='gone', http_status=? WHERE id=?", (status, log_id))
            con.execute("DELETE FROM push_subscriptions WHERE id=?", (sub["id"],))
            return False
        con.execute("UPDATE push_log SET status='failed', http_status=? WHERE id=?", (status, log_id))
        con.execute("UPDATE push_subscriptions SET fail_count=fail_count+1 WHERE id=?", (sub["id"],))
        return False

    async def notify(self, nid, kind, title, body, link=None, tag=None, actions=None):
        """Send to every registered device. Returns the number of devices that ACCEPTED the message."""
        subs = [dict(r) for r in self.app.state.db.execute("SELECT * FROM push_subscriptions")]
        res = await asyncio.gather(*[self.send_to(s, kind, title, body, link, tag, nid, actions) for s in subs]) if subs else []
        return sum(1 for x in res if x)

    def has_devices(self):
        return self.app.state.db.execute("SELECT COUNT(*) FROM push_subscriptions").fetchone()[0] > 0

    # ---- click/dismiss acknowledgement from the service worker (no session: HMAC token)
    def ack(self, log_id, token, event):
        if event not in ("clicked", "dismissed") or not hmac.compare_digest(token or "", self.ack_token(log_id)):
            raise W.PushError("bad_ack")
        con = self.app.state.db
        row = con.execute("SELECT * FROM push_log WHERE id=?", (log_id,)).fetchone()
        if not row:
            raise W.PushError("unknown")
        con.execute("INSERT INTO push_log(ts,sub_id,notif_id,kind,tag,status) VALUES (?,?,?,?,?,?)", (utcnow(), row["sub_id"], row["notif_id"], row["kind"], row["tag"], event))
        if event == "clicked" and row["notif_id"]:
            con.execute("UPDATE notifications SET read=1 WHERE id=?", (row["notif_id"],))
        return True

    def clicked(self, nid):
        return self.app.state.db.execute("SELECT 1 FROM push_log WHERE notif_id=? AND status='clicked'", (nid,)).fetchone() is not None


# ---------------------------------------------------------------- jobs
async def escalation_job(app, now=None):
    con = app.state.db
    now = fmt_utc(now or datetime.now(timezone.utc))
    for e in con.execute("SELECT * FROM escalations WHERE done=0 AND due_at<=?", (now,)).fetchall():
        con.execute("UPDATE escalations SET done=1 WHERE id=?", (e["id"],))
        n = con.execute("SELECT * FROM notifications WHERE id=?", (e["notification_id"],)).fetchone()
        if not n or n["read"] or app.state.push.clicked(e["notification_id"]):
            continue                                                       # the owner already saw it: do not ring again
        await app.state.notifier.send_telegram_only(e["text"] or n["text"], kind=n["kind"])


async def digest_job(app, now=None):
    from ..core.notifier import in_quiet_hours
    S = ST.current()
    con = app.state.db
    now = now or datetime.now(timezone.utc)
    rows = con.execute("SELECT * FROM push_queue ORDER BY id").fetchall()
    if not rows or in_quiet_hours(S, now) or S.get("system.panic") or not app.state.push.has_devices():
        return
    if (now - datetime.strptime(rows[0]["ts"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)) < timedelta(minutes=S.get("push.digest_minutes")):
        return
    n = len(rows)
    body = tr("، ").join((r["title"] or r["text"])[:40] for r in rows[:3]) + (tr(" و {p1} مورد دیگر", p1=fa(n - 3)) if n > 3 else "")
    nid = con.execute("INSERT INTO notifications(ts,kind,text,title,link,tag) VALUES (?,?,?,?,?,?)", (utcnow(), "info", body, tr("{p0} اعلان تازه", p0=fa(n)), "/#/today", "digest")).lastrowid
    con.execute("DELETE FROM push_queue")
    await app.state.push.notify(nid, "info", tr("{p0} اعلان تازه", p0=fa(n)), body, "/#/today", "digest")
