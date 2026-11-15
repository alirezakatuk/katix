"""Phase 6 against the real stack: real executor process (own temp dirs), real docker for read actions, a harmless sandbox container."""
import os, re, time
import pyotp


def run(C, check, sse):
    from totp_util import code

    @check("executor connected; read-only status from real docker (no approval needed)")
    def _():
        assert C.get("/api/servers/executor").json()["connected"] is True
        st = C.get("/api/servers/status").json()
        names = [c["name"] for c in st["containers"]]
        assert "katix-sandbox" in names and "katixe2e-app-1" in names

    @check("executor-owned setting (applied in the bundle) changed behaviour live: sandbox is now 'own' => low risk")
    def _():
        r = C.put("/api/settings", json={"changes": {"servers.own_containers": ["katixe2e-app-1", "katix-sandbox", "x-other"]}, "totp": "123456"})
        assert r.status_code == 403                                                        # a guessed/other code never changes executor policy
        p = C.post("/api/approvals/propose", json={"action": "restart_own_container", "params": {"container": "katix-sandbox"}}).json()
        assert p["risk"] == "low", p

    @check("low action: proposal runs nothing; approval restarts the sandbox exactly once")
    def _():
        items = C.get("/api/approvals").json()
        p = next(i for i in items if i["status"] == "pending")
        before = [c for c in C.get("/api/servers/status").json()["containers"] if c["name"] == "katix-sandbox"][0]["status"]
        r = C.post(f"/api/approvals/{p['id']}/approve", json={})
        assert r.status_code == 200 and r.json()["status"] == "executed", r.text
        after = [c for c in C.get("/api/servers/status").json()["containers"] if c["name"] == "katix-sandbox"][0]["status"]
        assert re.search(r"Up (Less than a second|\d+ seconds?)", after), (before, after)
        assert C.post(f"/api/approvals/{p['id']}/approve", json={}).status_code == 422

    @check("risky action: refused without/with wrong/with APP code, runs with the executor code")
    def _():
        p = C.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "katix-sandbox"}, "reason": "e2e"}).json()
        assert p["risk"] == "risky"
        assert C.post(f"/api/approvals/{p['id']}/approve", json={}).status_code == 403
        assert C.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": "000000"}).status_code == 403
        import pyotp as _p
        assert C.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": _p.TOTP(os.environ["E2E_TOTP"]).now()}).status_code == 403   # the web login's code is useless here
        r = C.post(f"/api/approvals/{p['id']}/approve", json={"executor_totp": code("x")})
        assert r.status_code == 200 and r.json()["status"] == "executed", r.text

    @check("injection-shaped parameters and unknown actions are refused")
    def _():
        for body in ({"action": "docker_restart", "params": {"container": "x; reboot"}}, {"action": "docker_restart", "params": {"container": "$(id)"}},
                     {"action": "bash", "params": {"cmd": "id"}}):
            assert C.post("/api/approvals/propose", json=body).status_code == 422

    @check("executor audit is a valid hash chain and records the steps")
    def _():
        a = C.get("/api/servers/audit").json()
        assert a["chain_ok"] is True and {"proposed", "approved", "executed", "policy_changed"} <= {e["event"] for e in a["entries"]}

    @check("brain-facing path: approvals created by 'brain' are pending only (app audit shows owner decisions)")
    def _():
        assert any(e["event"] == "approval_executed" for e in C.get("/api/security/audit").json()["entries"])
