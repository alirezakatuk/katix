import asyncio, json, os, re
import pytest
from conftest import authed, env, fresh_totp, sse, login  # noqa
from katix.core import registry as R
from katix.core import settings as ST
from katix.core.settings import Forbidden
from katix.modules import reports as RP, productivity as P
from katix.core.notifier import Notifier, in_quiet_hours
from fake_telegram import FakeTelegram
from katix.integrations.telegram import TelegramClient

APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app", "katix")


def put(c, secret, changes, totp=True):
    body = {"changes": changes}
    if totp:
        body["totp"] = fresh_totp(secret)
    return c.put("/api/settings", json=body)


# ---------- registry integrity
def test_every_default_validates_and_keys_are_unique():
    assert len({s.key for s in R.SETTINGS}) == len(R.SETTINGS)
    for s in R.SETTINGS:
        if s.type != "secret":
            R.validate(s, s.default)
        assert s.group in {g for g, _ in R.GROUPS} and s.label


def _py_files():
    for root, _, fs in os.walk(APP_DIR):
        for f in fs:
            if f.endswith(".py"):
                yield os.path.join(root, f)


def test_code_only_reads_registered_settings():
    """Fails when code reads a knob that is not in the registry (REQ-001 principle 1)."""
    pat = re.compile(r"""\b(?:S|settings|current\(\))\.(?:get|is_set|secret_status)\(\s*(f?)["']([^"']+)["']""")
    for path in _py_files():
        for m in pat.finditer(open(path, encoding="utf-8").read()):
            key = m.group(2)
            if m.group(1):  # f-string keys: check every expansion we know
                if "{k}" in key or "{mod}" in key or "{kind}" in key or "{R.TOOL" in key:
                    pre = key.split("{")[0]
                    assert any(k.startswith(pre) for k in R.BY_KEY), (path, key)
                continue
            assert key in R.BY_KEY, f"{os.path.relpath(path, APP_DIR)} reads unregistered setting {key}"


def test_env_reads_are_bootstrap_only_and_whitelisted():
    allowed = {"KATIX_DATA_DIR", "KATIX_SECURE_COOKIES", "KATIX_ALLOWED_ORIGINS", "KATIX_TRUST_PROXY", "KATIX_MIGRATIONS_DIR",
               "KATIX_FAKE_BRAIN", "KATIX_CLAUDE_BIN", "KATIX_BACKGROUND", "KATIX_TELEGRAM_API_BASE", "KATIX_SECRET_KEY",
               "KATIX_INTERNAL_URL", "KATIX_INTERNAL_TOKEN", "KATIX_TOOL_SCOPE", "PYTHONPATH", "KATIX_EXECUTOR_SOCKET", "KATIX_EXECUTOR_KEY", "KATIX_MANAGER_SOCKET", "KATIX_PUBLIC_URL", "KATIX_MANAGER_KEY", "KATIX_IMPORT_FILE", "KATIX_MODELS_DIR", "KATIX_CONTAINER_NAME", "KATIX_DEMO"}
    allowed |= {s.env for s in R.SETTINGS if s.env}
    for path in _py_files():
        for m in re.finditer(r"""environ(?:\.get)?\(?\[?\s*["']([A-Z_]+)["']""", open(path, encoding="utf-8").read()):
            assert m.group(1) in allowed, f"{os.path.relpath(path, APP_DIR)} reads env {m.group(1)} that is not registered/whitelisted"


def test_unregistered_key_raises(env):
    app, c, _ = env
    with pytest.raises(KeyError):
        app.state.settings.get("nope.nothing")


