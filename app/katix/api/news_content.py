from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import db as dbm
from ..modules import content as CT
from ..modules import news as NW


class SourceIn(BaseModel):
    url: str
    kind: str | None = None
    title: str = ""
    category: str = ""
    priority: int = 2


class GenIn(BaseModel):
    channel_id: int
    topic: str
    template: str | None = None
    use_news: bool = False


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    def bad(msg, code=422):
        raise HTTPException(code, {"error": "invalid", "message": str(msg)})

    # ---------------- news
    @r.get("/news/sources")
    def sources():
        return [dict(x) for x in con.execute("SELECT * FROM news_sources ORDER BY priority, id")]

    @r.post("/news/sources")
    def add_source(b: SourceIn):
        found = NW.parse_sources_text(b.url)
        if len(found) != 1 or found[0]["mine"]:
            bad(tr("آدرس یا @کانال نامعتبر است."))
        s = found[0]
        if b.priority not in (1, 2, 3):
            bad(tr("اولویت نامعتبر است."))
        cur = con.execute("INSERT OR IGNORE INTO news_sources(kind,url,title,category,priority,created_at) VALUES (?,?,?,?,?,?)",
                          (s["kind"], s["url"], b.title or (s["handle"] if s["kind"] == "telegram" else ""), b.category[:60], b.priority, dbm.utcnow()))
        if not cur.rowcount:
            bad(tr("این منبع قبلاً ثبت شده است."))
        return dict(con.execute("SELECT * FROM news_sources WHERE id=?", (cur.lastrowid,)).fetchone())

    @r.post("/news/import")
    def import_(b: dict):
        text = str(b.get("text", ""))
        if len(text) > 50000:
            bad(tr("متن خیلی بزرگ است."))
        return NW.import_sources(con, text)

    @r.post("/news/import-file")
    def import_file():
        """Imports /import/sources.txt (a read-only mount of the owner's import directory), if present."""
        import os
        path = os.environ.get("KATIX_IMPORT_FILE", "/import/sources.txt")
        if not os.path.isfile(path):
            raise HTTPException(404, {"error": "no_file", "message": tr("فایل sources.txt در پوشه ورودی پیدا نشد.")})
        return NW.import_sources(con, open(path, encoding="utf-8").read(50000))

    @r.patch("/news/sources/{sid}")
    def patch_source(sid: int, b: dict):
        for k in ("title", "category", "include_kw", "mute_kw"):
            if k in b:
                con.execute(f"UPDATE news_sources SET {k}=? WHERE id=?", (str(b[k])[:200], sid))
        if "priority" in b and b["priority"] in (1, 2, 3):
            con.execute("UPDATE news_sources SET priority=? WHERE id=?", (b["priority"], sid))
        if "enabled" in b:
            con.execute("UPDATE news_sources SET enabled=? WHERE id=?", (int(bool(b["enabled"])), sid))
        return {"ok": True}

    @r.delete("/news/sources/{sid}")
    def del_source(sid: int):
        con.execute("DELETE FROM news_sources WHERE id=?", (sid,))
        return {"ok": True}

    @r.post("/news/fetch")
    async def fetch(b: dict | None = None):
        return await NW.fetch_all(app, only_id=(b or {}).get("source_id"))

    @r.get("/news/items")
    def items(limit: int = 60):
        return [dict(x) for x in con.execute(
            "SELECT i.id,i.title,i.url,i.published,i.fetched_at,s.title AS source FROM news_items i JOIN news_sources s ON s.id=i.source_id ORDER BY i.id DESC LIMIT ?", (min(limit, 200),))]

    @r.get("/news/digests")
    def digests():
        return [dict(x) for x in con.execute("SELECT * FROM news_digests ORDER BY id DESC LIMIT 30")]

    @r.post("/news/digest")
    async def digest():
        d = await NW.make_digest(app, force=True)
        if not d:
            bad(tr("خبری برای خلاصه کردن نیست."), 409)
        return d

    # ---------------- content
    @r.get("/content/channels")
    def channels():
        return [dict(x) for x in con.execute("SELECT * FROM content_channels ORDER BY id")]

    @r.post("/content/channels")
    def add_channel(b: dict):
        try:
            cid = CT.add_channel(con, b.get("kind"), b.get("handle"), str(b.get("title", "")), bool(b.get("mine", True)))
        except CT.ContentError as e:
            bad(e)
        return dict(con.execute("SELECT * FROM content_channels WHERE id=?", (cid,)).fetchone())

    @r.patch("/content/channels/{cid}")
    def patch_channel(cid: int, b: dict):
        if "enabled" in b:
            con.execute("UPDATE content_channels SET enabled=? WHERE id=?", (int(bool(b["enabled"])), cid))
        return {"ok": True}

    @r.delete("/content/channels/{cid}")
    def del_channel(cid: int):
        con.execute("DELETE FROM content_channels WHERE id=?", (cid,))
        return {"ok": True}

    @r.get("/content/drafts")
    def drafts(status: str | None = None):
        q = "SELECT d.*, c.handle, c.kind FROM content_drafts d JOIN content_channels c ON c.id=d.channel_id"
        rows = con.execute(q + (" WHERE d.status=?" if status else "") + " ORDER BY d.id DESC LIMIT 100", (status,) if status else ())
        return [dict(x) for x in rows]

    @r.post("/content/drafts")
    def new_draft(b: dict):
        try:
            did = CT.create_draft(con, int(b.get("channel_id", 0)), str(b.get("body", "")), str(b.get("topic", "")))
        except CT.ContentError as e:
            bad(e)
        except KeyError:
            raise HTTPException(404, "not_found")
        return dict(con.execute("SELECT * FROM content_drafts WHERE id=?", (did,)).fetchone())

    @r.post("/content/drafts/generate")
    async def gen(b: GenIn):
        try:
            did = await CT.generate(app, b.channel_id, b.topic, b.template, b.use_news)
        except CT.ContentError as e:
            bad(e, 503 if getattr(e, "code", None) == "model" else 422)
        except KeyError:
            raise HTTPException(404, "not_found")
        return dict(con.execute("SELECT * FROM content_drafts WHERE id=?", (did,)).fetchone())

    @r.patch("/content/drafts/{did}")
    def edit(did: int, b: dict):
        try:
            return CT.update_draft(con, did, b.get("body"), b.get("scheduled_for"), bool(b.get("clear_schedule")))
        except CT.ContentError as e:
            bad(e)
        except KeyError:
            raise HTTPException(404, "not_found")

    @r.post("/content/drafts/{did}/approve")
    def approve(did: int, b: dict):
        app.state.need_totp(b.get("totp"))        # publishing is an outward action: fresh TOTP, always
        try:
            CT.approve(con, did)
        except CT.ContentError as e:
            bad(e)
        except KeyError:
            raise HTTPException(404, "not_found")
        return {"ok": True}

    @r.post("/content/drafts/{did}/reject")
    def reject(did: int):
        CT.reject(con, did)
        return {"ok": True}

    @r.post("/content/drafts/{did}/publish-now")
    async def publish_now(did: int):
        """Runs the same guarded publish routine the scheduler uses; it refuses anything that is not approved."""
        return {"result": await CT.publish_one(app, did)}

    @r.get("/content/log")
    def clog(draft_id: int | None = None):
        q = "SELECT * FROM content_log" + (" WHERE draft_id=?" if draft_id else "") + " ORDER BY id DESC LIMIT 100"
        return [dict(x) for x in con.execute(q, (draft_id,) if draft_id else ())]

    return r
