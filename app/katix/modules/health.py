"""Health routine: training, food, sleep, water, weight, mood. Plain data + reminders; the model only phrases summaries."""
from katix.i18n import tr
import json
import re
from datetime import date, datetime, timedelta, timezone

from ..core import settings as ST
from ..core.db import utcnow
from ..core.jalali import format_date, now_tehran, to_persian_digits as fa, tz

KINDS = {"workout": "تمرین", "meal": "وعده غذایی", "sleep": "خواب", "water": "آب", "weight": "وزن", "mood": "حال و روز"}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
REMINDER_TEXT = {"water": "💧 وقت نوشیدن آب است.", "workout": "🏃 وقت تمرین است.", "sleep": "😴 به ساعت خواب نزدیک می‌شوید.",
                 "meal": "🍽️ وقت وعده غذایی است.", "weight": "⚖️ وزن امروز را ثبت کنید.", "mood": "🙂 حال امروزتان چطور است؟"}


class BadHealth(ValueError):
    pass


def _num(v, lo, hi, name):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise BadHealth(tr("{name} باید عدد باشد.", name=name))
    if not lo <= x <= hi:
        raise BadHealth(tr("{name} باید بین {lo} و {hi} باشد.", name=name, lo=lo, hi=hi))
    return x


def clean_value(kind, v):
    v = v or {}
    if kind == "workout":
        name = str(v.get("name", "")).strip()
        if not name:
            raise BadHealth(tr("نام تمرین لازم است."))
        return {"name": name[:100], "minutes": _num(v.get("minutes", 0), 0, 600, tr("مدت"))}
    if kind == "meal":
        name = str(v.get("name", "")).strip()
        if not name:
            raise BadHealth(tr("نام غذا لازم است."))
        out = {"name": name[:150]}
        if v.get("kcal") not in (None, ""):
            out["kcal"] = _num(v["kcal"], 0, 5000, tr("کالری"))
        if v.get("protein") not in (None, ""):
            out["protein"] = _num(v["protein"], 0, 300, tr("پروتئین"))
        return out
    if kind == "sleep":
        return {"hours": _num(v.get("hours"), 0, 24, tr("ساعت خواب"))}
    if kind == "water":
        return {"glasses": _num(v.get("glasses", 1), 0.5, 20, tr("لیوان"))}
    if kind == "weight":
        return {"value": _num(v.get("value"), 20, 400, tr("وزن"))}
    if kind == "mood":
        return {"score": int(_num(v.get("score"), 1, 5, tr("امتیاز")))}
    raise BadHealth(tr("نوع نامعتبر است."))


def _n(x):
    """Persian digits, no trailing .0"""
    return fa(int(x) if float(x) == int(x) else round(float(x), 1))


def today_key(now=None):
    return (now or datetime.now(timezone.utc)).astimezone(tz()).date().isoformat()


def log(con, kind, value, note="", day=None, now=None):
    S = ST.current()
    if kind not in KINDS or kind not in S.get("health.track"):
        raise BadHealth(tr("این مورد در تنظیمات سلامت فعال نیست."))
    day = day or today_key(now)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise BadHealth(tr("تاریخ نامعتبر است."))
    v = clean_value(kind, value)
    cur = con.execute("INSERT INTO health_logs(day,kind,value,note,created_at) VALUES (?,?,?,?,?)", (day, kind, json.dumps(v, ensure_ascii=False), note[:200], utcnow()))
    return cur.lastrowid


def entries(con, day):
    return [dict(r) | {"value": json.loads(r["value"])} for r in con.execute("SELECT * FROM health_logs WHERE day=? ORDER BY id", (day,))]


def day_summary(con, day):
    S = ST.current()
    es = entries(con, day)
    water = sum(e["value"]["glasses"] for e in es if e["kind"] == "water")
    kcal = sum(e["value"].get("kcal", 0) for e in es if e["kind"] == "meal")
    prot = sum(e["value"].get("protein", 0) for e in es if e["kind"] == "meal")
    workouts = [e["value"] for e in es if e["kind"] == "workout"]
    sleep = [e["value"]["hours"] for e in es if e["kind"] == "sleep"]
    weight = [e["value"]["value"] for e in es if e["kind"] == "weight"]
    mood = [e["value"]["score"] for e in es if e["kind"] == "mood"]
    wd = WEEKDAYS[date.fromisoformat(day).weekday()]
    return {"day": day, "water": water, "water_target": S.get("health.water_target"), "kcal": kcal, "kcal_target": S.get("health.meal_kcal"),
            "protein": prot, "protein_target": S.get("health.meal_protein_g"), "workouts": workouts, "workout_minutes": sum(w["minutes"] for w in workouts),
            "plan": S.get("health.training_plan").get(wd, ""), "sleep_hours": sleep[-1] if sleep else None, "weight": weight[-1] if weight else None,
            "mood": mood[-1] if mood else None, "meals": [e["value"]["name"] for e in es if e["kind"] == "meal"]}


