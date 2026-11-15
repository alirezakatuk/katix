import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..brain.chat_service import new_conversation, stream_turn


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=8000)
    conv_id: int | None = None


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    @r.get("/conversations")
    def conversations(q: str = ""):
        q = q.strip()
        if q:
            like = "%" + q.replace("%", "").replace("_", "") + "%"
            rows = con.execute("SELECT DISTINCT c.id,c.title,c.channel,c.updated_at FROM conversations c LEFT JOIN messages m ON m.conv_id=c.id "
                               "WHERE c.title LIKE ? OR m.content LIKE ? ORDER BY c.updated_at DESC LIMIT 100", (like, like))
        else:
            rows = con.execute("SELECT id,title,channel,updated_at FROM conversations ORDER BY updated_at DESC LIMIT 100")
        return [dict(x) for x in rows]

    @r.patch("/conversations/{cid}")
    def rename(cid: int, b: dict):
        t = str(b.get("title", "")).strip()[:80]
        if not t:
            raise HTTPException(422, "bad title")
        con.execute("UPDATE conversations SET title=? WHERE id=?", (t, cid))
        return {"ok": True}

    @r.get("/conversations/{cid}/messages")
    def messages(cid: int):
        if not con.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404, "not_found")
        out = []
        for x in con.execute("SELECT id,role,content,created_at,tools FROM messages WHERE conv_id=? ORDER BY id", (cid,)):
            d = dict(x)
            d["tools"] = json.loads(d["tools"]) if d["tools"] else []
            out.append(d)
        return out

    @r.delete("/conversations/{cid}")
    def delete_conv(cid: int):
        con.execute("DELETE FROM conversations WHERE id=?", (cid,))
        return {"ok": True}

    @r.get("/brain/budget")
    def budget():
        return app.state.brain_service.budget_state()

    @r.post("/chat")
    async def chat(body: ChatIn):
        cid = body.conv_id
        if cid is None:
            cid = new_conversation(con, body.text, "web")
        elif not con.execute("SELECT 1 FROM conversations WHERE id=?", (cid,)).fetchone():
            raise HTTPException(404, "not_found")

        async def stream():
            yield f"data: {json.dumps({'type': 'conv', 'conv_id': cid})}\n\n"
            async for ev in stream_turn(app, cid, body.text):
                if ev["type"] == "done":
                    ev = {"type": "done"}
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    return r
