"""Delivers messages to the owner according to the routing matrix, quiet hours, the panic switch and cross-channel de-duplication.
Channels: web (stored), push (Web Push to the phone), telegram. Push first; Telegram only if push did not reach a device, or as a
delayed escalation for critical items nobody opened."""
from datetime import datetime, timedelta, timezone

from . import registry as R
from .db import utcnow
from .jalali import fmt_utc, tz
from .settings import current


def in_quiet_hours(S, now_utc=None):
    if not S.get("quiet.enabled"):
        return False
    t = (now_utc or datetime.now(timezone.utc)).astimezone(tz()).strftime("%H:%M")
    a, b = S.get("quiet.start"), S.get("quiet.end")
    return (a <= t < b) if a <= b else (t >= a or t < b)


class Notifier:
    def __init__(self, con, telegram_getter=lambda: None, push_getter=lambda: None):
        self.con, self.tg, self.push = con, telegram_getter, push_getter

    async def send_telegram_only(self, text, buttons=None, kind="info", now_utc=None):
        S = current()
        tg = self.tg()
        if tg is None or not S.get("modules.telegram.enabled") or S.get("system.panic"):
            return False
        sev = R.SEVERITY.get(kind, "normal")
        if in_quiet_hours(S, now_utc) and not (sev == "critical" and S.get("quiet.allow_critical")):
            return False
        try:
            await tg.send_message(text, buttons=buttons)
            return True
        except Exception:
            return False

    async def notify(self, kind, text, buttons=None, now_utc=None, *, title=None, link=None, tag=None, actions=None):
        """Returns True when it was delivered to Telegram."""
        S = current()
        sev = R.SEVERITY.get(kind, "normal")
        mod = R.KIND_MODULE.get(kind)
        if mod and not S.get(f"modules.{mod}.enabled"):
            return None                                           # the section is switched off: nothing is created, nothing is sent
        channels = S.get("notify.routing").get(kind) or []
        nid = self.con.execute("INSERT INTO notifications(ts,kind,text,title,link,tag,read) VALUES (?,?,?,?,?,?,?)",
                               (utcnow(), kind, text, title, link, tag, 0 if "web" in channels else 1)).lastrowid
        if S.get("system.panic"):
            return False
        quiet = in_quiet_hours(S, now_utc) and not (sev == "critical" and S.get("quiet.allow_critical"))
        pushed = 0
        push = self.push()
        if "push" in channels and push is not None and S.get("push.enabled") and not quiet and push.has_devices():
            if kind == "info" and S.get("push.digest_low"):
                self.con.execute("INSERT INTO push_queue(ts,kind,title,text,link) VALUES (?,?,?,?,?)", (utcnow(), kind, title or "", text, link or ""))
                pushed = 1                                           # accepted into the digest: counts as "will reach the phone"
            else:
                pushed = await push.notify(nid, kind, title or "", text, link, tag, actions)
        elif "push" in channels and push is not None and S.get("push.enabled") and quiet and kind == "info" and S.get("push.digest_low") and push.has_devices():
            self.con.execute("INSERT INTO push_queue(ts,kind,title,text,link) VALUES (?,?,?,?,?)", (utcnow(), kind, title or "", text, link or ""))
        if "telegram" not in channels:
            return False
        if pushed and S.get("push.dedupe_telegram"):
            after = S.get("push.escalate_after_min")
            if sev == "critical" and after > 0:                     # nobody opened it within N minutes -> also Telegram
                self.con.execute("INSERT INTO escalations(notification_id,channel,due_at,text) VALUES (?,?,?,?)",
                                 (nid, "telegram", fmt_utc((now_utc or datetime.now(timezone.utc)) + timedelta(minutes=after)), text))
                return False
            if not (sev == "critical" and after == 0):
                return False
        if quiet:
            return False
        return await self.send_telegram_only(text, buttons, kind, now_utc)
