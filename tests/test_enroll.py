"""Second/third authenticator enrolment: each service's secret is revealed ONCE, only after a fresh web TOTP, never again until a host command re-issues it."""
import base64, os, sys, tempfile, threading, time
import pytest
from conftest import login, fresh_totp, xenv, env  # noqa

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "executor"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
import katix_manager as M  # noqa
import katix_executor as X  # noqa
from katix.integrations.manager import ManagerClient  # noqa


def authed(c, secret):
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})


@pytest.fixture()
def both(xenv):
    app, c, secret, x = xenv
    d = tempfile.mkdtemp(prefix="kmx")
    key = b"z" * 32
    open(d + "/manager.key", "wb").write(base64.b64encode(key))
    m = M.Manager(d + "/state", key, "JBSWY3DPEHPK3PXP", work_root=d + "/work", start_workers=False)
    srv = M.make_server(m, d + "/manager.sock")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.state.manager = ManagerClient(d + "/manager.sock", d + "/manager.key")
    authed(c, secret)
    yield app, c, secret, x, m, d
    srv.shutdown(); m.shutdown()


@pytest.mark.parametrize("which", ["executor", "manager"])
def test_reveal_needs_fresh_web_totp_then_works_once(both, which):
    app, c, secret, x, m, d = both
    st = c.get("/api/account/enroll").json()
    assert st[which] == {"available": True, "shown": False}
    assert c.post(f"/api/account/enroll/{which}", json={}).status_code == 403                       # no code
    assert c.post(f"/api/account/enroll/{which}", json={"totp": "000000"}).status_code == 403       # wrong code
    assert c.get("/api/account/enroll").json()[which]["shown"] is False                              # failed attempts reveal nothing
    r = c.post(f"/api/account/enroll/{which}", json={"totp": fresh_totp(secret)})
    assert r.status_code == 200
    j = r.json()
    assert j["uri"].startswith("otpauth://totp/Katix%20" + which) and f"secret={j['secret']}" in j["uri"]
    # never again
    r2 = c.post(f"/api/account/enroll/{which}", json={"totp": fresh_totp(secret)})
    assert r2.status_code == 409 and r2.json()["detail"]["error"] == "already_shown"
    assert j["secret"] not in r2.text
    assert c.get("/api/account/enroll").json()[which]["shown"] is True
    assert any(e["event"] == "enroll_revealed" for e in c.get("/api/security/audit").json()["entries"])


def test_requires_session_and_unknown_service(both):
    app, c, secret, x, m, d = both
    from fastapi.testclient import TestClient
    anon = TestClient(app, base_url="https://testserver")
    assert anon.get("/api/account/enroll").status_code == 401
    assert anon.post("/api/account/enroll/manager", json={"totp": "123456"}).status_code in (401, 403)
    assert c.post("/api/account/enroll/shell", json={"totp": fresh_totp(secret)}).status_code == 404


def test_services_audit_and_reissue_only_by_host_command(both, tmp_path):
    app, c, secret, x, m, d = both
    c.post("/api/account/enroll/manager", json={"totp": fresh_totp(secret)})
    assert os.path.exists(os.path.join(m.dir, "enroll.shown"))
    assert any(e["event"] == "enroll_revealed" for e in m.store.audit_tail(50)["entries"])
    # the app has no way to clear the flag; the host command does
    with pytest.raises(Exception):
        c.delete("/api/account/enroll/manager").raise_for_status()
    old = os.environ.get("KATIX_MGR_DIR"), os.environ.get("KATIX_RUN_DIR")
    os.environ["KATIX_MGR_DIR"], os.environ["KATIX_RUN_DIR"] = m.dir, str(tmp_path)
    try:
        assert M.main(["katix_manager.py", "enroll-reset"]) == 0
    finally:
        for k, v in zip(("KATIX_MGR_DIR", "KATIX_RUN_DIR"), old):
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    assert not os.path.exists(os.path.join(m.dir, "enroll.shown"))
    assert c.post("/api/account/enroll/manager", json={"totp": fresh_totp(secret)}).status_code == 200


def test_services_unavailable_is_clean(both):
    app, c, secret, x, m, d = both
    app.state.manager = ManagerClient("/nonexistent.sock", "/nonexistent.key")
    assert c.get("/api/account/enroll").json()["manager"] == {"available": False, "shown": None}
    assert c.post("/api/account/enroll/manager", json={"totp": fresh_totp(secret)}).status_code == 503


def test_service_level_one_shot_is_atomic_under_race(tmp_path):
    ex = X.Executor(str(tmp_path), b"k" * 32, "JBSWY3DPEHPK3PXP")
    results = []
    def go():
        try: results.append(ex.op_enroll_reveal({}))
        except X.Refused as e: results.append(e.code)
    ts = [threading.Thread(target=go) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(isinstance(r, dict) for r in results) == 1 and results.count("already_shown") == 7
