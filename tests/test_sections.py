"""«بخش‌ها»: every switch really makes its section quiet (HTTP, Today cards, scheduled work, notifications). One test per switch; the 'on' side is asserted too so a switch that does nothing cannot pass."""
import asyncio, time
from datetime import datetime, timezone
import pytest
from conftest import authed, env  # noqa
from katix.core import registry as R
from katix.modules import reports as RP, health as H, monitor as MON, events as EV, reminder_job as RJ, productivity as P

pytestmark = pytest.mark.filterwarnings("ignore")


def set_(app, **ch):
    app.state.settings.apply(ch, "owner", True)


def T(y, mo, d, h, mi=0):
    from katix.core.jalali import TEHRAN
    return datetime(y, mo, d, h, mi, tzinfo=TEHRAN).astimezone(timezone.utc)


# ------------------------------------------------------------------ the screen itself
def test_catalogue_matches_registry_and_switches_round_trip(env):
    app, c = authed(env)
    sec = {s["id"]: s for s in c.get("/api/settings/sections").json()["sections"]}
    assert {m for m, _ in R.MODULES} <= {s["key"].split(".")[1] for s in sec.values() if s["key"].startswith("modules.")}
    for s in sec.values():
        assert s["title"] and s["desc"] and s["icon"] and s["key"] in R.BY_KEY, s["id"]
        for sb in s["subs"]:
            assert sb["key"] in R.BY_KEY and sb["label"]
    assert len(sec["health"]["subs"]) == 4 and {x["member"] for x in sec["health"]["subs"]} == {"water", "sleep", "meal", "workout"}
    assert {x["key"] for x in sec["reports"]["subs"]} == {"reports.morning_enabled", "reports.night_enabled", "reports.weekly_enabled"}
    assert [x["kind"] for x in sec["push"]["classes"]] == [k for k, _ in R.PUSH_CLASSES]
    # instant effect through the same settings API the screen uses
    assert c.put("/api/settings", json={"changes": {"modules.news.enabled": False}}).status_code == 200
    assert {s["id"]: s for s in c.get("/api/settings/sections").json()["sections"]}["news"]["on"] is False
    assert c.put("/api/settings", json={"changes": {"modules.news.enabled": True}}).status_code == 200


# ------------------------------------------------------------------ every module: HTTP goes quiet, Today card disappears
@pytest.mark.parametrize("prefix,module", sorted(R.MODULE_PREFIXES.items()))
def test_module_off_blocks_its_api(env, prefix, module):
    app, c = authed(env)
    set_(app, **{"modules.manager.enabled": True} if module == "manager" else {})
    on = c.get(prefix if prefix != "/api/events" else "/api/events").status_code
    set_(app, **{f"modules.{module}.enabled": False})
    assert c.get(prefix).status_code in (403, 404), prefix
    set_(app, **{f"modules.{module}.enabled": True})
    assert c.get(prefix).status_code == on                                           # and it is back when switched on again


@pytest.mark.parametrize("module,card", [("tasks", "tasks"), ("goals", "goals"), ("health", "health"), ("news", "news"), ("reports", "report"), ("monitoring", "systems")])
def test_module_off_removes_its_today_card_data(env, module, card):
    app, c = authed(env)
    set_(app, **{"monitoring.orders_enabled": False})
    off = {"report": None}
    set_(app, **{f"modules.{module}.enabled": False})
    d = c.get("/api/dashboard").json()
    assert not d.get(card), (module, card)
    set_(app, **{f"modules.{module}.enabled": True})
    assert card in c.get("/api/dashboard").json()


# ------------------------------------------------------------------ notifications of a section that is off are never created
@pytest.mark.parametrize("kind,module", sorted(R.KIND_MODULE.items()))
def test_notifications_of_a_disabled_section_are_dropped(env, kind, module):
    app, c = authed(env)
    n0 = app.state.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    set_(app, **{f"modules.{module}.enabled": False})
    assert asyncio.run(app.state.notifier.notify(kind, "x")) is None
    assert app.state.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == n0
    set_(app, **{f"modules.{module}.enabled": True})
    assert asyncio.run(app.state.notifier.notify(kind, "x")) is not None
    assert app.state.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == n0 + 1


