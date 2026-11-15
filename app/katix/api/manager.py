"""REQ-004 Manager API: a thin, authenticated proxy to the host-side manager service. Only the owner's session reaches it, and only while
modules.manager.enabled (middleware). The brain/automations have no tool or code path to these routes; step-up proofs live in the server-side
session map and are verifiable only by the manager service."""
import time

from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..core import db as dbm
from ..integrations.manager import ManagerError

CODES = {"stepup_required": 403, "bad_code": 403, "locked": 429, "unavailable": 503, "panic": 423, "not_found": 404, "day_budget": 429,
         "source_not_allowed": 403, "low_memory": 503, "sandbox_unavailable": 503, "telegram_control_off": 403}
FA = {"stepup_required": "ابتدا هویت خود را تأیید کنید (کد دو مرحله‌ای مدیر).", "bad_code": "کد نادرست است.", "locked": "تلاش‌های ناموفق زیاد بود؛ چند دقیقه صبر کنید.",
      "panic": "قفل اضطراری فعال است.", "day_budget": "سقف کار روزانه پر شده است.", "unavailable": "سرویس مدیر در دسترس نیست.", "low_memory": "حافظه‌ی آزاد سرور کم است؛ کار شروع نشد (فروشگاه روی همین سرور است). کمی بعد دوباره امتحان کنید.", "sandbox_unavailable": "جعبه‌ی ایمن کار در دسترس نیست؛ کار شروع نشد."}


class CodeIn(BaseModel):
    code: str = ""
    assertion: dict | None = None        # passkey assertion over a challenge the MANAGER service issued (verified there, not here)


class StartIn(BaseModel):
    prompt: str
    title: str = ""
    project: str = ""


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api/manager", dependencies=[Depends(app.state.require_session)])
    con = app.state.db
    sids = app.state.mgr_sids = {}      # katix session id -> (manager step-up sid, expires)

    def client():
        c = getattr(app.state, "manager", None)
        if c is None:
            raise HTTPException(503, {"error": "unavailable", "message": tr(FA["unavailable"])})
        return c

    def run(op, request=None, mutating=False, **args):
        if mutating and request is not None:
            sid, exp = sids.get(request.state.session["id"], (None, 0))
            if sid and exp > time.time():
                args["sid"] = sid
        try:
            return client().call(op, source="web", **args)
        except ManagerError as e:
            raise HTTPException(CODES.get(e.code, 422), {"error": e.code, "message": (tr(FA[e.code]) if e.code in FA else None) or e.message or e.code})

    @r.get("/status")
    def status(request: Request):
        try:
            st = client().call("status")
        except ManagerError as e:
            return {"available": False, "error": e.code}
        sid, exp = sids.get(request.state.session["id"], (None, 0))
        return {"available": True, "stepup_active": bool(sid and exp > time.time()), "stepup_expires_in": max(0, int(exp - time.time())), **st}

    @r.post("/stepup")
    def stepup(b: CodeIn, request: Request):
        res = run("stepup", code=b.code, **({"assertion": b.assertion} if b.assertion else {}))
        sids[request.state.session["id"]] = (res["sid"], time.time() + res["expires_in"])
        dbm.audit(con, "owner", "manager_stepup", {})
        return {"ok": True, "expires_in": res["expires_in"]}

    @r.get("/jobs")
    def jobs(status: str = ""):
        return {"jobs": run("job_list", status=status or None)}

    @r.get("/jobs/{jid}")
    def job(jid: str):
        return run("job_get", id=jid)

    @r.get("/jobs/{jid}/events")
    def events(jid: str, after: int = 0):
        return {"events": run("job_events", id=jid, after=after)}

    @r.post("/jobs")
    def start(b: StartIn, request: Request):
        if app.state.settings.get("system.panic"):
            raise HTTPException(423, {"error": "panic", "message": tr(FA["panic"])})
        res = run("job_start", request, True, prompt=b.prompt, title=b.title, project=b.project)
        dbm.audit(con, "owner", "manager_job_start", {"job": res["id"]})
        return res

    @r.post("/jobs/{jid}/steer")
    def steer(jid: str, b: dict, request: Request):
        return run("steer", request, True, id=jid, text=str(b.get("text", "")))

    @r.post("/jobs/{jid}/stop")
    def stop(jid: str):
        return run("stop", id=jid)

    @r.post("/jobs/{jid}/pause")
    def pause(jid: str, request: Request):
        return run("pause", request, True, id=jid)

    @r.post("/jobs/{jid}/resume")
    def resume(jid: str, request: Request):
        return run("resume", request, True, id=jid)

    @r.get("/approvals")
    def approvals(status: str = "pending"):
        return {"approvals": run("approval_list", status=status)}

    @r.post("/approvals/{aid}/{verdict}")
    def decide(aid: str, verdict: str, request: Request, b: dict | None = None):
        if verdict not in ("approve", "reject"):
            raise HTTPException(404)
        res = run(verdict, request, True, id=aid, confirm_critical=bool((b or {}).get("confirm_critical")))
        dbm.audit(con, "owner", "manager_" + verdict, {"approval": aid})
        return res

    @r.get("/projects")
    def projects():
        return {"projects": run("project_list")}

    @r.post("/projects")
    def project_set(b: dict, request: Request):
        allowed = {k: b[k] for k in ("id", "name", "goal", "status", "next_step", "schedule", "standing_prompt", "scope", "code", "assertion") if k in b}
        return run("project_set", request, True, **allowed)

    @r.delete("/projects/{pid}")
    def project_delete(pid: str, request: Request):
        return run("project_delete", request, True, id=pid)

    @r.get("/policy")
    def policy():
        return run("status")["policy"]

    @r.put("/policy")
    def policy_set(b: dict, request: Request):
        extra = {"assertion": b["assertion"]} if b.get("assertion") else {}
        return run("policy_set", request, True, code=str(b.get("code", "")), changes=b.get("changes") or {}, **extra)

    @r.get("/audit")
    def audit(n: int = 100):
        return run("audit", n=n)

    @r.post("/release")
    def release(b: CodeIn):
        return run("release", code=b.code, **({"assertion": b.assertion} if b.assertion else {}))

    return r
