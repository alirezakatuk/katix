import asyncio
from datetime import datetime, timezone
from conftest import authed, env, sse  # noqa
from katix.modules import reports as R
from katix.modules import productivity as P
from katix.brain.base import FakeBrain


def T(y, mo, d, h, mi=0):
    """Tehran local -> aware UTC."""
    from katix.core.jalali import TEHRAN
    return datetime(y, mo, d, h, mi, tzinfo=TEHRAN).astimezone(timezone.utc)


def test_due_logic_time_travel(env):
    app, c, _ = env
    con = app.state.db
    assert R.reports_due(con, T(2026, 11, 10, 6, 59)) == []                       # Tuesday before 07:00
    assert R.reports_due(con, T(2026, 11, 10, 7, 0)) == [("morning", "2026-11-10")]
    assert ("night", "2026-11-10") in R.reports_due(con, T(2026, 11, 10, 22, 0))
    assert ("morning", "2026-11-10") not in R.reports_due(con, T(2026, 11, 10, 14, 0))   # too late for a morning brief
    assert not any(k == "weekly" for k, _ in R.reports_due(con, T(2026, 11, 13, 19, 59)))  # Friday before 20:00
    assert ("weekly", "2026-11-07") in R.reports_due(con, T(2026, 11, 13, 20, 0))          # Friday 20:00 -> week starting Sat 7 Nov
    assert not any(k == "weekly" for k, _ in R.reports_due(con, T(2026, 11, 14, 20, 0)))   # Saturday: no weekly


def test_generate_once_and_deliver(env):
    app, c = authed(env)
    P.add_task(app.state.db, "گزارش مالیات", due="2026-11-10 10:00")
    now = T(2026, 11, 10, 7, 5)
    asyncio.run(R.run_scheduled(app, now)); asyncio.run(R.run_scheduled(app, now))
    rows = c.get("/api/reports").json()
    assert [r["kind"] for r in rows] == ["morning"] and rows[0]["source"] == "model"
    prompt = app.state.brain_service.brain.calls[-1]["text"]
    assert "گزارش مالیات" in prompt and "<data>" in prompt
    assert app.state.brain_service.brain.calls[-1]["tools"] is False       # report calls never get tools
    assert len(c.get("/api/notifications").json()) == 1


def test_fallback_when_brain_fails(env):
    app, c = authed(env)
    app.state.brain_service.brain = FakeBrain(hook=None)
    app.state.brain_service.brain.run_orig = app.state.brain_service.brain.run

    async def broken(system, history, text, *, tools=False, **opts):
        yield {"type": "error", "code": "rate_limited"}
    app.state.brain_service.brain.run = broken
    P.add_task(app.state.db, "کار مهم")
    asyncio.run(R.run_scheduled(app, T(2026, 11, 10, 7, 1)))
    r = c.get("/api/reports").json()[0]
    assert r["source"] == "fallback"
    assert "کار مهم" in c.get(f"/api/reports/{r['id']}").json()["body"]


def test_weekly_counts_done_tasks(env):
    app, c = authed(env)
    con = app.state.db
    t = P.add_task(con, "انجام شد")
    P.update_task(con, t["id"], status="done")
    pk = R.period_key("weekly", __import__("katix.core.jalali", fromlist=["x"]).now_tehran())
    facts = R.gather(con, "weekly", pk)
    assert "انجام‌شده (۱)" in facts and "انجام شد" in facts


def test_manual_generate_and_settings(env):
    app, c = authed(env)
    r = c.post("/api/reports/generate", json={"kind": "night"})
    assert r.status_code == 200 and r.json()["kind"] == "night"
    assert c.post("/api/reports/generate", json={"kind": "x"}).status_code == 422
    assert c.put("/api/settings", json={"changes": {"reports.morning_time": "06:30"}}).status_code == 200
    assert c.put("/api/settings", json={"changes": {"reports.morning_time": "25:00"}}).status_code == 422
    assert R.reports_due(app.state.db, T(2026, 11, 10, 6, 45))[0][0] == "morning"


def test_section_provider_included_and_failure_isolated(env):
    app, c = authed(env)
    R.SECTIONS.append(lambda con, kind, pk: "بخش آزمایشی")
    R.SECTIONS.append(lambda con, kind, pk: 1 / 0)
    try:
        assert "بخش آزمایشی" in R.gather(app.state.db, "morning", "2026-11-10")
    finally:
        R.SECTIONS.clear()