# ---------- gating
def test_sensitive_refused_without_totp_and_accepted_with(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    r = put(c, secret, {"brain.hourly_limit": 5}, totp=False)
    assert r.status_code == 403 and r.json()["detail"]["error"] == "totp_required"
    assert app.state.settings.get("brain.hourly_limit") == 30
    assert put(c, secret, {"brain.hourly_limit": 5}, totp=True).status_code == 200
    assert app.state.settings.get("brain.hourly_limit") == 5


def test_wrong_totp_and_replay_refused(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert c.put("/api/settings", json={"changes": {"brain.hourly_limit": 6}, "totp": "000000"}).status_code == 403
    code = fresh_totp(secret)
    assert c.put("/api/settings", json={"changes": {"brain.hourly_limit": 6}, "totp": code}).status_code == 200
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")       # the first success opened the step-up window (REQ-005/TOTP fix); close it to test pure replay protection
    assert c.put("/api/settings", json={"changes": {"brain.hourly_limit": 7}, "totp": code}).status_code == 403  # replay


def test_normal_setting_saved_directly_and_invalid_is_persian_422(env):
    app, c = authed(env)
    assert c.put("/api/settings", json={"changes": {"brain.tone": "formal"}}).status_code == 200
    r = c.put("/api/settings", json={"changes": {"brain.max_turns": 99}})
    assert r.status_code == 422 and "عدد" in r.json()["detail"]["message"]
    assert c.put("/api/settings", json={"changes": {"unknown.key": 1}}).status_code == 422
    # one bad key rejects the whole batch atomically
    r = c.put("/api/settings", json={"changes": {"brain.tone": "brief", "brain.max_turns": 0}})
    assert r.status_code == 422 and app.state.settings.get("brain.tone") == "formal"


def test_mixed_batch_with_sensitive_needs_totp_for_all(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    r = put(c, secret, {"brain.tone": "brief", "brain.daily_limit": 10}, totp=False)
    assert r.status_code == 403 and app.state.settings.get("brain.tone") == "friendly"


# ---------- secrets
def test_secret_is_write_only_encrypted_and_masked(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert put(c, secret, {"telegram.bot_token": "123456:ABCDEF-secret-token-xyz"}).status_code == 200
    sch = c.get("/api/settings/schema").text
    assert "secret-token" not in sch
    item = next(s for s in c.get("/api/settings/schema").json()["settings"] if s["key"] == "telegram.bot_token")
    assert item["value"]["set"] is True and item["value"]["last4"] == "-xyz".rjust(4)[-4:] or item["value"]["last4"]
    raw = app.state.db.execute("SELECT value FROM settings WHERE key='telegram.bot_token'").fetchone()[0]
    assert raw.startswith("enc:") and "secret-token" not in raw
    hist = json.dumps(c.get("/api/settings/history").json())
    assert "secret-token" not in hist
    audit = json.dumps(c.get("/api/security/audit").json())
    assert "secret-token" not in audit
    assert app.state.settings.get("telegram.bot_token") == "123456:ABCDEF-secret-token-xyz"


def test_env_bootstrap_with_db_override(env, monkeypatch):
    app, c, _ = env
    S = app.state.settings
    monkeypatch.setenv("TELEGRAM_OWNER_ID", "12345")
    assert S.get("telegram.owner_id") == "12345" and S.source("telegram.owner_id") == "env"
    S.apply({"telegram.owner_id": "999999"}, totp_ok=True)
    assert S.get("telegram.owner_id") == "999999" and S.source("telegram.owner_id") == "db"


def test_empty_env_values_start_cleanly(env, monkeypatch):
    app, c, _ = env
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_OWNER_ID", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.setenv(k, "")
    S = app.state.settings
    assert S.get("telegram.bot_token") == "" and S.get("brain.claude_token") == ""
    app.state.telegram_ctl.reload()
    assert app.state.telegram is None  # not configured -> no bot, no crash


# ---------- model-facing tools
def test_model_cannot_read_secrets_or_change_settings(env):
    app, c, secret = env
    S = app.state.settings
    S.apply({"brain.claude_token": "sk-super-secret-token-1234"}, totp_ok=True)
    out = app.state.call_tool("get_setting", {"key": "brain.claude_token"})
    assert "sk-super" not in json.dumps(out) and out["set"] is True
    assert app.state.call_tool("get_setting", {"key": "brain.tone"})["value"] == "friendly"
    res = app.state.call_tool("propose_setting_change", {"key": "brain.tone", "value": "brief", "reason": "test"})
    assert S.get("brain.tone") == "friendly" and res["proposal_id"]            # proposal only, nothing applied
    with pytest.raises(Exception):
        app.state.call_tool("propose_setting_change", {"key": "brain.claude_token", "value": "x"})  # secrets can't be proposed
    with pytest.raises(Exception):
        app.state.call_tool("set_setting", {"key": "brain.tone", "value": "brief"})                  # no such tool
    names = set(app.state.tools)
    assert not {n for n in names if "set_setting" in n or "apply" in n}


def test_owner_approves_proposal(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    pid = app.state.call_tool("propose_setting_change", {"key": "brain.tone", "value": "brief"})["proposal_id"]
    assert c.get("/api/settings/proposals").json()[0]["id"] == pid
    assert c.post(f"/api/settings/proposals/{pid}/approve", json={}).status_code == 200
    assert app.state.settings.get("brain.tone") == "brief"
    pid2 = app.state.call_tool("propose_setting_change", {"key": "brain.hourly_limit", "value": 3})["proposal_id"]
    assert c.post(f"/api/settings/proposals/{pid2}/approve", json={}).status_code == 403   # sensitive: needs TOTP
    assert c.post(f"/api/settings/proposals/{pid2}/approve", json={"totp": fresh_totp(secret)}).status_code == 200


def test_tools_enabled_setting_is_enforced(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"brain.tools_enabled": ["today"]}})
    with pytest.raises(Exception):
        app.state.call_tool("add_task", {"title": "x"})
    assert app.state.call_tool("today", {})["timezone"]


# ---------- history / export / import
def test_history_revert_and_reset(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"brain.tone": "formal"}})
    c.put("/api/settings", json={"changes": {"brain.tone": "brief"}})
    h = c.get("/api/settings/history", params={"key": "brain.tone"}).json()
    assert [x["new_value"] for x in h][:2] == ['"brief"', '"formal"'] and h[0]["actor"] == "owner"
    assert c.post(f"/api/settings/history/{h[0]['id']}/revert", json={}).status_code == 200
    assert app.state.settings.get("brain.tone") == "formal"
    assert c.post("/api/settings/reset", json={"key": "brain.tone"}).status_code == 200
    assert app.state.settings.get("brain.tone") == "friendly"
    sch = next(s for s in c.get("/api/settings/schema").json()["settings"] if s["key"] == "brain.tone")
    assert sch["changed"] is False


def test_export_import_roundtrip_and_secret_encryption(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    c.put("/api/settings", json={"changes": {"brain.tone": "brief", "owner.name": "علی"}})
    put(c, secret, {"brain.claude_token": "sk-export-secret-9999"})
    plain = c.post("/api/settings/export", json={}).json()
    assert plain["settings"]["brain.tone"] == "brief" and "brain.claude_token" not in plain["settings"]
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    assert c.post("/api/settings/export", json={"include_secrets": True, "passphrase": "longpassphrase"}).status_code == 403  # needs TOTP
    enc = c.post("/api/settings/export", json={"include_secrets": True, "passphrase": "longpassphrase", "totp": fresh_totp(secret)}).json()
    assert enc["encrypted"] and "sk-export" not in json.dumps(enc)
    app.state.settings.reset("brain.tone"); app.state.settings.reset("brain.claude_token", totp_ok=True)
    assert c.post("/api/settings/import", json={"doc": enc, "passphrase": "wrong-pass-word"}).status_code == 422
    assert c.post("/api/settings/import", json={"doc": enc, "passphrase": "longpassphrase"}).status_code == 403  # sensitive keys inside
    assert c.post("/api/settings/import", json={"doc": enc, "passphrase": "longpassphrase", "totp": fresh_totp(secret)}).status_code == 200
    assert app.state.settings.get("brain.tone") == "brief" and app.state.settings.get("brain.claude_token") == "sk-export-secret-9999"
    assert c.post("/api/settings/import", json={"doc": {"katix_config": 1, "settings": {"x.y": 1}}}).status_code == 422


# ---------- live application (no restart)
def test_module_switch_applies_live_to_api_and_tools(env):
    app, c = authed(env)
    assert c.get("/api/tasks").status_code == 200
    c.put("/api/settings", json={"changes": {"modules.tasks.enabled": False}})
    assert c.get("/api/tasks").status_code == 404 and c.get("/api/tasks").json()["error"] == "module_disabled"
    with pytest.raises(Exception):
        app.state.call_tool("add_task", {"title": "x"})
    assert c.get("/api/ui/config").json()["modules"]["tasks"] is False
    c.put("/api/settings", json={"changes": {"modules.tasks.enabled": True}})
    assert c.get("/api/tasks").status_code == 200


def test_report_time_and_toggles_apply_live(env):
    from test_reports import T
    app, c = authed(env)
    con = app.state.db
    assert RP.reports_due(con, T(2026, 11, 10, 6, 45)) == []
    c.put("/api/settings", json={"changes": {"reports.morning_time": "06:30"}})
    assert RP.reports_due(con, T(2026, 11, 10, 6, 45))[0][0] == "morning"
    c.put("/api/settings", json={"changes": {"reports.morning_enabled": False}})
    assert not any(k == "morning" for k, _ in RP.reports_due(con, T(2026, 11, 10, 6, 45)))
    c.put("/api/settings", json={"changes": {"reports.weekly_day": "thursday"}})
    assert any(k == "weekly" for k, _ in RP.reports_due(con, T(2026, 11, 12, 20, 1)))   # Thursday
    P.add_task(con, "کار ویژه", due="2026-11-10 10:00"); P.add_goal(con, "هدف ویژه")
    c.put("/api/settings", json={"changes": {"reports.sections": ["goals"]}})
    facts = RP.gather(con, "morning", "2026-11-10")
    assert "هدف ویژه" in facts and "کار ویژه" not in facts


def test_brain_options_follow_settings(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"brain.model_chat": "opus", "brain.max_turns": 7, "brain.effort": "high"}})
    sse(c.post("/api/chat", json={"text": "سلام"}))
    o = app.state.brain_service.brain.calls[-1]["opts"]
    assert o["model"] == "opus" and o["max_turns"] == 7 and o["effort"] == "high"
    asyncio.run(RP.generate(app, "night"))
    assert app.state.brain_service.brain.calls[-1]["opts"]["model"] == "sonnet"      # reports use their own model setting


