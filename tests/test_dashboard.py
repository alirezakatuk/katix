import json, os
import pytest
from conftest import authed, env, sse, login  # noqa
from katix.modules import productivity as P


def test_dashboard_empty_state_is_valid(env):
    app, c = authed(env)
    d = c.get("/api/dashboard").json()
    assert d["greeting"]["line"] and d["greeting"]["date_fa"] and d["now"]["unread"] == 0
    assert d["tasks"]["items"] == [] and d["systems"]["ok"] == 0 and d["business"] is None and d["goals"] == [] and d["news"] is None and d["report"] is None
    assert len(d["systems"]["spark"]) == 24 and len(d["brain"]["week"]) == 7


def test_dashboard_with_data_and_module_switches(env):
    app, c = authed(env)
    con = app.state.db
    P.add_task(con, "کار امروز", due="2020-01-01 10:00"); P.add_task(con, "بدون موعد")
    P.add_goal(con, "هدف")
    con.execute("INSERT INTO notifications(ts,kind,text) VALUES ('2026-11-10T00:00:00Z','info','x')")
    for i in range(3):
        con.execute("INSERT INTO events(ts,type,data) VALUES (?,?,?)", (__import__("katix.core.db", fromlist=["x"]).utcnow(), "order.new", json.dumps({"id": i, "total": "5"})))
    d = c.get("/api/dashboard").json()
    assert d["tasks"]["open"] == 2 and d["tasks"]["items"][0]["title"] == "کار امروز" and d["now"]["unread"] == 1
    assert d["business"]["today"] == 3 and d["business"]["last"]["id"] == 0 or d["business"]["last"]
    assert len(d["business"]["week"]) == 7 and sum(x["count"] for x in d["business"]["week"]) == 3
    c.put("/api/settings", json={"changes": {"modules.tasks.enabled": False, "modules.monitoring.enabled": False}})
    d = c.get("/api/dashboard").json()
    assert "tasks" not in d and d["systems"] is None and d["business"] is None


def test_dashboard_requires_login(env):
    app, c, secret = env
    assert c.get("/api/dashboard").status_code == 401


def test_tool_chips_are_streamed_and_persisted(env):
    app, c = authed(env)
    brain = app.state.brain_service.brain
    brain.hook = lambda text, hist: (app.state.call_tool("add_task", {"title": "کار از چت"}), app.state.call_tool("list_tasks", {}), "انجام شد")[2]
    ev = sse(c.post("/api/chat", json={"text": "یه کار اضافه کن"}))
    chips = [e for e in ev if e["type"] == "tool"]
    assert [x["tool"] for x in chips] == ["add_task", "list_tasks"] and chips[0]["text"] == "وظیفه «کار از چت» اضافه شد" and chips[0]["kind"] == "task"
    msgs = c.get(f"/api/conversations/{ev[0]['conv_id']}/messages").json()
    assert msgs[1]["tools"][0]["text"].startswith("وظیفه") and msgs[0]["tools"] == []


def test_approval_chip_carries_the_approval_id(xenv):
    app, c, secret, x = xenv
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    app.state.brain_service.brain.hook = lambda t, h: (app.state.call_tool("propose_action", {"action": "docker_restart", "params": {"container": "web-1"}}), "پیشنهاد دادم")[1]
    ev = sse(c.post("/api/chat", json={"text": "ری‌استارت"}))
    chip = next(e for e in ev if e["type"] == "tool")
    assert chip["kind"] == "shield" and chip["approval_id"] and x.calls == []


def test_conversation_search_and_rename(env):
    app, c = authed(env)
    a = sse(c.post("/api/chat", json={"text": "درباره عسل بگو"}))[0]["conv_id"]
    b = sse(c.post("/api/chat", json={"text": "درباره چای بگو"}))[0]["conv_id"]
    assert [x["id"] for x in c.get("/api/conversations", params={"q": "عسل"}).json()] == [a]
    assert c.patch(f"/api/conversations/{b}", json={"title": "گفتگوی چای"}).status_code == 200
    assert c.get("/api/conversations", params={"q": "گفتگوی چای"}).json()[0]["id"] == b
    assert c.patch(f"/api/conversations/{b}", json={"title": " "}).status_code == 422


