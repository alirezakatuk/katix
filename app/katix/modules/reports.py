"""Morning brief, nightly review, weekly summary.
Data gathering is plain code (sections registry, extended by later phases); the model only phrases it.
If the model is unavailable a deterministic Persian fallback is delivered, so a report is never silently skipped."""
from katix.i18n import tr
from datetime import datetime, timedelta, timezone

from ..core.db import utcnow
from ..core.jalali import (tz, fmt_utc, format_date, format_dt, now_tehran, tehran_local_to_utc,
                           to_persian_digits as fa, week_start)
from . import productivity as P

KINDS = ("morning", "night", "weekly")
# section providers: fn(con, kind, ctx) -> str | None. Later phases append (monitor, news, health ...).
SECTIONS = []

PROMPTS = {
    "morning": "گزارش صبحگاهی و برنامه امروز را بنویس: خلاصه وضعیت، مهم‌ترین کارهای امروز با اولویت‌بندی، یادآورها، و یک پیشنهاد کوتاه.",
    "night": "مرور شبانه روز را بنویس: چه انجام شد، چه ماند، و پیشنهاد برای فردا.",
    "weekly": "خلاصه هفتگی (هفته ایرانی، شنبه تا جمعه) را بنویس: دستاوردها، عقب‌افتاده‌ها، پیشرفت اهداف و پیشنهاد برای هفته بعد.",
}
STYLE = ("خروجی فارسی، کوتاه و خوانا، بدون نشانه‌گذاری مارک‌داون (بدون * و # و `)؛ فقط خط جدید، خط تیره برای فهرست و در صورت لزوم ایموجی. "
         "فقط از داده‌های داده‌شده استفاده کن و چیزی اختراع نکن.")


_WD = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
LENGTH_FA = {"short": "بسیار کوتاه (حداکثر ۶ خط)", "normal": "کوتاه و خوانا", "long": "کامل و با جزئیات بیشتر"}


def _S():
    from ..core.settings import current
    return current()


def get_times(con):
    return {k: _S().get(f"reports.{k}_time") for k in KINDS}


def _hm(s):
    h, m = s.split(":")
    return int(h), int(m)


def period_key(kind, now_t: datetime):
    d = now_t.date()
    return (week_start(d) if kind == "weekly" else d).isoformat()


def scheduled_utc(kind, now_t: datetime, times):
    h, m = _hm(times[kind])
    return tehran_local_to_utc(now_t.date(), h, m)


def reports_due(con, now_utc: datetime):
    """Which (kind, period_key) should be generated now. Pure over DB + settings + clock -> easy to time-travel in tests."""
    S = _S()
    if S.get("system.panic") or not S.get("modules.reports.enabled"):
        return []
    now_t = now_utc.astimezone(tz())
    times = get_times(con)
    due = []
    for kind in KINDS:
        if not S.get(f"reports.{kind}_enabled"):
            continue
        if kind == "weekly" and now_t.weekday() != _WD[S.get("reports.weekly_day")]:
            continue
        at = scheduled_utc(kind, now_t, times)
        if now_utc < at:
            continue
        if kind == "morning" and now_utc - at > timedelta(hours=S.get("reports.morning_max_late_h")):
            continue  # a 07:00 brief at 15:00 is noise
        pk = period_key(kind, now_t)
        if not con.execute("SELECT 1 FROM reports WHERE kind=? AND period_key=?", (kind, pk)).fetchone():
            due.append((kind, pk))
    return due


def _period_bounds(kind, pk):
    start_local = datetime.fromisoformat(pk).replace(tzinfo=tz())
    days = 7 if kind == "weekly" else 1
    return fmt_utc(start_local), fmt_utc(start_local + timedelta(days=days))


