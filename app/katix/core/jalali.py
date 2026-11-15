"""Gregorian <-> Jalali conversion (port of the jalaali-js algorithm) and Tehran-time helpers."""
from ..i18n import tr
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_STATE = {"tz": ZoneInfo("Asia/Tehran"), "week_start": 5, "calendar": "auto"}
TEHRAN = _STATE["tz"]  # legacy name; prefer tz()


def tz():
    return _STATE["tz"]


def configure(tz_name=None, week_start=None, calendar=None):
    """Live-apply owner locale settings (no restart)."""
    global TEHRAN
    if tz_name:
        _STATE["tz"] = ZoneInfo(tz_name)
        TEHRAN = _STATE["tz"]
    if week_start is not None:
        _STATE["week_start"] = week_start
    if calendar:
        _STATE["calendar"] = calendar

MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]  # indexed by date.weekday()
MONTHS_EN = ["Farvardin", "Ordibehesht", "Khordad", "Tir", "Mordad", "Shahrivar", "Mehr", "Aban", "Azar", "Dey", "Bahman", "Esfand"]
WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
_BREAKS = [-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210, 1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178]


def _div(a, b):
    return int(a / b)  # truncating division, as in the reference JS implementation


def _jal_cal(jy):
    gy = jy + 621
    leap_j = -14
    jp = _BREAKS[0]
    jump = 0
    for i in range(1, len(_BREAKS)):
        jm = _BREAKS[i]
        jump = jm - jp
        if jy < jm:
            break
        leap_j += _div(jump, 33) * 8 + _div(jump % 33, 4)
        jp = jm
    n = jy - jp
    leap_j += _div(n, 33) * 8 + _div((n % 33) + 3, 4)
    if jump % 33 == 4 and jump - n == 4:
        leap_j += 1
    leap_g = _div(gy, 4) - _div((_div(gy, 100) + 1) * 3, 4) - 150
    march = 20 + leap_j - leap_g
    if jump - n < 6:
        n = n - jump + _div(jump + 4, 33) * 33
    v = (n + 1) % 33 - 1
    leap = v - _div(v, 4) * 4
    if leap == -1:
        leap = 4
    return leap, gy, march


def _g2d(gy, gm, gd):
    d = _div((gy + _div(gm - 8, 6) + 100100) * 1461, 4) + _div(153 * ((gm + 9) % 12) + 2, 5) + gd - 34840408
    return d - _div(_div(gy + 100100 + _div(gm - 8, 6), 100) * 3, 4) + 752


def _d2g(jdn):
    j = 4 * jdn + 139361631
    j += _div(_div(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908
    i = _div(j % 1461, 4) * 5 + 308
    gd = _div(i % 153, 5) + 1
    gm = _div(i, 153) % 12 + 1
    gy = _div(j, 1461) - 100100 + _div(8 - gm, 6)
    return gy, gm, gd


def to_jalali(d: date):
    jdn = _g2d(d.year, d.month, d.day)
    gy = _d2g(jdn)[0]
    jy = gy - 621
    leap, _, march = _jal_cal(jy)
    k = jdn - _g2d(gy, 3, march)
    if k >= 0:
        if k <= 185:
            return jy, 1 + _div(k, 31), k % 31 + 1
        k -= 186
    else:
        jy -= 1
        k += 179
        if leap == 1:
            k += 1
    return jy, 7 + _div(k, 30), k % 30 + 1


def to_gregorian(jy, jm, jd) -> date:
    leap, gy, march = _jal_cal(jy)
    jdn = _g2d(gy, 3, march) + (jm - 1) * 31 - _div(jm, 7) * (jm - 7) + jd - 1
    return date(*_d2g(jdn))


def to_persian_digits(s) -> str:
    """Digits in the UI language: Persian digits for fa, Latin digits for en (the name is historical)."""
    from ..i18n import digits
    return digits(s)


def calendar() -> str:
    """'jalali' or 'gregorian': the owner.calendar setting; 'auto' follows the UI language."""
    c = _STATE["calendar"]
    if c in ("jalali", "gregorian"):
        return c
    from ..i18n import lang
    return "jalali" if lang() == "fa" else "gregorian"


def now_tehran() -> datetime:
    return datetime.now(timezone.utc).astimezone(tz())


def parse_utc(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def fmt_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def format_date(d: date, weekday=True) -> str:
    from ..i18n import lang
    if calendar() == "gregorian":
        if lang() == "en":
            return d.strftime("%a, %d %b %Y") if weekday else d.strftime("%d %b %Y")
        return (WEEKDAYS[d.weekday()] + " " if weekday else "") + to_persian_digits(d.isoformat())
    jy, jm, jd = to_jalali(d)
    en = lang() == "en"
    s = f"{to_persian_digits(jd)} {(MONTHS_EN if en else MONTHS)[jm-1]} {to_persian_digits(jy)}"
    return f"{(WEEKDAYS_EN if en else WEEKDAYS)[d.weekday()]} {s}" if weekday else s


def format_dt(utc_s: str) -> str:
    t = parse_utc(utc_s).astimezone(tz())
    return tr("{date} ساعت {time}", date=format_date(t.date()), time=to_persian_digits(t.strftime('%H:%M')))


def week_start(d: date) -> date:
    """Iranian week starts on Saturday."""
    return d - timedelta(days=(d.weekday() - _STATE["week_start"]) % 7)


def tehran_local_to_utc(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz()).astimezone(timezone.utc)
