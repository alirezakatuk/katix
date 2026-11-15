from katix.i18n import tr
import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import security as sec
from ..integrations.executor import ExecError
from ..modules import servers as SV


class ProposeIn(BaseModel):
    action: str
    params: dict = {}
    reason: str = ""


class DecideIn(BaseModel):
    executor_totp: str | None = None
    executor_proof: dict | None = None      # {"passkey": <WebAuthn assertion over a challenge the EXECUTOR issued for this approval>}


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])

    def run(fn):
        try:
            return fn()
        except ExecError as e:
            code = 503 if e.code == "unavailable" else 403 if e.code in ("bad_totp", "bad_attest", "panic") else 422
            raise HTTPException(code, {"error": e.code, "message": e.message or e.code})

    @r.get("/servers/status")
    def status():
        return run(lambda: SV.status(app))

    @r.get("/servers/actions")
    def actions():
        if os.environ.get("KATIX_DEMO") == "1":
            return {"actions": [{"name": n, "risk": rk, "fa": fa, "params": pr, "disabled": False} for n, rk, fa, pr in (
                ("docker_ps", "read", tr("فهرست کانتینرها"), []), ("docker_logs", "read", tr("لاگ کانتینر"), ["container", "lines"]), ("disk_usage", "read", tr("فضای دیسک"), []),
                ("restart_own_container", "low", tr("راه‌اندازی مجدد کانتینر خود Katix"), ["container"]), ("docker_restart", "risky", tr("راه‌اندازی مجدد کانتینر"), ["container"]),
                ("deploy", "risky", tr("استقرار پروژه"), ["project"]))]}
        res = run(lambda: SV._ex(app).call("actions"))
        return {**res, "actions": [{**a, "fa": tr(a["fa"])} for a in res.get("actions", [])]}

    @r.post("/servers/read")
    def read(b: ProposeIn):
        return run(lambda: SV._read(app, b.action, b.params))

    @r.get("/servers/audit")
    def audit():
        if os.environ.get("KATIX_DEMO") == "1":
            return {"chain_ok": True, "entries": [{"ts": 1_800_000_000 + i * 60, "event": e, "detail": d} for i, (e, d) in enumerate((
                ("started", {}), ("read", {"action": "docker_ps", "ok": True}), ("proposed", {"id": "a1b2c3d4", "action": "docker_restart", "risk": "risky"}),
                ("approved", {"id": "e5f6a7b8", "risk": "low"}), ("executed", {"id": "e5f6a7b8", "ok": True}), ("denied", {"id": "c9d0e1f2"})))]}
        return run(lambda: SV._ex(app).call("audit", limit=100))

    @r.get("/servers/executor")
    def executor():
        if os.environ.get("KATIX_DEMO") == "1":
            return {"connected": True, "pong": True, "panic": False}
        try:
            return {"connected": True, **SV._ex(app).call("ping")}
        except ExecError:
            return {"connected": False, "panic": None}

    @r.post("/servers/executor/panic")
    def executor_panic(b: dict):
        return run(lambda: SV._ex(app).call("panic", on=bool(b.get("on")), proof={"totp": b.get("executor_totp"), "passkey": (b.get("executor_proof") or {}).get("passkey")}))

    @r.get("/approvals")
    def approvals():
        try:
            return SV.sync(app)
        except ExecError:
            return [dict(x) for x in app.state.db.execute("SELECT * FROM approvals ORDER BY created_at DESC LIMIT 100")]

    @r.post("/approvals/propose")
    def propose(b: ProposeIn):
        return run(lambda: SV.propose(app, b.action, b.params, b.reason, by="owner"))

    @r.post("/approvals/{aid}/approve")
    def approve(aid: str, b: DecideIn):
        return run(lambda: SV.decide(app, aid, True, b.executor_totp, "web", b.executor_proof))

    @r.post("/approvals/{aid}/deny")
    def deny(aid: str):
        return run(lambda: SV.decide(app, aid, False, None, "web"))

    return r
