from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..core import db as dbm
from ..push import webpush as W


class SubIn(BaseModel):
    subscription: dict
    name: str = ""


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api/push", dependencies=[Depends(app.state.require_session)])
    P = app.state.push
    con = app.state.db

    def perr(e: W.PushError):
        raise HTTPException(422, {"error": e.code, "message": e.msg or e.code})

    @r.get("/status")
    def status():
        S = app.state.settings
        return {"enabled": S.get("push.enabled"), "devices": len(P.devices()), "public_key": P.public_key(), "badge": P.badge_count(),
                "hide_details": S.get("push.hide_details"), "routing": S.get("notify.routing")}

    @r.get("/key")
    def key():
        return {"public_key": P.public_key()}

    @r.post("/subscribe")
    def subscribe(b: SubIn, request: Request):
        try:
            sid, token = P.subscribe(b.subscription, b.name, request.headers.get("user-agent", ""))
        except W.PushError as e:
            perr(e)
        app.state.audit("owner", "push_subscribed", {"device": sid})
        return {"id": sid, "token": token}

    @r.get("/devices")
    def devices():
        return P.devices()

    @r.patch("/devices/{sid}")
    def rename(sid: int, b: dict):
        con.execute("UPDATE push_subscriptions SET name=? WHERE id=?", (str(b.get("name", ""))[:60], sid))
        return {"ok": True}

    @r.delete("/devices/{sid}")
    def revoke(sid: int):
        con.execute("DELETE FROM push_subscriptions WHERE id=?", (sid,))
        app.state.audit("owner", "push_revoked", {"device": sid})
        return {"ok": True}

    @r.post("/test")
    async def test(b: dict):
        """Sends a test push straight to the device(s), bypassing routing/quiet hours so the owner can verify the path."""
        subs = [dict(x) for x in con.execute("SELECT * FROM push_subscriptions" + (" WHERE id=?" if b.get("id") else ""), (b["id"],) if b.get("id") else ())]
        if not subs:
            raise HTTPException(409, {"error": "no_devices", "message": tr("هیچ دستگاهی ثبت نشده است.")})
        nid = con.execute("INSERT INTO notifications(ts,kind,text,title,link,tag) VALUES (?,?,?,?,?,?)", (dbm.utcnow(), "info", tr("این یک اعلان آزمایشی است ✓"), tr("آزمایش اعلان"), "/#/today", "test")).lastrowid
        ok = 0
        for s in subs:
            ok += bool(await P.send_to(s, "info", tr("آزمایش اعلان"), tr("این یک اعلان آزمایشی است ✓"), "/#/today", "test", nid))
        return {"sent": len(subs), "accepted": ok}

    @r.get("/log")
    def log(limit: int = 60):
        return [dict(x) for x in con.execute("SELECT l.*, s.name AS device FROM push_log l LEFT JOIN push_subscriptions s ON s.id=l.sub_id ORDER BY l.id DESC LIMIT ?", (min(limit, 200),))]

    @r.post("/rotate-key")
    def rotate(b: dict):
        app.state.need_totp(b.get("totp"))
        n = P.rotate_key()
        app.state.audit("owner", "vapid_rotated", {"removed_devices": n})
        return {"removed_devices": n}

    return r


def build_public(app):
    """Endpoints used by the service worker (no session): authenticated by an HMAC ack token / the per-device token."""
    r = APIRouter(prefix="/api/push")
    P = app.state.push

    @r.post("/ack")
    def ack(b: dict):
        try:
            P.ack(int(b.get("id", 0)), str(b.get("token", "")), str(b.get("event", "")))
        except (W.PushError, ValueError):
            raise HTTPException(403, "bad ack")
        return {"ok": True}

    @r.post("/resubscribe")
    def resubscribe(b: dict):
        try:
            P.resubscribe(str(b.get("device_token", "")), b.get("subscription") or {})
        except W.PushError:
            raise HTTPException(403, "unknown device")
        return {"ok": True}

    return r
