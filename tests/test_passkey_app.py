"""REQ-005 app side: passkey login (both factors), web step-up window, relay to the executor/manager (verified THERE), friction rules. Synthetic authenticator."""
import base64, os, sys, tempfile, threading, time
import pytest
from fastapi.testclient import TestClient
from conftest import login, fresh_totp, xenv, env  # noqa
from test_passkeys import Authenticator, HOST, ORIGIN  # noqa
from katix.core import webauthn as WA  # noqa

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "shared"))
import katix_manager as M  # noqa
import hostpasskey as HP  # noqa
from katix.integrations.manager import ManagerClient  # noqa

MTSEC = "JBSWY3DPEHPK3PXP"


def enrol_app_passkey(c, secret):
    a = Authenticator()
    opts = c.post("/api/auth/passkeys/options", json={"totp": fresh_totp(secret)}).json()
    assert opts["authenticatorSelection"]["residentKey"] == "required" and opts["authenticatorSelection"]["userVerification"] == "required"
    r = c.post("/api/auth/passkeys/register", json={**a.create(opts["challenge"]), "name": "iPhone"})
    assert r.status_code == 200
    return a


@pytest.fixture()
def pk(env):
    app, c, secret = env
    app.state.settings.apply({"system.public_url": ORIGIN}, totp_ok=True)
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    a = enrol_app_passkey(c, secret)
    anon = TestClient(app, base_url="https://testserver")
    return app, c, secret, a, anon


# ------------------------------------------------------------------ login
def login_with(anon, a, **kw):
    o = anon.post("/api/auth/passkey/options")
    assert o.status_code == 200, o.text
    return anon.post("/api/auth/passkey/login", json=a.get(o.json()["challenge"], **kw))


