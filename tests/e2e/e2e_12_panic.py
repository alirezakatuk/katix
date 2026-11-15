import os, time
import pyotp


def run(C, check, sse):
    @check("panic: model calls stop, chat works, executor locks, lifting needs the right codes")
    def _():
        C.post("/api/auth/stepup/end")                       # lifting the brake must ask for a code again (no window)
        assert C.post("/api/security/panic", json={"on": True}).status_code == 200
        assert sse(C.post("/api/chat", json={"text": "هنوز کار می‌کند؟"}))[-1]["type"] == "done"
        assert C.post("/api/reports/generate", json={"kind": "night"}).json()["source"] == "fallback"
        assert C.post("/api/approvals/propose", json={"action": "docker_restart", "params": {"container": "katix-sandbox"}}).status_code == 403
        assert C.post("/api/security/panic", json={"on": False}).status_code == 403
        assert C.get("/api/servers/executor").json()["panic"] is True
        assert C.post("/api/servers/executor/panic", json={"on": False, "executor_totp": "000000"}).status_code == 403
