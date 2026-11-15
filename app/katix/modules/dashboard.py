from katix.i18n import tr
import os
"""Aggregates everything the Today page shows in one cheap call (database only: no executor, no model)."""
import json
import re
from datetime import date, datetime, timedelta, timezone

from ..core import settings as ST
from ..core.jalali import fmt_utc, format_date, now_tehran, parse_utc, to_persian_digits as fa, tz
from . import health as H
from . import productivity as P

PARTS = [(5, "صبح بخیر"), (12, "ظهر بخیر"), (16, "عصر بخیر"), (19, "شب بخیر")]


def greeting(S):
    t = now_tehran()
    part = tr("شب بخیر")
    for h, label in PARTS:
        if t.hour >= h:
            part = tr(label)
    if t.hour < 5:
        part = tr("شب بخیر")
    name = S.get("owner.name")
    return {"line": part + ((tr("، ") + name) if name else ""), "date_fa": format_date(t.date()), "time": fa(t.strftime("%H:%M")), "hour": t.hour}


def _num(rx, text, cast=float):
    m = re.search(rx, text or "")
    return cast(m.group(1)) if m else None


def systems(con):
    rows = con.execute("SELECT * FROM checks WHERE enabled=1 ORDER BY id").fetchall()
    out = {"checks": [{"id": c["id"], "name": c["name"], "kind": c["kind"], "state": c["state"], "detail": c["last_detail"]} for c in rows],
           "ok": sum(c["state"] == "ok" for c in rows), "fail": sum(c["state"] == "fail" for c in rows), "unknown": sum(c["state"] == "unknown" for c in rows)}
    by = {c["kind"]: c for c in rows}
    out["disk_pct"] = _num(r"(\d+)%", by["disk"]["last_detail"], int) if "disk" in by else None
    out["mem_free_mb"] = _num(r"(\d+)MB", by["memory"]["last_detail"], int) if "memory" in by else None
    out["load1"] = _num(r"([\d.]+)", by["load"]["last_detail"]) if "load" in by else None
    out["containers"] = by["containers_all"]["last_detail"] if "containers_all" in by else None
    since = fmt_utc(datetime.now(timezone.utc) - timedelta(hours=24))
    buckets = {}
    for r in con.execute("SELECT ts, ok FROM check_results WHERE ts>? AND ok IS NOT NULL", (since,)):
        h = r["ts"][:13]
        b = buckets.setdefault(h, [0, 0])
        b[0] += r["ok"]
        b[1] += 1
    now = datetime.now(timezone.utc)
    keys = [(now - timedelta(hours=i)).strftime("%Y-%m-%dT%H") for i in range(23, -1, -1)]
    out["spark"] = [round(100 * buckets[k][0] / buckets[k][1]) if k in buckets else None for k in keys]
    out["open_alerts"] = con.execute("SELECT COUNT(*) FROM alerts WHERE resolved_at IS NULL").fetchone()[0]
    return out


def orders(con):
    evs = con.execute("SELECT ts, data FROM events WHERE type='order.new' ORDER BY id DESC LIMIT 400").fetchall()
    today = now_tehran().date()
    days = {(today - timedelta(days=i)): 0 for i in range(6, -1, -1)}
    for e in evs:
        d = parse_utc(e["ts"]).astimezone(tz()).date()
        if d in days:
            days[d] += 1
    last = json.loads(evs[0]["data"]) if evs else None
    return {"today": days[today], "week": [{"day": d.isoformat(), "label": format_date(d, False).split(" ")[0], "count": n} for d, n in days.items()],
            "week_total": sum(days.values()), "last": last, "last_ts": evs[0]["ts"] if evs else None}


