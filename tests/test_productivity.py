import pytest
from conftest import authed, env, sse  # noqa
from katix.brain import tools as T
from katix.modules import productivity as P


def test_task_crud_and_jalali_due(env):
    app, c = authed(env)
    t = c.post("/api/tasks", json={"title": "خرید", "due": "1405/08/20 10:00", "priority": 1}).json()
    assert t["due_at"] == "2026-11-11T06:30:00Z" and "آبان" in t["due_at_fa"]
    assert c.patch(f"/api/tasks/{t['id']}", json={"status": "done"}).json()["done_at"]
    assert c.get("/api/tasks").json() == []
    assert len(c.get("/api/tasks?status=done").json()) == 1
    assert c.delete(f"/api/tasks/{t['id']}").status_code == 200
    assert c.patch("/api/tasks/999", json={"title": "x"}).status_code == 404


def test_validation(env):
    app, c = authed(env)
    assert c.post("/api/tasks", json={"title": "x", "due": "garbage"}).status_code == 422
    assert c.post("/api/tasks", json={"title": "x", "priority": 9}).status_code == 422
    assert c.post("/api/goals", json={"title": "g"}).status_code == 200
    assert c.patch("/api/goals/1", json={"progress": 150}).status_code == 422
    assert c.post("/api/reminders", json={"text": "r", "when": "2026-01-01 10:00", "repeat": "yearly"}).status_code == 422


def test_notes_fts_persian_and_edit(env):
    app, c = authed(env)
    n = c.post("/api/notes", json={"title": "ایده", "body": "راه‌اندازی کانال تلگرام برای فروشگاه", "tags": "کسب‌وکار"}).json()
    c.post("/api/notes", json={"body": "something else entirely"})
    assert [x["id"] for x in c.get("/api/notes", params={"q": "تلگرام"}).json()] == [n["id"]]
    assert len(c.get("/api/notes", params={"q": "entire"}).json()) == 1  # prefix match
    c.patch(f"/api/notes/{n['id']}", json={"body": "متن جدید درباره اینستاگرام"})
    assert c.get("/api/notes", params={"q": "تلگرام"}).json() == []
    assert len(c.get("/api/notes", params={"q": "اینستاگرام"}).json()) == 1
    assert c.get("/api/notes", params={"q": '"; DROP'}).status_code == 200  # FTS syntax chars are neutralised


def test_goal_progress_with_tasks(env):
    app, c = authed(env)
    g = c.post("/api/goals", json={"title": "کاهش وزن", "target_date": "1405/12/29"}).json()
    c.post("/api/tasks", json={"title": "باشگاه", "goal_id": g["id"]})
    g2 = c.get("/api/goals").json()[0]
    assert g2["tasks_open"] == 1 and g2["target_date"] == "2027-03-20"
    assert c.post("/api/tasks", json={"title": "x", "goal_id": 77}).status_code == 404


def test_reminders_due_and_repeat(env):
    app, c = authed(env)
    con = app.state.db
    r1 = P.add_reminder(con, "یک بار", "2020-01-01 10:00")
    r2 = P.add_reminder(con, "روزانه", "2020-01-01 10:00", "daily")
    P.add_reminder(con, "آینده", "2099-01-01 10:00")
    due = P.due_reminders(con, "2026-11-10T00:00:00Z")
    assert {d["text"] for d in due} == {"یک بار", "روزانه"}
    P.mark_reminder_sent(con, r1["id"]); P.mark_reminder_sent(con, r2["id"])
    assert {d["text"] for d in P.due_reminders(con, "2026-11-10T00:00:00Z")} == set()
    assert P.get_reminder(con, r2["id"])["sent_at"] is None and P.get_reminder(con, r2["id"])["fire_at"] > "2026-11-10"


def test_brain_tool_registry_errors(env):
    app, c = authed(env)
    reg = app.state.tools
    assert T.call(reg, "add_task", {"title": "از مغز"})["title"] == "از مغز"
    with pytest.raises(T.ToolError):
        T.call(reg, "add_task", {})
    with pytest.raises(T.ToolError):
        T.call(reg, "rm_rf", {})
    with pytest.raises(T.ToolError):
        T.call(reg, "update_task", {"id": 999, "status": "done"})


def test_brain_creates_task_via_chat(env):
    app, c = authed(env)
    reg = app.state.tools
    app.state.brain_service.brain.hook = lambda text, hist: (T.call(reg, "add_task", {"title": text, "due": "2026-11-12"}), "انجام شد")[1]
    ev = sse(c.post("/api/chat", json={"text": "تماس با بانک"}))
    assert ev[-1]["type"] == "done"
    assert c.get("/api/tasks").json()[0]["title"] == "تماس با بانک"


def test_internal_endpoint_needs_token_and_loopback(env):
    app, c = authed(env)
    assert c.get("/internal/tools").status_code == 403
    assert c.post("/internal/tool", json={"name": "today"}, headers={"X-Internal-Token": "x"}).status_code == 403
    # TestClient peer is 'testclient', not loopback -> even a correct token is refused off-loopback
    assert c.get("/internal/tools", headers={"X-Internal-Token": app.state.internal_token}).status_code == 403


def test_mcp_server_protocol(monkeypatch):
    from katix import mcp_server as M
    monkeypatch.setattr(M, "_http", lambda path, payload=None: [{"name": "today"}] if "tools" in path and payload is None else {"result": {"a": 1}})
    assert M.handle({"id": 1, "method": "initialize", "params": {}})["serverInfo"]["name"] == "katix"
    assert M.handle({"id": 2, "method": "tools/list"})["tools"][0]["name"] == "today"
    out = M.handle({"id": 3, "method": "tools/call", "params": {"name": "today", "arguments": {}}})
    assert out["isError"] is False and '"a": 1' in out["content"][0]["text"]
    monkeypatch.setattr(M, "_http", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert M.handle({"id": 4, "method": "tools/call", "params": {"name": "x"}})["isError"] is True
