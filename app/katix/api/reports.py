from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..modules import reports as R


class GenIn(BaseModel):
    kind: str


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    @r.get("/reports")
    def reports(kind: str | None = None):
        q, p = "SELECT id,kind,period_key,source,created_at,delivered FROM reports", ()
        if kind:
            q, p = q + " WHERE kind=?", (kind,)
        return [dict(x) for x in con.execute(q + " ORDER BY id DESC LIMIT 60", p)]

    @r.get("/reports/{rid}")
    def report(rid: int):
        x = con.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
        if not x:
            raise HTTPException(404, "not_found")
        return dict(x)

    @r.post("/reports/generate")
    async def gen(b: GenIn):
        if b.kind not in R.KINDS:
            raise HTTPException(422, "bad kind")
        return await R.generate(app, b.kind, force=True)

    return r
