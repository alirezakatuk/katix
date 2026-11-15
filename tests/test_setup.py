import time
import pytest
import pyotp
from conftest import env  # noqa
from katix.api import setup as SU
from katix.core import security as sec


def fresh(env):
    """env fixture inserts an owner; for onboarding tests we need a blank installation."""
    app, c, secret = env
    app.state.db.execute("DELETE FROM owner")
    app.state.db.execute("DELETE FROM sessions")
    return app, c


def code_for(secret):
    # steps the module clock so TOTP replay protection never collides across calls
    import katix.core.security as s
    s._now = lambda: time.time() + 3000
    return pyotp.TOTP(secret).at(time.time() + 3000)


def test_setup_closed_without_token_and_bad_tokens_throttled(env):
    app, c = fresh(env)
    assert c.get("/api/setup/status").json() == {"needed": True}
    assert c.post("/api/setup/begin", json={"token": "nope"}).status_code == 403
    assert c.post("/api/setup/finish", json={"token": "nope", "password": "a" * 14, "totp": "123456"}).status_code == 403
    assert app.state.db.execute("SELECT COUNT(*) FROM owner").fetchone()[0] == 0
    for _ in range(12):
        c.post("/api/setup/begin", json={"token": "x"})
    assert c.post("/api/setup/begin", json={"token": "x"}).status_code == 429


def test_full_flow_creates_owner_logs_in_and_token_dies(env):
    app, c = fresh(env)
    tok = SU.issue_token(app.state.db)
    assert app.state.db.execute("SELECT token_hash FROM setup_tokens").fetchone()[0] != tok          # only the hash is stored
    b = c.post("/api/setup/begin", json={"token": tok}).json()
    assert b["uri"].startswith("otpauth://totp/") and "Katix" in b["uri"]
    assert c.post("/api/setup/begin", json={"token": tok}).json()["secret"] == b["secret"]         # reload-safe: same secret
    assert c.post("/api/setup/finish", json={"token": tok, "password": "short", "totp": "000000"}).status_code == 422
    assert c.post("/api/setup/finish", json={"token": tok, "password": "a-long-enough-password", "totp": "000000"}).status_code == 422   # wrong code proves nothing
    assert app.state.db.execute("SELECT COUNT(*) FROM owner").fetchone()[0] == 0
    r = c.post("/api/setup/finish", json={"token": tok, "password": "a-long-enough-password", "totp": code_for(b["secret"])})
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 8
    assert c.get("/api/auth/me").json()["authenticated"] is True                                   # session cookie set
    # token is dead, setup closed forever
    assert c.post("/api/setup/begin", json={"token": tok}).status_code == 409
    assert c.get("/api/setup/status").json() == {"needed": False}
    # normal login works with the chosen password + a recovery code
    from fastapi.testclient import TestClient
    c2 = TestClient(app, base_url="https://testserver")
    assert c2.post("/api/auth/login", json={"password": "a-long-enough-password", "totp": r.json()["recovery_codes"][0]}).status_code == 200
    assert any(e["event"] == "owner_setup_done" for e in c.get("/api/security/audit").json()["entries"])


def test_token_expires_and_new_link_replaces_old(env):
    app, c = fresh(env)
    t1 = SU.issue_token(app.state.db, ttl_s=1, now=time.time() - 10)           # already expired
    assert c.post("/api/setup/begin", json={"token": t1}).status_code == 403
    t2 = SU.issue_token(app.state.db)
    t3 = SU.issue_token(app.state.db)                                          # issuing again kills the previous unused link
    assert c.post("/api/setup/begin", json={"token": t2}).status_code == 403
    assert c.post("/api/setup/begin", json={"token": t3}).status_code == 200


def test_cannot_issue_or_use_when_owner_exists(env):
    app, c, secret = env
    with pytest.raises(ValueError):
        SU.issue_token(app.state.db)
    tok = "forged"
    assert c.post("/api/setup/finish", json={"token": tok, "password": "a" * 14, "totp": "123456"}).status_code == 409


def test_token_is_single_use_under_race(env):
    app, c = fresh(env)
    tok = SU.issue_token(app.state.db)
    secret = c.post("/api/setup/begin", json={"token": tok}).json()["secret"]
    body = {"token": tok, "password": "a-long-enough-password", "totp": code_for(secret)}
    assert c.post("/api/setup/finish", json=body).status_code == 200
    body["totp"] = code_for(secret)
    assert c.post("/api/setup/finish", json=body).status_code in (403, 409)
    assert app.state.db.execute("SELECT COUNT(*) FROM owner").fetchone()[0] == 1


def test_setup_page_served_and_cli_prints_link(env, capsys, monkeypatch):
    app, c = fresh(env)
    r = c.get("/setup")
    assert r.status_code == 200 and "/js/main.js" in r.text and r.headers["cache-control"] == "no-store"
    from katix import admin
    monkeypatch.setenv("KATIX_PUBLIC_URL", "https://example.test")
    assert admin.main(["admin", "setup-link"]) == 0
    out = capsys.readouterr().out
    assert "https://example.test/setup#" in out