def week(con, end_day=None):
    end = date.fromisoformat(end_day) if end_day else now_tehran().date()
    return [day_summary(con, (end - timedelta(days=i)).isoformat()) for i in range(6, -1, -1)]


def summary_text(con, day):
    d = day_summary(con, day)
    L = []
    if d["plan"]:
        L.append(tr("برنامه تمرین امروز: {plan}", plan=d['plan']))
    L.append(tr("تمرین: {p1} دقیقه", p1=fa(int(d['workout_minutes']))) + (" (" + tr("، ").join(w['name'] for w in d['workouts']) + ")" if d["workouts"] else ""))
    L.append(tr("آب: {p1} از {p3} لیوان", p1=_n(d['water']), p3=_n(d['water_target'])))
    if d["kcal_target"]:
        L.append(tr("کالری: {p1} از {p3}", p1=_n(d['kcal']), p3=_n(d['kcal_target'])))
    if d["sleep_hours"] is not None:
        L.append(tr("خواب: {p1} ساعت", p1=_n(d['sleep_hours'])))
    if d["weight"] is not None:
        L.append(tr("وزن: {p1} {p3}", p1=_n(d['weight']), p3=ST.current().get('health.weight_unit')))
    return tr("؛ ").join(L)


def report_section(con, kind, pk):
    S = ST.current()
    if not S.get("modules.health.enabled"):
        return None
    d = pk if kind != "weekly" else None
    if kind == "weekly":
        w = week(con, (date.fromisoformat(pk) + timedelta(days=6)).isoformat())
        return (tr("سلامت هفته: تمرین {p1} دقیقه، میانگین آب {p3} لیوان، میانگین خواب {p5} ساعت", p1=fa(int(sum((x['workout_minutes'] for x in w)))), p3=fa(round(sum((x['water'] for x in w)) / 7, 1)), p5=fa(round(sum((x['sleep_hours'] or 0 for x in w)) / max(1, sum((1 for x in w if x['sleep_hours']))), 1))))
    return tr("سلامت: ") + summary_text(con, d)


# ---- reminders
def _kv(con, k):
    return con.execute("SELECT 1 FROM kv_state WHERE key=?", (k,)).fetchone() is not None


def _kv_set(con, k):
    con.execute("INSERT OR IGNORE INTO kv_state(key,value) VALUES (?, '1')", (k,))


async def reminders_job(app, now=None):
    S = ST.current()
    if not S.get("modules.health.enabled") or S.get("system.panic"):
        return 0
    con = app.state.db
    t = (now or datetime.now(timezone.utc)).astimezone(tz())
    day = t.date().isoformat()
    n = 0
    for name, times in S.get("health.reminders").items():
        if name not in S.get("health.track"):
            continue
        for hhmm in times:
            key = f"health_rem:{name}:{hhmm}:{day}"
            if t.strftime("%H:%M") >= hhmm and (t.hour * 60 + t.minute) - (int(hhmm[:2]) * 60 + int(hhmm[3:])) < 90 and not _kv(con, key):
                _kv_set(con, key)
                d = day_summary(con, day)
                if name == "water" and d["water"] >= d["water_target"]:
                    continue                                     # target reached: stay quiet
                if name == "weight" and d["weight"] is not None:
                    continue
                await app.state.notifier.notify("reminder", tr(REMINDER_TEXT[name]) if name in REMINDER_TEXT else name)
                n += 1
    nt = S.get("health.nudge_time")
    if nt and "workout" in S.get("health.track"):
        key = f"health_rem:nudge:{day}"
        mins = (t.hour * 60 + t.minute) - (int(nt[:2]) * 60 + int(nt[3:]))
        d = day_summary(con, day)
        if 0 <= mins < 90 and not _kv(con, key) and d["plan"] and d["workout_minutes"] == 0:
            _kv_set(con, key)
            await app.state.notifier.notify("reminder", tr("🏃 امروز برنامه تمرین داری ({plan}) ولی هنوز تمرینی ثبت نشده.", plan=d['plan']), title=tr("امروز تمرین نکرده‌ای"), link="/#/health", tag="health-nudge")
            n += 1
    con.execute("DELETE FROM kv_state WHERE key LIKE 'health_rem:%' AND key NOT LIKE ?", (f"%:{day}",))
    return n