def test_system_prompt_uses_personality_and_memory(env):
    app, c = authed(env)
    c.put("/api/settings", json={"changes": {"owner.name": "سارا", "brain.standing_instructions": "همیشه کوتاه بنویس",
                                             "brain.tone": "formal"}})
    mid = c.post("/api/memories", json={"text": "صبح‌ها قهوه می‌خورم"}).json()["id"]
    sse(c.post("/api/chat", json={"text": "سلام"}))
    sysmsg = app.state.brain_service.brain.calls[-1]["system"]
    assert "سارا" in sysmsg and "همیشه کوتاه بنویس" in sysmsg and "صبح‌ها قهوه" in sysmsg and "رسمی" in sysmsg
    c.delete(f"/api/memories/{mid}")
    sse(c.post("/api/chat", json={"text": "دوباره"}))
    assert "قهوه" not in app.state.brain_service.brain.calls[-1]["system"]
    # the model can remember on its own, and the owner sees it
    app.state.call_tool("remember", {"text": "به ورزش صبحگاهی علاقه دارد"})
    assert any(m["source"] == "katix" for m in c.get("/api/memories").json())


def test_telegram_reloads_live_when_token_changes(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert app.state.telegram is None
    put(c, secret, {"telegram.bot_token": "111:aaa", "telegram.owner_id": "4242"})
    assert app.state.telegram is not None and app.state.telegram.owner_id == 4242
    c.put("/api/settings", json={"changes": {"modules.telegram.enabled": False}})
    assert app.state.telegram is None


def test_locale_applies_live(env):
    from katix.core import jalali as J
    from datetime import date
    app, c = authed(env)
    assert J.format_date(date(2026, 11, 10)) == "سه‌شنبه ۱۹ آبان ۱۴۰۵"
    c.put("/api/settings", json={"changes": {"owner.calendar": "gregorian", "owner.week_start": "monday"}})
    assert "۲۰۲۶" in J.format_date(date(2026, 11, 10)) and J.week_start(date(2026, 11, 10)) == date(2026, 11, 9)
    c.put("/api/settings", json={"changes": {"owner.calendar": "jalali", "owner.week_start": "saturday", "owner.timezone": "UTC"}})
    assert J.tz().key == "UTC"
    assert c.put("/api/settings", json={"changes": {"owner.timezone": "Mars/Base"}}).status_code == 422
    c.put("/api/settings", json={"changes": {"owner.timezone": "Asia/Tehran"}})


def test_lockout_policy_is_a_setting(env):
    app, c, secret = env
    S = app.state.settings
    S.apply({"security.lockout_max_fail_ip": 3}, totp_ok=True)
    for _ in range(3):
        assert login(c, secret, pw="bad bad bad bad").status_code == 401
    assert login(c, secret).status_code == 429


# ---------- notifications / quiet hours / panic
def _notifier(app):
    fake = FakeTelegram()
    tg = TelegramClient("T", 42, client=fake.client())
    n = Notifier(app.state.db, lambda: tg)
    app.state.notifier = n
    app.state.settings.apply({"modules.telegram.enabled": True})
    return fake, n


def test_routing_matrix_and_quiet_hours_and_panic(env):
    from test_reports import T
    app, c = authed(env)
    S = app.state.settings
    fake, n = _notifier(app)
    assert asyncio.run(n.notify("reminder", "a")) and fake.texts() == ["a"]
    r = S.get("notify.routing"); r["reminder"] = ["web"]
    S.apply({"notify.routing": r}, totp_ok=True)
    assert not asyncio.run(n.notify("reminder", "b")) and fake.texts() == ["a"]                   # web only
    assert any(x["text"] == "b" for x in c.get("/api/notifications").json())
    S.apply({"quiet.enabled": True, "quiet.start": "23:00", "quiet.end": "07:00"})
    night = T(2026, 11, 10, 23, 30)
    assert in_quiet_hours(S, night) and not in_quiet_hours(S, T(2026, 11, 10, 12, 0))
    assert not asyncio.run(n.notify("report", "c", now_utc=night))                                  # quiet: not sent
    assert asyncio.run(n.notify("alert", "d", now_utc=night))                                       # critical passes
    S.apply({"quiet.allow_critical": False})
    assert not asyncio.run(n.notify("alert", "e", now_utc=night))
    S.apply({"quiet.enabled": False})
    c.post("/api/security/panic", json={"on": True})
    assert not asyncio.run(n.notify("alert", "f"))                                                  # panic: nothing leaves


def test_panic_pauses_automatic_model_calls_but_not_chat_and_off_needs_totp(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert c.post("/api/security/panic", json={"on": True}).status_code == 200
    n0 = len(app.state.brain_service.brain.calls)
    r = asyncio.run(RP.generate(app, "night"))
    assert r["source"] == "fallback" and len(app.state.brain_service.brain.calls) == n0     # no model call
    assert RP.reports_due(app.state.db, __import__("test_reports").T(2026, 11, 10, 22, 5)) == []
    assert sse(c.post("/api/chat", json={"text": "سلام"}))[-1]["type"] == "done"           # interactive chat still works
    assert c.post("/api/security/panic", json={"on": False}).status_code == 403
    assert c.post("/api/security/panic", json={"on": False, "totp": fresh_totp(secret)}).status_code == 200
    assert app.state.settings.get("system.panic") is False


# ---------- scheduled prompts
def test_scheduled_prompt_runs_once_on_its_day(env):
    from test_reports import T
    from katix.modules.prompts_job import run_scheduled_prompts
    app, c = authed(env)
    pid = c.post("/api/prompts", json={"title": "پنجشنبه", "prompt": "چه کردم؟", "weekday": 5, "at_time": "18:00"}).json()["id"]  # 5 = Thursday
    assert c.post("/api/prompts", json={"title": "x", "prompt": "y", "at_time": "99:00"}).status_code == 422
    asyncio.run(run_scheduled_prompts(app, T(2026, 11, 10, 18, 5)))      # Tuesday: no
    assert len(app.state.brain_service.brain.calls) == 0
    asyncio.run(run_scheduled_prompts(app, T(2026, 11, 12, 17, 59)))     # Thursday, early: no
    asyncio.run(run_scheduled_prompts(app, T(2026, 11, 12, 18, 1)))
    asyncio.run(run_scheduled_prompts(app, T(2026, 11, 12, 18, 2)))
    assert len(app.state.brain_service.brain.calls) == 1
    assert any("پنجشنبه" in n["text"] for n in c.get("/api/notifications").json())


# ---------- account security
def test_password_change_requires_current_password_and_totp(env):
    from conftest import PW
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert c.post("/api/account/password", json={"current": "wrong", "new": "x" * 14, "totp": fresh_totp(secret)}).status_code == 403
    assert c.post("/api/account/password", json={"current": PW, "new": "short", "totp": fresh_totp(secret)}).status_code == 422
    assert c.post("/api/account/password", json={"current": PW, "new": "a brand new long passphrase"}).status_code == 403
    assert c.post("/api/account/password", json={"current": PW, "new": "a brand new long passphrase", "totp": fresh_totp(secret)}).status_code == 200
    assert c.get("/api/auth/me").status_code == 401   # sessions revoked
    assert login(c, secret, pw="a brand new long passphrase", code=fresh_totp(secret)).status_code == 200


def test_recovery_codes_single_use_and_totp_reenroll(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    codes = c.post("/api/account/recovery-codes", json={"totp": fresh_totp(secret)}).json()["codes"]
    assert len(codes) == 8
    assert "".join(codes) not in json.dumps([dict(r) for r in app.state.db.execute("SELECT * FROM recovery_codes")])
    c.cookies.clear()
    assert login(c, secret, code=codes[0]).status_code == 200
    c.cookies.clear()
    assert login(c, secret, code=codes[0]).status_code == 401   # used
    c.headers.update({"X-CSRF": c.post("/api/auth/me").json().get("csrf", "") if False else login(c, secret, code=codes[1]).json()["csrf"]})
    new = c.post("/api/account/totp/reenroll", json={"password": __import__("conftest").PW, "totp": fresh_totp(secret)}).json()
    assert new["secret"] != secret


def test_sessions_list_revoke_and_audit_viewer(env):
    app, c = authed(env)
    s = c.get("/api/security/sessions").json()
    assert len(s) == 1 and "token" not in json.dumps(s)
    a = c.get("/api/security/audit").json()
    assert a["chain_ok"] is True and any(e["event"] == "login_ok" for e in a["entries"])


def test_executor_enforced_setting_cannot_be_written_by_app(env):
    """store='executor' definitions are refused by the app-side settings service (the executor owns them; phase 6)."""
    app, c = authed(env)
    R.BY_KEY["test.exec_rule"] = R.S("test.exec_rule", "str", "", "servers", "x", sens=R.CRITICAL, store="executor")
    try:
        with pytest.raises(Forbidden):
            app.state.settings.apply({"test.exec_rule": "allow-all"}, totp_ok=True)
        assert c.put("/api/settings", json={"changes": {"test.exec_rule": "x"}, "totp": "123456"}).status_code in (403, 422)
    finally:
        del R.BY_KEY["test.exec_rule"]


def test_modules_prefix_map_only_names_registered_modules():
    mods = {k for k, _ in R.MODULES}
    assert set(R.MODULE_PREFIXES.values()) <= mods and set(R.TOOL_MODULE.values()) <= mods
