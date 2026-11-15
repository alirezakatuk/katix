from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..modules import health as H


class LogIn(BaseModel):
    kind: str
    value: dict = {}
    note: str = ""
    day: str | None = None


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    @r.get("/wellness/today")
    def today():
        d = H.today_key()
        return {"summary": H.day_summary(con, d), "entries": H.entries(con, d), "text": H.summary_text(con, d), "kinds": {k: tr(v) for k, v in H.KINDS.items()}}

    @r.get("/wellness/week")
    def week():
        return H.week(con)

    @r.get("/wellness/day/{day}")
    def day(day: str):
        return {"summary": H.day_summary(con, day), "entries": H.entries(con, day)}

    @r.post("/wellness/log")
    def log(b: LogIn):
        try:
            lid = H.log(con, b.kind, b.value, b.note, b.day)
        except H.BadHealth as e:
            raise HTTPException(422, {"error": "invalid", "message": str(e)})
        app.state.emit_nowait("health.logged", {"kind": b.kind})
        return {"id": lid}

    @r.delete("/wellness/log/{lid}")
    def delete(lid: int):
        con.execute("DELETE FROM health_logs WHERE id=?", (lid,))
        return {"ok": True}

    return r
