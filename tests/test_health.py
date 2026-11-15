import asyncio, json
from datetime import datetime, timezone
import pytest
from conftest import authed, env, sse  # noqa
from katix.modules import health as H, reports as RP


def T(h, m=0, day=10):
    from katix.core.jalali import tz
    return datetime(2026, 11, day, h, m, tzinfo=tz()).astimezone(timezone.utc)


def log(c, kind, value, **kw):
    return c.post("/api/wellness/log", json={"kind": kind, "value": value, **kw})


def test_log_validation_per_kind(env):
    app, c = authed(env)
    ok = [("workout", {"name": "دویدن", "minutes": 40}), ("meal", {"name": "املت", "kcal": 350, "protein": 20}), ("sleep", {"hours": 7.5}),
          ("water", {"glasses": 2}), ("weight", {"value": 80.5}), ("mood", {"score": 4})]
    for k, v in ok:
        assert log(c, k, v).status_code == 200, k
    bad = [("workout", {"minutes": 40}), ("workout", {"name": "x", "minutes": 9999}), ("meal", {"name": ""}), ("meal", {"name": "x", "kcal": -5}),
           ("sleep", {"hours": 30}), ("sleep", {}), ("water", {"glasses": 0}), ("weight", {"value": 5}), ("mood", {"score": 9}), ("mood", {"score": "x"}),
           ("nope", {})]
    for k, v in bad:
        assert log(c, k, v).status_code == 422, (k, v)
    assert log(c, "water", {"glasses": 1}, day="not-a-date").status_code == 422


def test_summary_targets_plan_and_week(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"health.meal_kcal": 2000, "health.water_target": 4,
          "health.training_plan": {w: "برنامه " + w for w in H.WEEKDAYS}}})
    log(c, "water", {"glasses": 3}); log(c, "meal", {"name": "ناهار", "kcal": 700, "protein": 40}); log(c, "workout", {"name": "دویدن", "minutes": 30})
    log(c, "sleep", {"hours": 6.5}); log(c, "weight", {"value": 79})
    t = c.get("/api/wellness/today").json()
    s = t["summary"]
    assert s["water"] == 3 and s["kcal"] == 700 and s["workout_minutes"] == 30 and s["sleep_hours"] == 6.5 and s["weight"] == 79 and s["plan"].startswith("برنامه")
    assert "آب: ۳ از ۴ لیوان" in t["text"] and "کالری: ۷۰۰ از ۲۰۰۰" in t["text"]
    w = c.get("/api/wellness/week").json()
    assert len(w) == 7 and w[-1]["water"] == 3 and w[0]["water"] == 0
    lid = c.get("/api/wellness/today").json()["entries"][0]["id"]
    assert c.delete(f"/api/wellness/log/{lid}").status_code == 200


def test_untracked_kinds_refused_and_module_switch(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"health.track": ["water"]}})
    assert log(c, "workout", {"name": "x", "minutes": 1}).status_code == 422 and log(c, "water", {}).status_code == 200
    c.put("/api/settings", json={"changes": {"modules.health.enabled": False}})
    assert c.get("/api/wellness/today").status_code == 404
    with pytest.raises(Exception):
        app.state.call_tool("health_today", {})


def test_health_settings_validation(env):
    app, c = authed(env)
    bad = [{"health.reminders": {"water": ["25:00"]}}, {"health.reminders": {"yoga": ["10:00"]}}, {"health.reminders": {"water": "10:00"}},
           {"health.training_plan": {"funday": "x"}}, {"health.water_target": 0}, {"health.weight_unit": "stone"}]
    for ch in bad:
        assert c.put("/api/settings", json={"changes": ch}).status_code == 422, ch
    assert c.put("/api/settings", json={"changes": {"health.reminders": {"water": ["09:00"], "workout": ["18:00"]}}}).status_code == 200


