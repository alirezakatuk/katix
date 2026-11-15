"""App-side Manager API against a REAL manager service on a unix socket (fake runtime)."""
import os, sys, tempfile, threading, time, base64
import pytest
from conftest import login, env  # noqa

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
import katix_manager as M  # noqa
from katix.integrations.manager import ManagerClient  # noqa

TSEC = "JBSWY3DPEHPK3PXP"


class TClock:
    t = time.time()

    def __call__(self):
        return self.t

    def code(self):
        self.t += 31
        return M.totp_at(TSEC, self.t)


@pytest.fixture()
def mx(env):
    app, c, secret = env
    d = tempfile.mkdtemp(prefix="kmx")
    key = b"z" * 32
    open(d + "/manager.key", "wb").write(base64.b64encode(key))
    tc = TClock()
    # the manager's request-freshness clock stays real; only its TOTP clock is steered
    m = M.Manager(d + "/state", key, TSEC, totp_clock=tc, work_root=d + "/work")
    srv = M.make_server(m, d + "/manager.sock")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.state.manager = ManagerClient(d + "/manager.sock", d + "/manager.key")
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    c.put("/api/settings", json={"changes": {"modules.manager.enabled": True}})
    yield app, c, secret, m, tc
    srv.shutdown(); m.shutdown()


def test_module_off_blocks_everything(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert c.get("/api/manager/status").status_code in (403, 404, 423)


def test_requires_login(mx):
    app, c, *_ = mx
    from fastapi.testclient import TestClient
    anon = TestClient(app, base_url="https://testserver")
    assert anon.get("/api/manager/status").status_code == 401
    assert anon.post("/api/manager/jobs", json={"prompt": "x"}).status_code in (401, 403)


def test_start_needs_stepup_then_works_and_lifecycle(mx):
    app, c, secret, m, tc = mx
    st = c.get("/api/manager/status").json()
    assert st["available"] and not st["stepup_active"]
    r = c.post("/api/manager/jobs", json={"prompt": "SAY hi\nREPORT fine"})
    assert r.status_code == 403 and r.json()["detail"]["error"] == "stepup_required"
    assert c.post("/api/manager/stepup", json={"code": "000000"}).status_code == 403
    assert c.post("/api/manager/stepup", json={"code": tc.code()}).json()["ok"]
    assert c.get("/api/manager/status").json()["stepup_active"]
    jid = c.post("/api/manager/jobs", json={"prompt": "SAY hi\nREPORT fine"}).json()["id"]
    for _ in range(100):
        j = c.get(f"/api/manager/jobs/{jid}").json()
        if j["status"] == "done":
            break
        time.sleep(0.05)
    assert j["report"] == "fine"
    assert c.get(f"/api/manager/jobs/{jid}/events").json()["events"][0]["kind"] == "text"
    assert any(e["event"] == "manager_job_start" for e in c.get("/api/security/audit").json()["entries"])


def test_stepup_is_per_session(mx):
    app, c, secret, m, tc = mx
    c.post("/api/manager/stepup", json={"code": tc.code()})
    from fastapi.testclient import TestClient
    from conftest import fresh_totp
    c2 = TestClient(app, base_url="https://testserver")
    lr = login(c2, secret, code=fresh_totp(secret)); assert "csrf" in lr.json(), lr.text
    c2.headers.update({"X-CSRF": lr.json()["csrf"]})
    assert c2.post("/api/manager/jobs", json={"prompt": "SAY x"}).status_code == 403   # other session has no step-up


def test_approval_card_flow_and_policy_via_api(mx):
    app, c, secret, m, tc = mx
    c.post("/api/manager/stepup", json={"code": tc.code()})
    jid = c.post("/api/manager/jobs", json={"prompt": "BASH docker restart shop-app-1\nREPORT x"}).json()["id"]
    for _ in range(100):
        a = c.get("/api/manager/approvals").json()["approvals"]
        if a:
            break
        time.sleep(0.05)
    assert "shop" in a[0]["plan"]
    assert c.post(f"/api/manager/approvals/{a[0]['id']}/reject").json()["status"] == "rejected"
    assert c.put("/api/manager/policy", json={"code": "111111", "changes": {"scope_katix": "propose"}}).status_code == 403
    assert c.put("/api/manager/policy", json={"code": tc.code(), "changes": {"scope_katix": "propose"}}).json()["ok"]
    assert c.get("/api/manager/policy").json()["scope_katix"] == "propose"
    assert c.put("/api/manager/policy", json={"code": tc.code(), "changes": {"katix_root": "/"}}).status_code == 422


def test_panic_stops_manager_jobs_and_blocks_new(mx):
    app, c, secret, m, tc = mx
    c.post("/api/manager/stepup", json={"code": tc.code()})
    jid = c.post("/api/manager/jobs", json={"prompt": "SLEEP 20"}).json()["id"]
    time.sleep(0.5)
    assert c.post("/api/security/panic", json={"on": True}).json()["panic"]
    for _ in range(100):
        if c.get(f"/api/manager/jobs/{jid}").json()["status"] == "stopped":
            break
        time.sleep(0.05)
    assert c.get(f"/api/manager/jobs/{jid}").json()["status"] == "stopped"
    assert c.post("/api/manager/jobs", json={"prompt": "SAY x"}).status_code == 423


def test_manager_down_gives_clean_error(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    c.put("/api/settings", json={"changes": {"modules.manager.enabled": True}})
    app.state.manager = ManagerClient("/nonexistent.sock", "/nonexistent.key")
    assert c.get("/api/manager/status").json()["available"] is False
    assert c.post("/api/manager/jobs", json={"prompt": "x"}).status_code == 503


def test_brain_has_no_manager_tool():
    from katix.brain import tools
    import inspect
    assert "manager" not in inspect.getsource(tools).lower()
