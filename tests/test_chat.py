import asyncio, os, sys
import pytest
from conftest import authed, env, sse, login  # noqa
from katix.brain.base import ClaudeCliBrain, FakeBrain

STUB = os.path.join(os.path.dirname(__file__), "stub_claude.py")


def test_chat_requires_auth(env):
    app, c, _ = env
    assert c.post("/api/chat", json={"text": "hi"}).status_code in (401, 403)
    assert c.get("/api/conversations").status_code == 401


def test_chat_roundtrip_streams_and_persists(env):
    app, c = authed(env)
    ev = sse(c.post("/api/chat", json={"text": "سلام Katix"}))
    assert ev[0]["type"] == "conv" and ev[-1]["type"] == "done"
    assert "".join(e["text"] for e in ev if e["type"] == "delta") == "پاسخ: سلام Katix"
    cid = ev[0]["conv_id"]
    msgs = c.get(f"/api/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant"]
    # follow-up includes history
    sse(c.post("/api/chat", json={"text": "دوم", "conv_id": cid}))
    last = app.state.brain_service.brain.calls[-1]
    assert [m["content"] for m in last["history"]] == ["سلام Katix", "پاسخ: سلام Katix"]
    assert len(c.get("/api/conversations").json()) == 1


def test_chat_error_is_persian_and_not_stored(env):
    app, c = authed(env)
    ev = sse(c.post("/api/chat", json={"text": "FAIL"}))
    assert ev[-1]["type"] == "error" and "خطا" in ev[-1]["message"]
    cid = ev[0]["conv_id"]
    assert [m["role"] for m in c.get(f"/api/conversations/{cid}/messages").json()] == ["user"]


def test_budget_exceeded(env):
    app, c = authed(env)
    app.state.settings.apply({"brain.hourly_limit": 1}, totp_ok=True)
    assert sse(c.post("/api/chat", json={"text": "a"}))[-1]["type"] == "done"
    ev = sse(c.post("/api/chat", json={"text": "b"}))
    assert ev[-1]["code"] == "budget_exceeded" and "سقف" in ev[-1]["message"]
    n = app.state.db.execute("SELECT COUNT(*) FROM brain_calls").fetchone()[0]
    assert n == 1  # blocked call is not a model call
    assert c.get("/api/brain/budget").json()["ok"] is False


def test_ledger_records_calls(env):
    app, c = authed(env)
    sse(c.post("/api/chat", json={"text": "abc"}))
    r = app.state.db.execute("SELECT * FROM brain_calls").fetchone()
    assert r["purpose"] == "chat" and r["ok"] == 1 and r["tokens_out"] > 0


def test_empty_and_huge_input_rejected(env):
    app, c = authed(env)
    assert c.post("/api/chat", json={"text": ""}).status_code == 422
    assert c.post("/api/chat", json={"text": "x" * 9000}).status_code == 422
    assert c.post("/api/chat", json={"text": "x", "conv_id": 999}).status_code == 404


async def _collect(brain, text):
    return [e async for e in brain.run("sys", [], text)]


def test_cli_brain_with_stub(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-leak")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "test-token")
    b = ClaudeCliBrain(binary=STUB, home=str(tmp_path))
    ev = asyncio.run(_collect(b, "hello"))
    assert [e["type"] for e in ev] == ["delta", "delta", "done"]
    assert ev[-1]["text"] == "سلام دنیا" and ev[-1]["tokens_in"] == 11


def test_cli_brain_without_any_token_says_so_and_does_not_spawn(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    b = ClaudeCliBrain(binary=STUB, home=str(tmp_path))
    assert asyncio.run(_collect(b, "hello")) == [{"type": "error", "code": "no_token"}]
    from katix.brain.chat_service import ERR_FA
    assert "setup-token" in ERR_FA["no_token"] and "تنظیمات" in ERR_FA["no_token"]


def test_cli_brain_error_and_timeout_and_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "test-token")
    b = ClaudeCliBrain(binary=STUB, home=str(tmp_path), timeout=1)
    assert asyncio.run(_collect(b, "ERR"))[-1] == {"type": "error", "code": "rate_limited"}
    assert asyncio.run(_collect(b, "HANG"))[-1] == {"type": "error", "code": "timeout"}
    b2 = ClaudeCliBrain(binary="/nonexistent/claude", home=str(tmp_path))
    assert asyncio.run(_collect(b2, "x"))[-1]["code"] == "claude_cli_missing"


def test_cli_args_disable_tools_and_no_api_key(tmp_path):
    b = ClaudeCliBrain(home=str(tmp_path))
    argv = b._argv("s", "p", tools=False)
    assert "--tools" in argv and argv[argv.index("--tools") + 1] == ""
    b.mcp_path = "/x/mcp.json"
    a2 = b._argv("s", "p", tools=True)
    assert "--strict-mcp-config" in a2 and "mcp__katix" in a2


def test_chat_api_without_token_streams_a_friendly_error(env, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    app, c = authed(env)
    app.state.brain_service.brain = ClaudeCliBrain(binary=STUB, home="/tmp/katix-notoken")
    ev = sse(c.post("/api/chat", json={"text": "سلام"}))
    err = [e for e in ev if e["type"] == "error"]
    assert err and err[0]["code"] == "no_token" and "setup-token" in err[0]["message"]
    assert ev[-1]["type"] in ("error", "done")


def test_not_configured_errors_carry_a_guide_for_the_neutral_card(env, monkeypatch):
    from katix.brain.guides import GUIDES, guide_for
    for code in ("no_token", "claude_cli_missing", "budget_exceeded", "panic", "rate_limited"):
        g = guide_for(code)
        assert g["title"] and g["text"] and g["icon"]
        if g.get("action"):
            assert g["action"]["link"].startswith("#/settings/")
    assert GUIDES["no_token"]["command"] == "claude setup-token" and GUIDES["no_token"]["action"]["link"] == "#/settings/brain"
    monkeypatch.delenv("CLAUDE_CODE_OAUTH_TOKEN", raising=False)
    app, c = authed(env)
    app.state.brain_service.brain = ClaudeCliBrain(binary=STUB, home="/tmp/katix-notoken")
    err = [e for e in sse(c.post("/api/chat", json={"text": "سلام"})) if e["type"] == "error"][0]
    assert err["guide"]["command"] == "claude setup-token" and "setup-token" in err["message"]
    # monitor explain / settings test return the same guide instead of a bare failure
    r = c.post("/api/settings/test/claude")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["guide"]["action"]["link"] == "#/settings/brain"
