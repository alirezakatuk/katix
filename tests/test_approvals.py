import asyncio, json
import pytest
from conftest import login, fresh_totp, xenv, env, sse  # noqa
from fake_telegram import FakeTelegram
from katix.core import registry as R
from katix.integrations.executor import ExecError
from katix.integrations.telegram import TelegramBot, TelegramClient
from katix.core.notifier import Notifier


def authed_x(xenv):
    app, c, secret, x = xenv
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    return app, c, secret, x


def own_policy(x, containers):
    x.ex.state["policy"]["own_containers"] = containers   # test setup only (the real path needs the executor TOTP: tested below)


def test_registry_action_names_match_executor(xenv):
    app, c, secret, x = xenv
    assert set(R.ACTION_NAMES) == set(x.X.ACTIONS)


def test_read_status_and_catalog_via_api(xenv):
    app, c, secret, x = authed_x(xenv)
    st = c.get("/api/servers/status").json()
    assert st["containers"][0]["up"] is True and x.calls[0][:2] == ["docker", "ps"]
    assert any(a["name"] == "docker_restart" and a["risk"] == "risky" for a in c.get("/api/servers/actions").json()["actions"])
    assert c.post("/api/servers/read", json={"action": "docker_restart", "params": {"container": "a"}}).status_code == 422  # not a read action
    assert c.get("/api/servers/executor").json()["connected"] is True


def test_low_action_flow_through_the_api(xenv):
    app, c, secret, x = authed_x(xenv)
    p = c.post("/api/approvals/propose", json={"action": "restart_own_container", "params": {"container": "katix-app-1"}, "reason": "تست"}).json()
    assert p["risk"] == "low" and p["status"] == "pending" and p["preview"] == "docker restart katix-app-1"
    assert x.calls == []                                    # nothing ran on proposal
    assert any(n["kind"] == "approval" and "docker restart katix-app-1" in n["text"] for n in c.get("/api/notifications").json())
    r = c.post(f"/api/approvals/{p['id']}/approve", json={}).json()
    assert r["status"] == "executed" and x.calls == [["docker", "restart", "katix-app-1"]]
    assert c.post(f"/api/approvals/{p['id']}/approve", json={}).status_code == 422       # single use
    assert any(a["id"] == p["id"] and a["status"] == "executed" for a in c.get("/api/approvals").json())
    assert any(e["event"] == "approval_executed" for e in c.get("/api/security/audit").json()["entries"])


def test_risky_needs_executor_totp_not_app_totp(xenv):
    app, c, secret, x = authed_x(xenv)
    p = c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "web-1"}}).json()
    assert p["risk"] == "risky"
    assert c.post(f"/api/approvals/{p['id']}/approve", json={}).status_code == 403
    assert c.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": fresh_totp(secret)}).status_code == 403   # the APP's TOTP is useless
    assert x.calls == []
    r = c.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": x.code()})
    assert r.status_code == 200 and x.calls == [["docker", "restart", "web-1"]]


def test_deny_and_validation(xenv):
    app, c, secret, x = authed_x(xenv)
    p = c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "web-1"}}).json()
    assert c.post(f"/api/approvals/{p['id']}/deny").json()["status"] == "denied"
    assert c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "a;rm -rf /"}}).status_code == 422
    assert c.post("/api/approvals/propose", json={"action": "format_disk", "params": {}}).status_code == 422
    assert x.calls == []


def test_unauthenticated_and_csrf_on_approval_endpoints(xenv):
    app, c, secret, x = xenv
    assert c.get("/api/approvals").status_code == 401
    assert c.post("/api/approvals/abc/approve", json={}).status_code in (401, 403)
    csrf = login(c, secret).json()["csrf"]
    assert c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "a"}}).status_code == 403  # no CSRF header
    assert c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "a"}},
                  headers={"X-CSRF": csrf, "Origin": "https://evil.example"}).status_code == 403


# ---- the model's path
def test_brain_can_only_propose_never_execute(xenv):
    app, c, secret, x = authed_x(xenv)
    out = app.state.call_tool("propose_action", {"action": "docker_restart", "params": {"container": "web-1"}, "reason": "نشت حافظه"})
    assert out["status"].startswith("pending") and x.calls == []
    assert [i["status"] for i in x.ex.state["pending"].values()] == ["pending"]
    assert {n for n in app.state.tools if "approve" in n or "execute" in n or "run" in n} == set()
    # even a manipulated tool call cannot name a read action to sneak a mutation, or bad params
    with pytest.raises(Exception):
        app.state.call_tool("propose_action", {"action": "docker_ps"})
    with pytest.raises(Exception):
        app.state.call_tool("propose_action", {"action": "docker_restart", "params": {"container": "$(reboot)"}})
    assert x.calls == []
    assert app.state.call_tool("server_status", {})["containers"][0]["up"]