def setup_checklist(app, con, S):
    """First-run guidance: what is not configured yet, in Persian, with the setting to open. `required` ones block the core experience."""
    def n(sql):
        return con.execute(sql).fetchone()[0]
    claude = bool(S.get("brain.claude_token") or os.environ.get("CLAUDE_CODE_OAUTH_TOKEN"))
    items = [
        {"key": "claude", "required": True, "done": claude, "title": tr("اتصال به Claude"), "text": tr("بدون توکن، گفتگو و گزارش‌های هوشمند کار نمی‌کنند (بقیه‌ی بخش‌ها کار می‌کنند)."), "link": "#/settings/brain", "action": tr("وارد کردن توکن")},
        {"key": "faceid", "required": False, "done": n("SELECT COUNT(*) FROM passkeys") > 0, "title": "Face ID", "text": tr("با Face ID دیگر لازم نیست کد ۶ رقمی بزنید؛ ورود و تأیید کارها با یک نگاه."), "link": "#/settings/account", "action": tr("راه‌اندازی Face ID")},
        {"key": "push", "required": False, "done": n("SELECT COUNT(*) FROM push_subscriptions") > 0, "title": tr("اعلان روی گوشی"), "text": tr("برای یادآوری و هشدار فوری؛ برنامه باید از صفحه‌ی اصلی باز شود."), "link": "#/settings/push", "action": tr("روشن کردن اعلان")},
        {"key": "telegram", "required": False, "done": bool(S.get("telegram.bot_token") and S.get("telegram.owner_id")), "title": tr("ربات تلگرام"), "text": tr("گفتگو و تأیید کارها از تلگرام (اختیاری)."), "link": "#/settings/telegram", "action": tr("اتصال تلگرام")},
        {"key": "news", "required": False, "done": n("SELECT COUNT(*) FROM news_sources") > 0, "title": tr("منبع‌های خبر"), "text": tr("چند کانال یا فید اضافه کنید تا چکیده‌ی روزانه ساخته شود."), "link": "#/news", "action": tr("افزودن منبع")},
        {"key": "monitor", "required": False, "done": n("SELECT COUNT(*) FROM checks") > 0, "title": tr("پایش سرویس‌ها"), "text": tr("چند بررسی ساده (سایت، گواهی، دیسک) اضافه کنید."), "link": "#/monitor", "action": tr("بررسی پیشنهادی")},
        {"key": "orders", "required": False, "done": bool(S.get("monitoring.orders_enabled") and S.get("monitoring.orders_url")), "title": tr("سفارش‌های فروشگاه"), "text": tr("آدرس منبع سفارش‌ها را بدهید تا سفارش تازه فوری اعلام شود (اختیاری)."), "link": "#/settings/monitoring", "action": tr("تنظیم منبع")},
    ]
    return {"items": items, "pending_required": sum(1 for i in items if i["required"] and not i["done"]), "pending": sum(1 for i in items if not i["done"])}


def build(app):
    con, S = app.state.db, ST.current()
    on = lambda m: S.get(f"modules.{m}.enabled")
    d = {"greeting": greeting(S), "cards": S.get("ui.dashboard_cards")}
    rem = P.list_reminders(con)
    now = {"next_reminder": rem[0] if rem else None,
           "pending_approvals": con.execute("SELECT COUNT(*) FROM approvals WHERE status='pending'").fetchone()[0] if on("servers") else 0,
           "open_alerts": con.execute("SELECT COUNT(*) FROM alerts WHERE resolved_at IS NULL").fetchone()[0] if on("monitoring") else 0,
           "unread": con.execute("SELECT COUNT(*) FROM notifications WHERE read=0").fetchone()[0], "badge": app.state.push.badge_count()}
    dig = con.execute("SELECT * FROM news_digests ORDER BY id DESC LIMIT 1").fetchone() if on("news") else None
    now["digest_today"] = bool(dig and dig["period_key"] == now_tehran().date().isoformat())
    d["now"] = now
    d["setup"] = setup_checklist(app, con, S)
    if on("tasks"):
        tasks = P.list_tasks(con, "open", limit=200)
        end_today = fmt_utc(datetime.combine(now_tehran().date() + timedelta(days=1), datetime.min.time(), tzinfo=tz()))
        today = [t for t in tasks if t["due_at"] and t["due_at"] < end_today]
        d["tasks"] = {"items": (today + [t for t in tasks if t not in today])[:8], "today": len(today), "open": len(tasks),
                      "done_today": con.execute("SELECT COUNT(*) FROM tasks WHERE status='done' AND done_at>=?", (fmt_utc(datetime.combine(now_tehran().date(), datetime.min.time(), tzinfo=tz())),)).fetchone()[0]}
    d["systems"] = systems(con) if on("monitoring") else None
    d["business"] = orders(con) if on("monitoring") and (S.get("monitoring.orders_enabled") or con.execute("SELECT 1 FROM events WHERE type='order.new' LIMIT 1").fetchone()) else None
    d["goals"] = P.list_goals(con, "active")[:4] if on("goals") else None
    d["health"] = H.day_summary(con, H.today_key()) if on("health") else None
    d["news"] = ({"lines": [ln.strip("-• ").strip() for ln in dig["body"].splitlines() if ln.strip()][:6], "count": dig["item_count"], "period": dig["period_key"], "created_at": dig["created_at"]}
                 if dig else None)
    rep = con.execute("SELECT id,kind,period_key,body,created_at FROM reports ORDER BY id DESC LIMIT 1").fetchone() if on("reports") else None
    d["report"] = {"id": rep["id"], "kind": rep["kind"], "period": rep["period_key"], "excerpt": rep["body"][:220], "created_at": rep["created_at"]} if rep else None
    b = app.state.brain_service.budget_state()
    week = {}
    for r in con.execute("SELECT substr(ts,1,10) d, COUNT(*) n FROM brain_calls WHERE ts>? GROUP BY d", (fmt_utc(datetime.now(timezone.utc) - timedelta(days=7)),)):
        week[r["d"]] = r["n"]
    today = now_tehran().date()
    d["brain"] = {**b, "week": [week.get((today - timedelta(days=i)).isoformat(), 0) for i in range(6, -1, -1)]}
    return d
