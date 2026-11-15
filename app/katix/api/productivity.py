from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..modules import productivity as P


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    def wrap(fn, *a, **k):
        try:
            return fn(con, *a, **k)
        except P.ValidationError as e:
            raise HTTPException(422, str(e))
        except KeyError:
            raise HTTPException(404, "not_found")

    class TaskIn(BaseModel):
        title: str = Field(min_length=1, max_length=300)
        notes: str = ""
        due: str | None = None
        priority: int = 2
        goal_id: int | None = None

    class TaskPatch(BaseModel):
        title: str | None = None
        notes: str | None = None
        due: str | None = None
        priority: int | None = None
        status: str | None = None
        goal_id: int | None = None

    @r.get("/tasks")
    def tasks(status: str = "open", due_before: str | None = None):
        return wrap(P.list_tasks, status or None, due_before)

    @r.post("/tasks")
    def task_add(b: TaskIn):
        t = wrap(P.add_task, b.title, b.notes, b.due, b.priority, b.goal_id)
        app.state.emit_nowait("task.created", {"id": t["id"], "title": t["title"]})
        return t

    @r.patch("/tasks/{tid}")
    def task_patch(tid: int, b: TaskPatch):
        t = wrap(P.update_task, tid, **b.model_dump(exclude_unset=True))
        if b.status == "done":
            app.state.emit_nowait("task.done", {"id": t["id"], "title": t["title"]})
        return t

    @r.post("/tasks/reorder")
    def task_reorder(b: dict):
        wrap(P.reorder_tasks, b.get("ids"))
        return {"ok": True}

    @r.delete("/tasks/{tid}")
    def task_del(tid: int):
        wrap(P.delete_task, tid); return {"ok": True}

    class NoteIn(BaseModel):
        body: str = Field(min_length=1, max_length=20000)
        title: str = ""
        tags: str = ""

    @r.get("/notes")
    def notes(q: str = ""):
        return wrap(P.search_notes, q)

    @r.post("/notes")
    def note_add(b: NoteIn):
        return wrap(P.add_note, b.body, b.title, b.tags)

    @r.patch("/notes/{nid}")
    def note_patch(nid: int, b: dict):
        f = {k: v for k, v in b.items() if k in ("title", "body", "tags") and isinstance(v, str)}
        if "pinned" in b:
            f["pinned"] = bool(b["pinned"])
        return wrap(P.update_note, nid, **f)

    @r.delete("/notes/{nid}")
    def note_del(nid: int):
        wrap(P.delete_note, nid); return {"ok": True}

    class GoalIn(BaseModel):
        title: str = Field(min_length=1, max_length=200)
        description: str = ""
        target_date: str | None = None

    class GoalPatch(BaseModel):
        title: str | None = None
        description: str | None = None
        status: str | None = None
        progress: int | None = None
        target_date: str | None = None

    @r.get("/goals")
    def goals(status: str = "active"):
        return wrap(P.list_goals, status or None)

    @r.post("/goals")
    def goal_add(b: GoalIn):
        return wrap(P.add_goal, b.title, b.description, b.target_date)

    @r.patch("/goals/{gid}")
    def goal_patch(gid: int, b: GoalPatch):
        return wrap(P.update_goal, gid, **b.model_dump(exclude_unset=True))

    @r.delete("/goals/{gid}")
    def goal_del(gid: int):
        wrap(P.delete_goal, gid); return {"ok": True}

    class RemIn(BaseModel):
        text: str = Field(min_length=1, max_length=500)
        when: str
        repeat: str = ""

    @r.get("/reminders")
    def rems():
        return wrap(P.list_reminders)

    @r.post("/reminders")
    def rem_add(b: RemIn):
        return wrap(P.add_reminder, b.text, b.when, b.repeat)

    @r.get("/reminders/{rid}")
    def rem_get(rid: int):
        return wrap(P.get_reminder, rid)

    @r.post("/reminders/{rid}/snooze")
    def rem_snooze(rid: int, b: dict):
        from datetime import datetime, timedelta, timezone
        from ..core.jalali import tz
        m = int(b.get("minutes") or app.state.settings.get("notify.snooze_minutes"))
        if not 1 <= m <= 1440:
            raise HTTPException(422, "bad minutes")
        old = wrap(P.get_reminder, rid)
        when = (datetime.now(timezone.utc) + timedelta(minutes=m)).astimezone(tz()).strftime("%Y-%m-%d %H:%M")
        return wrap(P.add_reminder, old["text"], when)

    @r.delete("/reminders/{rid}")
    def rem_del(rid: int):
        wrap(P.delete_reminder, rid); return {"ok": True}

    @r.get("/today")
    def today():
        return {**P.today_info(), "tasks": wrap(P.list_tasks, "open"), "reminders": wrap(P.list_reminders)}

    return r