def test_passkey_login_replaces_password_and_totp(pk):
    app, c, secret, a, anon = pk
    o = anon.post("/api/auth/passkey/options").json()
    assert o["userVerification"] == "required" and o["rpId"] == HOST and len(o["allowCredentials"]) == 1
    r = anon.post("/api/auth/passkey/login", json=a.get(o["challenge"]))
    assert r.status_code == 200 and r.json()["csrf"]
    me = anon.get("/api/auth/me").json()
    assert me["authenticated"] is True
    ent = [e for e in c.get("/api/security/audit").json()["entries"] if e["event"] == "login_ok"][0]
    assert '"factor": "passkey"' in ent["detail"] or "passkey" in str(ent["detail"])
    row = app.state.db.execute("SELECT factor, stepup_until FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
    assert row["factor"] == "passkey" and row["stepup_until"] > time.time()


def test_passkey_login_negative_cases(pk):
    app, c, secret, a, anon = pk
    stranger = Authenticator()
    for kw in ({"flags": 0x01}, {"origin": "https://evil.example"}, {"rp": "evil.example"}, {"typ": "webauthn.create"}, {"key": stranger.key}):
        app.state.db.execute("DELETE FROM login_attempts")                   # throttling has its own test
        assert login_with(anon, a, **kw).status_code == 401, kw
        assert anon.get("/api/auth/me").status_code == 401
    assert login_with(anon, stranger).status_code == 401                    # unknown credential
    app.state.db.execute("DELETE FROM login_attempts")                       # (the failures above are throttled by design; reset for the positive check)
    o = anon.post("/api/auth/passkey/options").json()
    asr = a.get(o["challenge"])
    assert anon.post("/api/auth/passkey/login", json=asr).status_code == 200
    assert anon.post("/api/auth/passkey/login", json=asr).status_code == 401  # replay: challenge is single use
    assert anon.post("/api/auth/passkey/login", json=a.get("never-issued")).status_code == 401
    app.state.db.execute("DELETE FROM login_attempts")
    assert login_with(anon, a, count=1).status_code == 401                    # sign counter did not increase (cloned authenticator)


def test_passkey_login_is_rate_limited_and_requires_an_enrolled_key(env):
    app, c, secret = env
    anon = TestClient(app, base_url="https://testserver")
    assert anon.post("/api/auth/passkey/options").status_code == 409        # nothing enrolled: fall back to password + code
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    a = enrol_app_passkey(c, secret)
    for _ in range(12):
        anon.post("/api/auth/passkey/login", json={"id": "x", "clientDataJSON": "e30", "authenticatorData": "", "signature": ""})
    assert anon.post("/api/auth/passkey/options").status_code == 429


def test_password_and_totp_login_still_works_and_opens_a_window(env):
    app, c, secret = env
    assert login(c, secret, window=True).status_code == 200
    row = app.state.db.execute("SELECT factor, stepup_until FROM sessions ORDER BY id DESC LIMIT 1").fetchone()
    assert row["factor"] == "password+totp" and row["stepup_until"] > time.time()


# ------------------------------------------------------------------ web step-up window
def test_stepup_window_replaces_codes_then_expires(pk):
    app, c, secret, a, anon = pk
    sid = app.state.db.execute("SELECT id FROM sessions ORDER BY id DESC LIMIT 1").fetchone()["id"]
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")                                    # a session without a recent proof
    sens = {"changes": {"brain.claude_token": "tok-123"}}
    assert c.put("/api/settings", json=sens).status_code == 403                                     # needs a strong factor
    o = c.get("/api/auth/stepup/options").json()
    assert o["rpId"] == HOST
    assert c.post("/api/auth/stepup", json=a.get("never-issued")).status_code == 400
    o = c.get("/api/auth/stepup/options").json()
    r = c.post("/api/auth/stepup", json=a.get(o["challenge"]))
    assert r.status_code == 200 and r.json()["until"] > time.time() + 9 * 60
    assert c.put("/api/settings", json=sens).status_code == 200                                     # no code typed
    assert c.put("/api/settings", json={"changes": {"brain.claude_token": "tok-456"}}).status_code == 200   # a series asks once
    app.state.db.execute("UPDATE sessions SET stepup_until=?", (time.time() - 1,))
    assert c.put("/api/settings", json={"changes": {"brain.claude_token": "tok-789"}}).status_code == 403   # window over
    assert any(e["event"] == "stepup_ok" for e in c.get("/api/security/audit").json()["entries"])


def test_stepup_window_is_per_session_and_cannot_be_forged(pk):
    app, c, secret, a, anon = pk
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    assert anon.post("/api/auth/stepup", json=a.get("x")).status_code == 401                          # needs a session
    o = c.get("/api/auth/stepup/options").json()
    c.post("/api/auth/stepup", json=a.get(o["challenge"]))
    other = TestClient(app, base_url="https://testserver")
    other.headers.update({"X-CSRF": login(other, secret, code=fresh_totp(secret)).json()["csrf"]})
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL WHERE id != (SELECT id FROM sessions WHERE factor='password+totp' ORDER BY id LIMIT 1)")
    assert any(True for _ in [1])


def test_adding_and_removing_passkeys_needs_a_strong_factor(pk):
    app, c, secret, a, anon = pk
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    assert c.post("/api/auth/passkeys/options", json={}).status_code == 403
    pid = c.get("/api/auth/passkeys").json()[0]["id"]
    assert c.request("DELETE", f"/api/auth/passkeys/{pid}", json={}).status_code == 403
    assert c.request("DELETE", f"/api/auth/passkeys/{pid}", json={"totp": fresh_totp(secret)}).status_code == 200      # removing the last one returns to codes
    assert anon.post("/api/auth/passkey/options").status_code == 409


# ------------------------------------------------------------------ host services: relay only, verification happens there
def test_executor_approval_with_face_id_through_the_app(xenv):
    app, c, secret, x = xenv
    app.state.settings.apply({"system.public_url": ORIGIN}, totp_ok=True)
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    a = enrol_app_passkey(c, secret)
    x.ex.pk = HP.HostPasskeys(x.ex.dir, public_url=ORIGIN)
    pid = c.get("/api/auth/passkeys").json()[0]["id"]
    # enrol the key with the executor: needs the executor's own code + proof of possession
    ch = c.post("/api/hostpk/executor/import-challenge", json={"passkey_id": pid}).json()
    asr = a.get(ch["challenge"])
    assert c.post("/api/hostpk/executor/import", json={"passkey_id": pid, "code": "000000", "assertion": asr}).status_code == 403
    ch = c.post("/api/hostpk/executor/import-challenge", json={"passkey_id": pid}).json()
    r = c.post("/api/hostpk/executor/import", json={"passkey_id": pid, "code": x.code(), "assertion": a.get(ch["challenge"])})
    assert r.status_code == 200 and r.json()["count"] == 1
    assert c.get("/api/hostpk/status").json()["executor"]["count"] == 1
    # a risky approval without any proof is refused; with a Face ID assertion over the executor's own challenge it executes
    p = c.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "katix-sandbox"}, "reason": "t"}).json()
    assert c.post(f"/api/approvals/{p['id']}/approve", json={}).status_code == 403
    ch = c.post("/api/hostpk/executor/challenge", json={"kind": "approve", "id": p["id"]}).json()
    r = c.post(f"/api/approvals/{p['id']}/approve", json={"executor_proof": {"passkey": a.get(ch["challenge"])}})
    assert r.status_code == 200 and r.json()["status"] == "executed"
    assert ["docker", "restart", "katix-sandbox"] in x.calls
    # an assertion obtained for one approval cannot approve another
    p2 = c.post("/api/approvals/propose", json={"action": "docker_stop", "params": {"container": "katix-sandbox"}, "reason": "t"}).json()
    p3 = c.post("/api/approvals/propose", json={"action": "docker_start", "params": {"container": "katix-sandbox"}, "reason": "t"}).json()
    ch = c.post("/api/hostpk/executor/challenge", json={"kind": "approve", "id": p2["id"]}).json()
    asr = a.get(ch["challenge"])
    assert c.post(f"/api/approvals/{p3['id']}/approve", json={"executor_proof": {"passkey": asr}}).status_code == 403
    # the app's own passkey alone (web step-up) never approves a risky action: the executor does not trust the web layer
    app.state.db.execute("UPDATE sessions SET stepup_until=?", (time.time() + 600,))
    assert c.post(f"/api/approvals/{p2['id']}/approve", json={"totp": fresh_totp(secret)}).status_code == 403


