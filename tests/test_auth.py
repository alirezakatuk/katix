import pyotp
from conftest import login, PW
from katix.core import db as dbm


def test_unauthenticated_api_is_401(env):
    app, c, _ = env
    assert c.get("/api/auth/me").status_code == 401
    assert c.post("/api/auth/logout").status_code in (401, 403)


def test_login_success_and_cookie_flags(env):
    app, c, secret = env
    r = login(c, secret)
    assert r.status_code == 200 and r.json()["csrf"]
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "secure" in sc and "samesite=strict" in sc
    assert c.get("/api/auth/me").status_code == 200


def test_wrong_password_and_wrong_totp_look_the_same(env):
    app, c, secret = env
    a = login(c, secret, pw="nope nope nope nope")
    b = login(c, secret, code="000000")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_totp_replay_rejected(env):
    app, c, secret = env
    code = pyotp.TOTP(secret).now()
    assert login(c, secret, code=code).status_code == 200
    c.cookies.clear()
    assert login(c, secret, code=code).status_code == 401


def test_lockout_after_failures(env):
    app, c, secret = env
    for _ in range(5):
        assert login(c, secret, pw="bad bad bad bad").status_code == 401
    assert login(c, secret).status_code == 429  # even the right credentials are refused


def test_csrf_required_and_origin_checked(env):
    app, c, secret = env
    csrf = login(c, secret).json()["csrf"]
    assert c.post("/api/auth/logout").status_code == 403
    assert c.post("/api/auth/logout", headers={"X-CSRF": "wrong"}).status_code == 403
    r = c.post("/api/auth/logout", headers={"X-CSRF": csrf, "Origin": "https://evil.example"})
    assert r.status_code == 403
    assert c.post("/api/auth/logout", headers={"X-CSRF": csrf}).status_code == 200
    assert c.get("/api/auth/me").status_code == 401


def test_logout_all_revokes_other_sessions(env):
    app, c, secret = env
    csrf = login(c, secret).json()["csrf"]
    other_tok, _ = __import__("katix.core.security", fromlist=["x"]).create_session(app.state.db, "x", 1)
    c.post("/api/auth/logout-all", headers={"X-CSRF": csrf})
    c.cookies.set("katix_session", other_tok)
    assert c.get("/api/auth/me").status_code == 401


def test_security_headers_and_static_shell(env):
    app, c, _ = env
    r = c.get("/")
    assert r.status_code == 200 and 'dir="rtl"' in r.text and 'lang="fa"' in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"


def test_expired_session_rejected(env):
    app, c, secret = env
    login(c, secret)
    app.state.db.execute("UPDATE sessions SET expires_at='2000-01-01T00:00:00Z'")
    assert c.get("/api/auth/me").status_code == 401


def test_audit_chain_valid_and_tamper_detected(env):
    app, c, secret = env
    login(c, secret)
    login(c, secret, pw="bad bad bad bad")
    con = app.state.db
    assert dbm.verify_audit_chain(con)
    con.execute("UPDATE audit_log SET event='x' WHERE id=1")
    assert not dbm.verify_audit_chain(con)


def test_no_secrets_in_audit(env):
    app, c, secret = env
    login(c, secret)
    rows = app.state.db.execute("SELECT detail FROM audit_log").fetchall()
    assert all(PW not in r[0] and secret not in r[0] for r in rows)
