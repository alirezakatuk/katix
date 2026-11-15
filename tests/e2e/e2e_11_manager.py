"""Manager service (host process, FAKE runtime, temp dirs) driven through the real app over HTTP. Never touches any project except its own temp work root."""
import time
from totp_util import code


def run(C, check, sse):
    def wait_job(jid, states, t=20):
        for _ in range(int(t * 10)):
            j = C.get(f"/api/manager/jobs/{jid}").json()
            if j["status"] in states:
                return j
            time.sleep(0.1)
        raise AssertionError(f"job {jid} stuck in {j['status']}")

    @check("manager: module is off by default; when on, starting a job needs a step-up verified by the manager service")
    def _():
        assert C.get("/api/manager/status").status_code in (403, 404)
        assert C.put("/api/settings", json={"changes": {"modules.manager.enabled": True}}).status_code == 200
        st = C.get("/api/manager/status").json()
        assert st["available"] and not st["stepup_active"]
        r = C.post("/api/manager/jobs", json={"prompt": "SAY hi"})
        assert r.status_code == 403 and r.json()["detail"]["error"] == "stepup_required"
        assert C.post("/api/manager/stepup", json={"code": "000000"}).status_code == 403
        assert C.post("/api/manager/stepup", json={"code": code("m")}).json()["ok"]

    @check("manager: job lifecycle, hard denies, approval card for an existing-project change")
    def _():
        jid = C.post("/api/manager/jobs", json={"prompt": "SAY hello\nBASH ls\nBASH rm -rf /\nREPORT finished"}).json()["id"]
        j = wait_job(jid, ("done",))
        assert j["report"] == "finished"
        tools = [e["data"] for e in C.get(f"/api/manager/jobs/{jid}/events").json()["events"] if e["kind"] == "tool"]
        assert tools[0]["allowed"] and not tools[1]["allowed"] and tools[1]["message"].startswith("DENIED")
        jid2 = C.post("/api/manager/jobs", json={"prompt": "BASH docker restart some-other-project-1\nREPORT x"}).json()["id"]
        wait_job(jid2, ("waiting",))
        a = C.get("/api/manager/approvals").json()["approvals"]
        assert len(a) == 1 and "some-other-project-1" in a[0]["plan"]
        assert C.post(f"/api/manager/approvals/{a[0]['id']}/reject").json()["status"] == "rejected"
        wait_job(jid2, ("done",))

    @check("manager: scope change needs a fresh manager code; the agent has no route to it; audit chain intact")
    def _():
        assert C.put("/api/manager/policy", json={"code": "000000", "changes": {"scope_katix": "propose"}}).status_code == 403
        assert C.put("/api/manager/policy", json={"code": code("m"), "changes": {"day_budget_jobs": 30}}).json()["ok"]
        assert C.get("/api/manager/policy").json()["day_budget_jobs"] == 30
        assert C.put("/api/manager/policy", json={"code": code("m"), "changes": {"katix_root": "/"}}).status_code == 422
        au = C.get("/api/manager/audit").json()
        assert au["chain_ok"] and any(e["event"] == "policy_set" for e in au["entries"])
        assert C.get("/api/security/audit").json()["chain_ok"]

    @check("manager: stop works; page and changelog are served")
    def _():
        jid = C.post("/api/manager/jobs", json={"prompt": "SLEEP 30"}).json()["id"]
        wait_job(jid, ("working",))
        assert C.post(f"/api/manager/jobs/{jid}/stop").status_code == 200
        wait_job(jid, ("stopped",))
        assert C.get("/api/system/changelog").json()["entries"]
        assert "export async function render" in C.get("/js/pages/manager.js").text