def test_brain_cannot_reach_executor_policy(xenv):
    app, c, secret, x = authed_x(xenv)
    before = json.dumps(x.ex.policy(), sort_keys=True)
    for name in ("policy_set", "set_setting", "approve"):
        with pytest.raises(Exception):
            app.state.call_tool(name, {})
    with pytest.raises(Exception):
        app.state.call_tool("propose_setting_change", {"key": "servers.deploy_recipes", "value": {"x": {"steps": [["id"]]}}})  # executor-store: not proposable
    assert json.dumps(x.ex.policy(), sort_keys=True) == before


def test_server_tools_disabled_with_module_switch(xenv):
    app, c, secret, x = authed_x(xenv)
    c.put("/api/settings", json={"changes": {"modules.servers.enabled": False}})
    assert c.get("/api/servers/status").status_code == 404 and c.get("/api/approvals").status_code == 404
    with pytest.raises(Exception):
        app.state.call_tool("propose_action", {"action": "docker_restart", "params": {"container": "a"}})


# ---- executor-enforced settings
def test_executor_setting_needs_executor_totp_app_alone_cannot_change_it(xenv):
    app, c, secret, x = authed_x(xenv)
    S = app.state.settings
    ch = {"servers.own_containers": ["katix-app-1", "web-1"]}
    with pytest.raises(Exception):
        S.apply(ch, totp_ok=True)                                         # app-side service refuses outright
    r = c.put("/api/settings", json={"changes": ch, "totp": fresh_totp(secret)})        # app TOTP only
    assert r.status_code == 403 and r.json()["detail"]["error"] == "executor_totp_required"
    r = c.put("/api/settings", json={"changes": ch, "totp": fresh_totp(secret), "executor_totp": "000000"})
    assert r.status_code == 403
    assert x.ex.policy()["own_containers"] == ["katix-app-1"]
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")             # (a successful app code opens the step-up window; close it: this case is "no app proof at all")
    r = c.put("/api/settings", json={"changes": ch, "executor_totp": x.code()})        # executor TOTP only (no app TOTP): still refused
    assert r.status_code == 403 and x.ex.policy()["own_containers"] == ["katix-app-1"]
    r = c.put("/api/settings", json={"changes": ch, "totp": fresh_totp(secret), "executor_totp": x.code()})
    assert r.status_code == 200 and x.ex.policy()["own_containers"] == ["katix-app-1", "web-1"]
    item = next(s for s in c.get("/api/settings/schema").json()["settings"] if s["key"] == "servers.own_containers")
    assert item["value"] == ["katix-app-1", "web-1"] and item["source"] == "executor" and item["changed"] is True
    # and the widened rule really changes behaviour: web-1 is now "own" -> low risk
    assert c.post("/api/approvals/propose", json={"action": "restart_own_container", "params": {"container": "web-1"}}).json()["risk"] == "low"


def test_deploy_recipe_and_expiry_via_settings(xenv):
    app, c, secret, x = authed_x(xenv)
    rec = {"site": {"steps": [["git", "pull"], ["docker", "compose", "up", "-d"]]}}
    r = c.put("/api/settings", json={"changes": {"servers.deploy_recipes": rec, "servers.approval_expiry_min": 5},
                                      "totp": fresh_totp(secret), "executor_totp": x.code()})
    assert r.status_code == 200 and x.ex.policy()["approval_expiry_s"] == 300
    assert c.put("/api/settings", json={"changes": {"servers.approval_expiry_min": 0}, "totp": fresh_totp(secret), "executor_totp": x.code()}).status_code == 422
    p = c.post("/api/approvals/propose", json={"action": "deploy", "params": {"project": "site"}}).json()
    assert p["risk"] == "risky" and p["preview"] == "git pull ; docker compose up -d"
    assert c.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": x.code()}).json()["status"] == "executed"
    assert x.calls[-2:] == [["git", "pull"], ["docker", "compose", "up", "-d"]]
    # a recipe the executor refuses
    bad = {"x": {"steps": "rm -rf /"}}
    assert c.put("/api/settings", json={"changes": {"servers.deploy_recipes": bad}, "totp": fresh_totp(secret), "executor_totp": x.code()}).status_code in (403, 422)


