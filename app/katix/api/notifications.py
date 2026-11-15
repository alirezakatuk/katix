from fastapi import APIRouter, Depends


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    @r.get("/notifications")
    def notifications(unread: bool = False):
        q = "SELECT * FROM notifications" + (" WHERE read=0" if unread else "") + " ORDER BY id DESC LIMIT 100"
        return [dict(x) for x in con.execute(q)]

    @r.post("/notifications/read")
    def mark_read():
        con.execute("UPDATE notifications SET read=1")
        return {"ok": True}

    return r
