from fastapi import APIRouter, Depends, HTTPException

from ..modules import dashboard as DB


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    @r.get("/dashboard")
    def dashboard():
        return DB.build(app)

    @r.get("/monitor/checks/{cid}/series")
    def series(cid: int):
        c = con.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "not_found")
        rows = [dict(x) for x in con.execute("SELECT ts,ok,ms,detail FROM check_results WHERE check_id=? ORDER BY id DESC LIMIT 120", (cid,))][::-1]
        known = [x for x in rows if x["ok"] is not None]
        return {"name": c["name"], "kind": c["kind"], "points": rows, "uptime_pct": round(100 * sum(x["ok"] for x in known) / len(known), 1) if known else None,
                "avg_ms": round(sum(x["ms"] for x in rows if x["ms"]) / max(1, sum(1 for x in rows if x["ms"]))) if any(x["ms"] for x in rows) else None}

    @r.get("/notifications/unread-count")
    def unread():
        return {"count": con.execute("SELECT COUNT(*) FROM notifications WHERE read=0").fetchone()[0]}

    @r.post("/notifications/{nid}/read")
    def read_one(nid: int):
        con.execute("UPDATE notifications SET read=1 WHERE id=?", (nid,))
        return {"ok": True}

    return r