def test_reminders_fire_once_per_time_skip_when_done_and_follow_settings(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"health.reminders": {"water": ["10:00"], "workout": ["18:00"], "weight": ["08:00"]}, "health.water_target": 2}})
    n = lambda now: asyncio.run(H.reminders_job(app, now))
    assert n(T(9, 59)) == 0
    assert n(T(10, 5)) == 1 and n(T(10, 6)) == 0                       # once
    assert n(T(18, 1)) == 1
    log(c, "weight", {"value": 80}, day="2026-11-11")   # explicit day: the test was only green on the day it was written
    assert n(T(8, 30, day=11)) == 0                                    # weight already logged that day -> stay quiet (also new day)
    log(c, "water", {"glasses": 2}, day="2026-11-12")
    assert n(T(10, 2, day=12)) == 0                                    # target reached -> no nagging
    assert n(T(10, 2, day=13)) == 1                                    # next day without water: reminder again
    texts = [x["text"] for x in c.get("/api/notifications").json()]
    assert any("آب" in t for t in texts) and any("تمرین" in t for t in texts)
    app.state.settings.apply({"system.panic": True})
    assert n(T(18, 1, day=15)) == 0                                    # panic silences everything


def test_reminder_window_does_not_fire_hours_late(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"health.reminders": {"workout": ["06:00"]}}})
    assert asyncio.run(H.reminders_job(app, T(15, 0))) == 0            # 9 h late: skipped, not announced out of context


def test_report_sections_and_nightly_questions(env):
    app, c = authed(env)
    log(c, "water", {"glasses": 5}); log(c, "workout", {"name": "شنا", "minutes": 45})
    c.put("/api/settings", json={"changes": {"reports.sections": ["health"], "health.nightly_questions": "خوابت چطور بود؟"}})
    pk = H.today_key()
    facts = RP.gather(app.state.db, "night", pk)
    assert "سلامت:" in facts and "شنا" in facts and "۵ از ۸ لیوان" in facts
    asyncio.run(RP.generate(app, "night", pk, force=True))
    assert "خوابت چطور بود؟" in app.state.brain_service.brain.calls[-1]["text"]
    c.put("/api/settings", json={"changes": {"modules.health.enabled": False}})
    asyncio.run(RP.generate(app, "night", pk, force=True))
    assert "خوابت چطور بود؟" not in app.state.brain_service.brain.calls[-1]["text"]


def test_brain_tools_log_and_summarise(env):
    app, c = authed(env)
    out = app.state.call_tool("log_health", {"kind": "workout", "value": {"name": "دویدن", "minutes": 25}, "note": "پارک"})
    assert out["logged"] and c.get("/api/wellness/today").json()["summary"]["workout_minutes"] == 25
    assert app.state.call_tool("health_today", {})["workout_minutes"] == 25
    with pytest.raises(Exception):
        app.state.call_tool("log_health", {"kind": "workout", "value": {"minutes": 5}})
    # a chat turn in which the model logs something from natural language
    app.state.brain_service.brain.hook = lambda text, hist: (app.state.call_tool("log_health", {"kind": "water", "value": {"glasses": 2}}), "ثبت شد")[1]
    sse(c.post("/api/chat", json={"text": "دو لیوان آب خوردم"}))
    assert c.get("/api/wellness/today").json()["summary"]["water"] == 2


def test_liveness_endpoint_unaffected_by_health_module_switch(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"modules.health.enabled": False}})
    j = c.get("/api/health").json()
    assert j["ok"] is True and len(j["build"]) == 10


def test_training_nudge_only_when_planned_and_not_logged(env):
    app, c = authed(env)
    wd = H.WEEKDAYS[__import__("datetime").date(2026, 11, 10).weekday()]
    c.put("/api/settings", json={"changes": {"health.nudge_time": "19:00", "health.reminders": {}, "health.training_plan": {wd: "دویدن"}}})
    n = lambda now: asyncio.run(H.reminders_job(app, now))
    assert n(T(18, 30)) == 0
    assert n(T(19, 5)) == 1 and n(T(19, 6)) == 0                       # once per day
    assert any("دویدن" in x["text"] and x["link"] == "/#/health" for x in c.get("/api/notifications").json())
    log(c, "workout", {"name": "دویدن", "minutes": 30}, day="2026-11-11")
    assert n(T(19, 5, day=11)) == 0                                     # already trained: no nagging
    assert n(T(21, 30, day=12)) == 0                                    # window passed
    c.put("/api/settings", json={"changes": {"health.nudge_time": ""}})
    assert n(T(19, 5, day=13)) == 0                                     # off