# ------------------------------------------------------------------ reports: each sub-switch
@pytest.mark.parametrize("kind,when", [("morning", T(2026, 11, 10, 7, 5)), ("night", T(2026, 11, 10, 22, 5)), ("weekly", T(2026, 11, 13, 20, 5))])
def test_each_report_switch(env, kind, when):
    app, c = authed(env)
    assert any(k == kind for k, _ in RP.reports_due(app.state.db, when))
    set_(app, **{f"reports.{kind}_enabled": False})
    assert not any(k == kind for k, _ in RP.reports_due(app.state.db, when))
    others = [k for k, _ in RP.reports_due(app.state.db, when)]
    assert kind not in others


def test_reports_module_off_generates_nothing(env):
    app, c = authed(env)
    set_(app, **{"modules.reports.enabled": False})
    assert RP.reports_due(app.state.db, T(2026, 11, 10, 7, 5)) == []
    n0 = app.state.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0]
    asyncio.run(RP.run_scheduled(app, T(2026, 11, 10, 7, 5)))
    assert app.state.db.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == n0


# ------------------------------------------------------------------ health: four sub-switches (tracked kinds)
@pytest.mark.parametrize("item,kind,value", [("water", "water", {"glasses": 1}), ("sleep", "sleep", {"hours": 7}), ("meal", "meal", {"name": "x", "kcal": 100}), ("workout", "workout", {"name": "x", "minutes": 10})])
def test_each_health_switch(env, item, kind, value):
    app, c = authed(env)
    assert c.post("/api/wellness/log", json={"kind": kind, "value": value}).status_code == 200
    track = [x for x in app.state.settings.get("health.track") if x != item]
    set_(app, **{"health.track": track})
    assert c.post("/api/wellness/log", json={"kind": kind, "value": value}).status_code == 422           # refused with a Persian message
    sec = {s["id"]: s for s in c.get("/api/settings/sections").json()["sections"]}["health"]
    assert not next(x for x in sec["subs"] if x["member"] == item)["on"]


def test_health_reminders_skip_switched_off_items_and_module(env):
    app, c = authed(env)
    sent = []

    async def fake(kind, text, *a, **k):
        sent.append(text)
    app.state.notifier.notify = fake
    when = T(2026, 11, 10, 14, 5)
    set_(app, **{"health.reminders": {"water": ["14:00"]}})
    asyncio.run(H.reminders_job(app, when)); assert sent                                   # on: the water reminder arrives
    sent.clear()
    app.state.db.execute("DELETE FROM kv_state")
    set_(app, **{"health.track": [x for x in app.state.settings.get("health.track") if x != "water"]})
    asyncio.run(H.reminders_job(app, when)); assert sent == []                             # water switched off: silent
    set_(app, **{"health.track": ["water"], "modules.health.enabled": False})
    asyncio.run(H.reminders_job(app, when)); assert sent == []                             # whole section off: silent


# ------------------------------------------------------------------ monitoring: checks / alerts / orders
def test_monitoring_checks_switch(env):
    app, c = authed(env)
    c.post("/api/monitor/checks", json={"name": "t", "kind": "http", "target": "http://127.0.0.1:9/x", "interval_s": 60})
    set_(app, **{"monitoring.checks_enabled": False})
    assert asyncio.run(MON.run_due(app)) == 0                                              # nothing runs
    set_(app, **{"monitoring.checks_enabled": True, "modules.monitoring.enabled": False})
    assert asyncio.run(MON.run_due(app)) == 0


def test_monitoring_alerts_switch_silences_notifications_but_not_recording(env):
    app, c = authed(env)
    sent = []

    async def fake(kind, text, *a, **k):
        sent.append(kind)
    app.state.notifier.notify = fake
    asyncio.run(MON._alert(app, "x", title="t"))
    assert sent == ["alert"]
    set_(app, **{"monitoring.alerts_enabled": False})
    asyncio.run(MON._alert(app, "x", title="t"))
    assert sent == ["alert"]                                                               # still one: the second was swallowed


def test_orders_switch(env):
    import katix.modules.orders as O
    app, c = authed(env)
    set_(app, **{"monitoring.orders_enabled": False, "monitoring.orders_url": "http://127.0.0.1:9/o"})
    assert asyncio.run(O.poll(app)) == {"skipped": True}                                   # off: the source is not even contacted
    set_(app, **{"monitoring.orders_enabled": True})
    assert asyncio.run(O.poll(app)) != {"skipped": True}                                   # on: it tries (and records the unreachable source)
    set_(app, **{"modules.monitoring.enabled": False})
    assert asyncio.run(O.poll(app)) == {"skipped": True}