def gather(con, kind, pk):
    """Plain-code facts for the report, as readable Persian lines (also the fallback body). Section set/order is a setting."""
    s, e = _period_bounds(kind, pk)
    now = utcnow()
    open_tasks = P.list_tasks(con, "open")
    overdue = [t for t in open_tasks if t["due_at"] and t["due_at"] < (s if kind != "weekly" else now)]
    L = [tr("تاریخ: {p1}", p1=format_date(datetime.fromisoformat(pk).date()))]

    def sec_tasks():
        if kind == "morning":
            today = [t for t in open_tasks if t["due_at"] and s <= t["due_at"] < e]
            nodue = [t for t in open_tasks if not t["due_at"]]
            L.append(tr("وظایف امروز ({p1}): ", p1=fa(len(today))) + (tr("؛ ").join(f"{t['title']} ({format_dt(t['due_at'])[-5:]})" for t in today) or tr("ندارید")))
            if overdue:
                L.append(tr("عقب‌افتاده ({p1}): ", p1=fa(len(overdue))) + tr("؛ ").join(t["title"] for t in overdue[:8]))
            if nodue:
                L.append(tr("بدون موعد ({p1}): ", p1=fa(len(nodue))) + tr("؛ ").join(t["title"] for t in nodue[:6]))
        else:
            done = con.execute("SELECT title FROM tasks WHERE status='done' AND done_at>=? AND done_at<?", (s, e)).fetchall()
            L.append(tr("انجام‌شده ({p1}): ", p1=fa(len(done))) + (tr("؛ ").join(r[0] for r in done[:15]) or tr("هیچ")))
            L.append(tr("هنوز باز: {p1}", p1=fa(len(open_tasks))) + (tr("، عقب‌افتاده: {p1}", p1=fa(len(overdue))) if overdue else ""))
            if overdue:
                L.append(tr("عقب‌افتاده‌ها: ") + tr("؛ ").join(t["title"] for t in overdue[:8]))

    def sec_reminders():
        rem = [r for r in P.list_reminders(con) if s <= r["fire_at"] < e]
        L.append(tr("یادآورهای این بازه: ") + (tr("؛ ").join(f"{r['text']} ({r['fire_at_fa'][-5:]})" for r in rem) or tr("ندارید")))

    def sec_goals():
        goals = P.list_goals(con, "active")
        if goals:
            L.append(tr("اهداف: ") + tr("؛ ").join(tr("{title} ({p2}٪)", title=g['title'], p2=fa(g['progress'])) for g in goals[:8]))

    def sec_stats():
        created = con.execute("SELECT COUNT(*) FROM tasks WHERE created_at>=? AND created_at<?", (s, e)).fetchone()[0]
        L.append(tr("وظیفه‌های جدید ثبت‌شده: {p1}", p1=fa(created)))
        if kind == "weekly":
            notes = con.execute("SELECT COUNT(*) FROM notes WHERE created_at>=? AND created_at<?", (s, e)).fetchone()[0]
            L.append(tr("یادداشت‌های جدید: {p1}", p1=fa(notes)))

    def sec_monitoring():
        rows = con.execute("SELECT c.name, a.opened_at, a.resolved_at FROM alerts a JOIN checks c ON c.id=a.check_id "
                           "WHERE a.resolved_at IS NULL OR a.opened_at>=? ORDER BY a.id DESC LIMIT 10", (s,)).fetchall()
        opn = [r["name"] for r in rows if not r["resolved_at"]]
        L.append(tr("پایش: ") + ((tr("مشکل باز: ") + tr("؛ ").join(opn)) if opn else tr("همه چیز سالم")) +
                 (tr(" — {p1} هشدار در این بازه برطرف شد", p1=fa(len(rows) - len(opn))) if len(rows) > len(opn) else ""))

    def sec_orders():
        n = con.execute("SELECT COUNT(*) FROM events WHERE type='order.new' AND ts>=? AND ts<?", (s, e)).fetchone()[0]
        if n or con.execute("SELECT 1 FROM kv_state WHERE key='orders_sig'").fetchone():
            L.append(tr("سفارش‌های جدید در این بازه: {p1}", p1=fa(n)))

    def sec_news():
        from .news import latest_digest
        d = latest_digest(con)
        if d:
            L.append(tr("چکیده خبر امروز: ") + d["body"][:600].replace("\n", " "))

    def sec_health():
        from . import health as H
        x = H.report_section(con, kind, pk)
        if x:
            L.append(x)

    builtin = {"health": sec_health, "news": sec_news, "tasks": sec_tasks, "reminders": sec_reminders, "goals": sec_goals, "stats": sec_stats,
               "monitoring": sec_monitoring, "orders": sec_orders}
    for name in _S().get("reports.sections"):
        if name in builtin:
            builtin[name]()
    for fn in SECTIONS:
        try:
            x = fn(con, kind, pk)
        except Exception:
            x = None
        if x:
            L.append(x)
    return "\n".join(L)


async def generate(app, kind, pk=None, force=False):
    """Create (or return existing) report, deliver it. Returns the report row dict."""
    con = app.state.db
    pk = pk or period_key(kind, now_tehran())
    ex = con.execute("SELECT * FROM reports WHERE kind=? AND period_key=?", (kind, pk)).fetchone()
    if ex and not force:
        return dict(ex)
    facts = gather(con, kind, pk)
    extra = ""
    if kind == "night" and _S().get("modules.health.enabled") and _S().get("health.nightly_questions").strip():
        extra = tr("\nدر پایان این پرسش‌ها را هم از مالک بپرس: ") + _S().get("health.nightly_questions").strip()
    prompt = tr("{p0}{extra}\nطول گزارش: {p3}\n{STYLE}\n\n<data>\n{facts}\n</data>", p0=tr(PROMPTS[kind]), extra=extra, p3=tr(LENGTH_FA[_S().get('reports.length')]), STYLE=tr(STYLE), facts=facts)
    text, err = await app.state.brain_service.ask_text(f"report:{kind}", prompt, tools=False)
    src = "model"
    if err or not text.strip():
        titles = {"morning": tr("گزارش صبحگاهی"), "night": tr("مرور شبانه"), "weekly": tr("خلاصه هفتگی")}
        text, src = tr("{p0} (نسخه ساده؛ مدل در دسترس نبود)\n\n{facts}", p0=titles[kind], facts=facts), "fallback"
    if ex:
        con.execute("UPDATE reports SET body=?,source=?,created_at=? WHERE id=?", (text, src, utcnow(), ex["id"]))
        rid = ex["id"]
    else:
        rid = con.execute("INSERT INTO reports(kind,period_key,body,source,created_at) VALUES (?,?,?,?,?)",
                          (kind, pk, text, src, utcnow())).lastrowid
    titles = {"morning": tr("گزارش صبحگاهی"), "night": tr("مرور شبانه"), "weekly": tr("خلاصه هفتگی")}
    sent = await app.state.notifier.notify("report", text, title=titles[kind], link=f"/#/reports/{rid}", tag=f"report-{kind}",
                                           actions=[("open", tr("خواندن"), f"/#/reports/{rid}"), ("speak", tr("بخوان"), f"/#/reports/{rid}?do=speak")])
    con.execute("UPDATE reports SET delivered=? WHERE id=?", (int(sent), rid))
    await app.state.emit("report.created", {"kind": kind, "period": pk})
    return dict(con.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone())


async def run_scheduled(app, now_utc=None):
    now_utc = now_utc or datetime.now(timezone.utc)
    for kind, pk in reports_due(app.state.db, now_utc):
        await generate(app, kind, pk)