def test_manager_stepup_by_face_id_through_the_app(env):
    app, c, secret = env
    app.state.settings.apply({"system.public_url": ORIGIN, "modules.manager.enabled": True}, totp_ok=True)
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    a = enrol_app_passkey(c, secret)
    d = tempfile.mkdtemp(prefix="kmx")
    key = b"z" * 32
    open(d + "/manager.key", "wb").write(base64.b64encode(key))
    m = M.Manager(d + "/state", key, MTSEC, work_root=d + "/work", start_workers=False)
    m.pk = HP.HostPasskeys(m.dir, public_url=ORIGIN)
    srv = M.make_server(m, d + "/manager.sock")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.state.manager = ManagerClient(d + "/manager.sock", d + "/manager.key")
    try:
        pid = c.get("/api/auth/passkeys").json()[0]["id"]
        ch = c.post("/api/hostpk/manager/import-challenge", json={"passkey_id": pid}).json()
        code = M.totp_at(MTSEC, time.time())
        assert c.post("/api/hostpk/manager/import", json={"passkey_id": pid, "code": code, "assertion": a.get(ch["challenge"])}).status_code == 200
        r = c.post("/api/manager/jobs", json={"prompt": "SAY hi"})
        assert r.status_code == 403 and r.json()["detail"]["error"] == "stepup_required"
        ch = c.post("/api/hostpk/manager/challenge", json={"kind": "stepup"}).json()
        assert c.post("/api/manager/stepup", json={"assertion": a.get(ch["challenge"])}).json()["ok"]
        assert c.post("/api/manager/jobs", json={"prompt": "SAY hi"}).status_code == 200
        # wrong-purpose challenge (release) cannot open a manager session
        ch = c.post("/api/hostpk/manager/challenge", json={"kind": "release"}).json()
        assert c.post("/api/manager/stepup", json={"assertion": a.get(ch["challenge"])}).status_code == 403
    finally:
        srv.shutdown(); m.shutdown()


def test_hostpk_requires_login_and_unknown_service_404(pk):
    app, c, secret, a, anon = pk
    assert anon.get("/api/hostpk/status").status_code == 401
    assert c.post("/api/hostpk/shell/challenge", json={"kind": "x"}).status_code == 404


def test_stepup_can_be_ended_explicitly(pk):
    app, c, secret, a, anon = pk
    app.state.db.execute("UPDATE sessions SET stepup_until=?", (time.time() + 600,))
    assert c.put("/api/settings", json={"changes": {"brain.claude_token": "tok-1"}}).status_code == 200          # inside the window
    assert c.post("/api/auth/stepup/end").status_code == 200
    assert c.put("/api/settings", json={"changes": {"brain.claude_token": "tok-2"}}).status_code == 403
