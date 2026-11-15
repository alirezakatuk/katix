from datetime import date
from katix.core import jalali as J


def test_known_conversions():
    assert J.to_jalali(date(2026, 3, 21)) == (1405, 1, 1)
    assert J.to_jalali(date(2025, 3, 21)) == (1404, 1, 1)
    assert J.to_jalali(date(2024, 3, 20)) == (1403, 1, 1)
    assert J.to_jalali(date(2026, 11, 10)) == (1405, 8, 19)
    assert J.to_jalali(date(2025, 3, 20)) == (1403, 12, 30)  # 1403 is a leap year


def test_roundtrip_many_days():
    d = date(2000, 1, 1)
    for i in range(0, 9000, 7):
        x = date.fromordinal(d.toordinal() + i)
        assert J.to_gregorian(*J.to_jalali(x)) == x


def test_format_and_week():
    assert J.format_date(date(2026, 11, 10)) == "سه‌شنبه ۱۹ آبان ۱۴۰۵"
    assert J.week_start(date(2026, 11, 10)) == date(2026, 11, 7)  # Saturday
    assert J.week_start(date(2026, 11, 7)) == date(2026, 11, 7)
    assert J.week_start(date(2026, 11, 13)) == date(2026, 11, 7)   # Friday ends the week


def test_tehran_offset():
    u = J.tehran_local_to_utc(date(2026, 11, 10), 7, 0)
    assert u.hour == 3 and u.minute == 30  # +03:30, no DST since 2022
    assert J.tehran_local_to_utc(date(2026, 7, 10), 7, 0).hour == 3