# ---- panic, executor down
def test_app_panic_puts_executor_in_panic(xenv):
    app, c, secret, x = authed_x(xenv)
    assert c.post("/api/security/panic", json={"on": True}).status_code == 200
    assert x.ex.state["panic"] is True
    assert c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "a"}}).status_code == 403
    assert c.post("/api/security/panic", json={"on": False, "totp": fresh_totp(secret)}).status_code == 200
    assert x.ex.state["panic"] is True                           # lifting the APP panic does not lift the executor's
    assert c.post("/api/servers/executor/panic", json={"on": False}).status_code == 403
    assert c.post("/api/servers/executor/panic", json={"on": False, "executor_totp": x.code()}).status_code == 200


def test_executor_down_is_reported_not_crashing(xenv):
    app, c, secret, x = authed_x(xenv)
    x.close()
    assert c.get("/api/servers/status").status_code == 503
    assert c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "a"}}).status_code == 503
    assert c.get("/api/servers/executor").json()["connected"] is False
    assert c.get("/api/approvals").status_code == 200            # falls back to the mirror
    x.srv = type("D", (), {"shutdown": lambda s: None, "server_close": lambda s: None})()


def test_no_executor_configured(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert app.state.executor is None
    assert c.get("/api/servers/status").status_code == 503


# ---- Telegram approvals
def tg_setup(app, x):
    fake = FakeTelegram()
    tg = TelegramClient("T", 42, client=fake.client())
    bot = TelegramBot(app, tg)
    app.state.telegram, app.state.telegram_bot = tg, bot
    app.state.notifier = Notifier(app.state.db, lambda: tg)
    app.state.settings.apply({"modules.telegram.enabled": True})
    return fake, bot


import itertools
_uid = itertools.count(1000)


def cb(data, uid=42):
    return {"update_id": next(_uid), "callback_query": {"id": "q", "from": {"id": uid}, "data": data, "message": {"chat": {"id": uid, "type": "private"}}}}


def test_telegram_low_approval_button_and_stranger_ignored(xenv):
    app, c, secret, x = authed_x(xenv)
    fake, bot = tg_setup(app, x)
    p = c.post("/api/approvals/propose", json={"action": "restart_own_container", "params": {"container": "katix-app-1"}}).json()
    asyncio.run(asyncio.sleep(0))
    asyncio.run(app.state.notifier.notify("approval", "x", [[("✅", f"ap:{p['id']}:y")]]))
    sent = [p_ for m, p_ in fake.sent if m == "sendMessage" and p_.get("reply_markup")]
    assert sent and sent[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"ap:{p['id']}:y"
    fake.push(cb(f"ap:{p['id']}:y", uid=999))            # stranger
    asyncio.run(bot.poll_once(0))
    assert x.calls == []
    fake.updates.clear()
    fake.push(cb(f"ap:{p['id']}:y"))
    asyncio.run(bot.poll_once(0))
    assert x.calls == [["docker", "restart", "katix-app-1"]]
    assert x.ex.state["pending"][p["id"]]["status"] == "executed"


def test_telegram_risky_needs_command_with_code_and_deletes_it(xenv):
    app, c, secret, x = authed_x(xenv)
    fake, bot = tg_setup(app, x)
    p = c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "web-1"}}).json()
    fake.push(cb(f"ap:{p['id']}:y"))
    asyncio.run(bot.poll_once(0))
    assert x.calls == [] and any("/approve" in t for t in fake.texts())          # asks for the code, runs nothing
    fake.updates.clear()
    fake.push(fake.msg(f"/approve {p['id']} 123456", update_id=next(_uid)))
    asyncio.run(bot.poll_once(0))
    assert x.calls == [] and any("❌" in t for t in fake.texts())                # wrong code
    fake.updates.clear()
    fake.push(fake.msg(f"/approve {p['id']} {x.code()}", update_id=next(_uid)))
    asyncio.run(bot.poll_once(0))
    assert x.calls == [["docker", "restart", "web-1"]]
    assert any(m == "deleteMessage" for m, _ in fake.sent)                       # the code-bearing message is removed
    fake.updates.clear()
    fake.push(fake.msg(f"/approve {p['id']} {x.code()}", uid=666, chat=666, update_id=next(_uid)))
    asyncio.run(bot.poll_once(0))
    assert len(x.calls) == 1


def test_telegram_deny_button(xenv):
    app, c, secret, x = authed_x(xenv)
    fake, bot = tg_setup(app, x)
    p = c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "web-1"}}).json()
    fake.push(cb(f"ap:{p['id']}:n"))
    asyncio.run(bot.poll_once(0))
    assert x.ex.state["pending"][p["id"]]["status"] == "denied" and x.calls == []
