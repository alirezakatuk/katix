"""REQ-005: relay between the browser and the host services' passkey operations. The app never decides anything here: the executor/manager issue the challenges, hold the public keys
and verify the assertions themselves. Challenge issuance is harmless; registering a key with a service needs that service's own TOTP code plus proof of possession of the key."""
from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException

from ..core import db as dbm

SVC = ("executor", "manager")


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api/hostpk", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    def client(svc):
        if svc not in SVC:
            raise HTTPException(404)
        c = getattr(app.state, svc, None)
        if c is None:
            raise HTTPException(503, {"error": "unavailable", "message": tr("سرویس میزبان در دسترس نیست.")})
        return c

    def call(svc, op, **a):
        try:
            return client(svc).call(op, **a)
        except HTTPException:
            raise
        except Exception as e:
            code = getattr(e, "code", "error")
            msg = {"bad_totp": tr("کد دو مرحله‌ای نادرست یا استفاده‌شده است."), "bad_code": tr("کد دو مرحله‌ای نادرست یا استفاده‌شده است."), "bad_assertion": tr("تأیید Face ID نامعتبر بود."),
                   "bad_challenge": tr("درخواست منقضی شده است؛ دوباره امتحان کنید."), "exists": tr("این Face ID قبلاً ثبت شده است."), "no_origin": tr("نشانی https عمومی روی سرویس تنظیم نشده است."),
                   "unavailable": tr("سرویس میزبان در دسترس نیست.")}.get(code, getattr(e, "message", "") or tr("ناموفق بود."))
            status = 503 if code == "unavailable" else 403 if code in ("bad_totp", "bad_code") else 422
            raise HTTPException(status, {"error": code, "message": msg})

    @r.get("/status")
    def status():
        out = {"app": {"count": con.execute("SELECT COUNT(*) FROM passkeys").fetchone()[0]}}
        for svc in SVC:
            try:
                out[svc] = {"available": True, **client(svc).call("pk_status")}
            except Exception:
                out[svc] = {"available": False, "count": 0, "keys": []}
        return out

    @r.post("/{svc}/challenge")
    def challenge(svc: str, b: dict):
        """A challenge bound by the SERVICE to exactly what is being approved (kind: approve/policy/panic_off for the executor; stepup/policy/project_full/release for the manager)."""
        args = {k: b[k] for k in ("kind", "id", "changes", "name") if k in b}
        return call(svc, "pk_challenge", **args)

    @r.post("/{svc}/import-challenge")
    def import_challenge(svc: str, b: dict):
        row = con.execute("SELECT cred_id FROM passkeys WHERE id=?", (b.get("passkey_id"),)).fetchone()
        if not row:
            raise HTTPException(404, {"error": "no_passkey", "message": tr("Face ID پیدا نشد.")})
        ch = call(svc, "pk_import_challenge", id=row["cred_id"])
        ch["allowCredentials"] = [{"type": "public-key", "id": row["cred_id"]}]         # ask for exactly the key being enrolled (the service has none yet)
        return ch

    @r.post("/{svc}/import")
    def import_key(svc: str, b: dict):
        row = con.execute("SELECT * FROM passkeys WHERE id=?", (b.get("passkey_id"),)).fetchone()
        if not row:
            raise HTTPException(404, {"error": "no_passkey", "message": tr("Face ID پیدا نشد.")})
        res = call(svc, "pk_import", code=str(b.get("code", "")), id=row["cred_id"], x=row["pub_x"], y=row["pub_y"], name=row["name"], assertion=b.get("assertion") or {})
        dbm.audit(con, "owner", "hostpk_imported", {"svc": svc})
        return res

    @r.delete("/{svc}/{cred_id}")
    def remove(svc: str, cred_id: str, b: dict):
        res = call(svc, "pk_remove", id=cred_id, proof={"totp": b.get("code"), "passkey": (b.get("proof") or {}).get("passkey")}, code=b.get("code"), assertion=(b.get("proof") or {}).get("passkey"))
        dbm.audit(con, "owner", "hostpk_removed", {"svc": svc})
        return res

    return r