def test_notes_pin_and_task_reorder(env):
    app, c = authed(env)
    n1 = c.post("/api/notes", json={"body": "اول"}).json(); n2 = c.post("/api/notes", json={"body": "دوم"}).json()
    c.patch(f"/api/notes/{n1['id']}", json={"pinned": True})
    assert [n["id"] for n in c.get("/api/notes").json()][0] == n1["id"]
    t = [c.post("/api/tasks", json={"title": f"t{i}"}).json()["id"] for i in range(3)]
    assert c.post("/api/tasks/reorder", json={"ids": [t[2], t[0], t[1]]}).status_code == 200
    assert [x["id"] for x in c.get("/api/tasks").json()] == [t[2], t[0], t[1]]
    assert c.post("/api/tasks/reorder", json={"ids": ["x"]}).status_code == 422


def test_check_series_and_unread(env):
    app, c = authed(env)
    from katix.modules import monitor as M
    import asyncio
    cid = M.add_check(app.state.db, "x", "http", {"url": "https://a.example/h"})
    for ok in (1, 1, 0, 1):
        asyncio.run(M.process(app, app.state.db.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone(), bool(ok), "d", 100))
    s = c.get(f"/api/monitor/checks/{cid}/series").json()
    assert len(s["points"]) == 4 and s["uptime_pct"] == 75.0 and s["avg_ms"] == 100
    assert c.get("/api/monitor/checks/999/series").status_code == 404
    app.state.db.execute("INSERT INTO notifications(ts,kind,text) VALUES ('x','info','a')")
    assert c.get("/api/notifications/unread-count").json()["count"] == 1
    nid = c.get("/api/notifications").json()[0]["id"]
    c.post(f"/api/notifications/{nid}/read")
    assert c.get("/api/notifications/unread-count").json()["count"] == 0


def test_demo_seed_requires_flag_and_populates_everything(env, monkeypatch):
    app, c = authed(env)
    from katix import demo
    monkeypatch.delenv("KATIX_DEMO", raising=False)
    with pytest.raises(SystemExit):
        demo.seed(app)
    monkeypatch.setenv("KATIX_DEMO", "1")
    demo.seed(app)
    d = c.get("/api/dashboard").json()
    assert d["tasks"]["open"] >= 8 and d["systems"]["fail"] == 1 and d["systems"]["open_alerts"] == 1 and d["business"]["week_total"] > 10
    assert len(d["goals"]) == 4 and d["news"]["lines"] and d["report"] and d["health"]["water"] > 0 and d["now"]["pending_approvals"] == 1
    assert c.get("/api/servers/status").json()["containers"][0]["up"] is True            # canned only under KATIX_DEMO
    monkeypatch.delenv("KATIX_DEMO")
    assert c.get("/api/servers/status").status_code == 503


def test_setup_checklist_first_run_then_done(env, monkeypatch):
    from conftest import authed
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    app, c = authed(env)
    st = c.get("/api/dashboard").json()["setup"]
    keys = {i["key"]: i for i in st["items"]}
    assert st["pending_required"] == 1 and keys["claude"]["required"] and not keys["claude"]["done"] and keys["claude"]["link"] == "#/settings/brain"
    assert all(i["text"] and i["action"] and i["link"].startswith("#/") for i in st["items"])
    app.state.settings.apply({"brain.claude_token": "tok"}, totp_ok=True)
    st = c.get("/api/dashboard").json()["setup"]
    assert st["pending_required"] == 0 and {i["key"]: i for i in st["items"]}["claude"]["done"]
