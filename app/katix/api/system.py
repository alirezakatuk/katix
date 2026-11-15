from katix.i18n import tr
import os
import resource
import time

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from ..core import logbuf
from ..integrations.executor import ExecError
from ..modules import backup as BK
from ..modules import servers as SV

START = time.time()
VERSION = open(os.path.join(os.path.dirname(__file__), "..", "VERSION")).read().strip()


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    def bad(msg, code=422):
        raise HTTPException(code, {"error": "invalid", "message": msg})

    @r.get("/system/changelog")
    def changelog():
        import json as _j
        try:
            ents = _j.load(open(os.path.join(os.path.dirname(__file__), "..", "changelog.json"), encoding="utf-8"))[:30]
            return {"entries": [{**e, "items": [tr(i) for i in e.get("items", [])]} for e in ents]}
        except (OSError, ValueError):
            return {"entries": []}

    @r.get("/system/status")
    def status():
        ex = {"configured": app.state.executor is not None, "connected": False, "panic": None}
        if app.state.executor is not None:
            try:
                ex.update(connected=True, **app.state.executor.call("ping"))
            except ExecError:
                pass
        du = os.statvfs(app.state.cfg.data_dir)
        return {"version": VERSION, "uptime_s": int(time.time() - START), "memory_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
                "db_bytes": os.path.getsize(app.state.cfg.db_path), "data_free_gb": round(du.f_bavail * du.f_frsize / 1e9, 1),
                "jobs": app.state.scheduler.status(), "background": os.environ.get("KATIX_BACKGROUND") == "1", "executor": ex,
                "panic": app.state.settings.get("system.panic"), "brain": app.state.brain_service.budget_state(),
                "telegram": app.state.telegram is not None, "voice": app.state.voice.status() if app.state.settings.get("modules.voice.enabled") else None,
                "audit_chain_ok": __import__("katix.core.db", fromlist=["x"]).verify_audit_chain(con)}

    @r.get("/system/logs")
    def logs(n: int = 200):
        return logbuf.tail(min(n, 500))

    @r.post("/system/restart")
    def restart():
        """Restarting Katix is an approved action like any other: this only creates the approval request."""
        name = os.environ.get("KATIX_CONTAINER_NAME", "katix-app-1")
        try:
            it = SV.propose(app, "restart_own_container", {"container": name}, tr("راه‌اندازی مجدد Katix از بخش سیستم"), by="owner")
        except ExecError as e:
            raise HTTPException(503 if e.code == "unavailable" else 422, {"error": e.code, "message": e.message or e.code})
        return it

    # ---- backups
    @r.get("/system/backups")
    def backups():
        return BK.listing(app)

    @r.post("/system/backups")
    def create():
        try:
            return BK.create(app)
        except BK.BackupError as e:
            bad(str(e), 500)

    @r.post("/system/backups/{name}/verify")
    def verify(name: str):
        try:
            return BK.verify(app, name)
        except BK.BackupError as e:
            bad(str(e), 404)

    @r.post("/system/backups/{name}/download")
    def download(name: str, b: dict):
        app.state.need_totp(b.get("totp"))         # a backup holds all your data: fresh TOTP
        try:
            p = BK.path_of(app, name)
        except BK.BackupError as e:
            bad(str(e), 404)
        app.state.audit("owner", "backup_downloaded", {"name": name})
        return FileResponse(p, media_type="application/gzip", filename=name)

    @r.delete("/system/backups/{name}")
    def delete(name: str):
        try:
            p = BK.path_of(app, name)
        except BK.BackupError as e:
            bad(str(e), 404)
        os.remove(p)
        try:
            os.remove(p + ".json")
        except OSError:
            pass
        return {"ok": True}

    @r.get("/system/key")
    def key_info():
        return {"note": tr("کلید رمزنگاری رمزهای ذخیره‌شده در /data/.secret.key است؛ آن را همراه پشتیبان نگه دارید."), "exists": os.path.exists(os.path.join(app.state.cfg.data_dir, ".secret.key"))}

    # ---- data controls
    @r.get("/system/storage")
    def storage():
        return BK.storage(app)

    @r.post("/system/wipe")
    def wipe(b: dict):
        if b.get("confirm") != "delete":
            bad(tr("برای تأیید، کلمه delete را بنویسید."))
        app.state.need_totp(b.get("totp"))
        try:
            n = BK.wipe(con, str(b.get("module", "")))
        except BK.BackupError as e:
            bad(str(e))
        app.state.audit("owner", "data_wiped", {"module": b["module"], "rows": n})
        return {"deleted_rows": n}

    return r