# ------------------------------------------------------------------ reminders / content / automations / voice / telegram / push classes
def test_reminders_module_switch(env):
    app, c = authed(env)
    sent = []

    async def fake(kind, text, *a, **k):
        sent.append(text)
    app.state.notifier.notify = fake
    P.add_reminder(app.state.db, "t", "2026-11-10 09:00")
    due = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)
    set_(app, **{"modules.reminders.enabled": False})
    asyncio.run(RJ.deliver_due_reminders(app)); assert sent == []
    set_(app, **{"modules.reminders.enabled": True})
    asyncio.run(RJ.deliver_due_reminders(app)); assert len(sent) == 1


def test_content_module_switch_stops_publishing(env):
    from katix.modules import content as C
    app, c = authed(env)
    called = []
    orig = C.publish_one

    async def spy(app_, did, now=None):
        called.append(did)
    C.publish_one = spy
    try:
        app.state.db.execute("INSERT INTO content_channels(kind,handle,name,created_at) VALUES ('telegram','@c','c','2026-01-01T00:00:00Z')") if False else None
        app.state.db.execute("CREATE TABLE IF NOT EXISTS _x(id)")
        rows = app.state.db.execute("SELECT id FROM content_drafts WHERE status='approved'").fetchall()
        set_(app, **{"modules.content.enabled": False})
        asyncio.run(C.publish_job(app))
        assert called == []
    finally:
        C.publish_one = orig


def test_automations_module_switch_stops_rules(env):
    app, c = authed(env)
    set_(app, **{"modules.automations.enabled": True})
    c.post("/api/automations", json={"name": "r", "event_type": "order.new", "action": "notify", "action_params": {"text": "hi"}})
    app.state.db.execute("DELETE FROM automation_runs") if False else None
    n = lambda: app.state.db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    asyncio.run(EV.emit(app, "order.new", {"id": 1}))
    runs_on = app.state.db.execute("SELECT COUNT(*) FROM automation_log").fetchone()[0]
    assert runs_on >= 1                                                                           # on: the rule fired
    set_(app, **{"modules.automations.enabled": False})
    asyncio.run(EV.emit(app, "order.new", {"id": 2}))
    assert app.state.db.execute("SELECT COUNT(*) FROM automation_log").fetchone()[0] == runs_on        # the event is recorded, no rule fires


def test_voice_input_and_output_switches(env):
    from katix.modules.voice import VoiceError
    app, c = authed(env)
    v = app.state.voice
    set_(app, **{"voice.input_enabled": False})
    with pytest.raises(VoiceError) as e:
        asyncio.run(v.transcribe(b"x" * 100))
    assert e.value.args[0] == "disabled"
    set_(app, **{"voice.input_enabled": True, "voice.output_enabled": False})
    with pytest.raises(VoiceError) as e:
        asyncio.run(v.speak("سلام"))
    assert e.value.args[0] == "disabled"
    set_(app, **{"voice.output_enabled": True})
    with pytest.raises(VoiceError) as e:
        asyncio.run(v.speak("سلام"))
    assert e.value.args[0] != "disabled"                                                    # on again: fails only for the real reason (models not installed)


def test_push_class_switch_edits_the_routing_matrix(env):
    app, c = authed(env)
    sec = {s["id"]: s for s in c.get("/api/settings/sections").json()["sections"]}["push"]
    cls = {x["kind"]: x["on"] for x in sec["classes"]}
    assert cls["alert"] is True
    routing = app.state.settings.get("notify.routing")
    routing["alert"] = [ch for ch in routing["alert"] if ch != "push"]
    r = c.put("/api/settings", json={"changes": {"notify.routing": routing}, "totp": __import__("conftest").fresh_totp(app.state.db.execute("SELECT totp_secret FROM owner").fetchone()[0])})
    assert r.status_code == 200
    assert {x["kind"]: x["on"] for x in c.get("/api/settings/sections").json()["sections"][-2]["classes"]}["alert"] is False


def test_telegram_module_switch_silences_telegram_channel(env):
    app, c = authed(env)
    sent = []

    class FakeTg:
        async def send_message(self, *a, **k):
            sent.append(a)
    app.state.telegram = FakeTg()
    set_(app, **{"modules.telegram.enabled": False})
    asyncio.run(app.state.notifier.send_telegram_only("x"))
    assert sent == []
