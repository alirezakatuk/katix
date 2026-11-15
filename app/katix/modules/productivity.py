"""Tasks, notes, goals, reminders: the owner's own data. Pure functions over a sqlite connection."""
import re
from datetime import date, datetime

from ..core.db import utcnow
from ..core.jalali import tz, fmt_utc, format_dt, format_date, to_gregorian, now_tehran


class ValidationError(ValueError):
    pass


def parse_when(s: str | None) -> str | None:
    """'YYYY-MM-DD', 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DDTHH:MM' (Tehran local), or Jalali 'YYYY/MM/DD[ HH:MM]' -> UTC ISO."""
    if not s:
        return None
    s = s.strip().replace("T", " ")
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})(?: (\d{1,2}):(\d{2}))?", s)
    if not m:
        raise ValidationError("bad date: " + s)
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    hh, mm = int(m[4] or 9), int(m[5] or 0)
    try:
        day = to_gregorian(y, mo, d) if y < 1700 else date(y, mo, d)
        local = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz())
    except ValueError:
        raise ValidationError("bad date: " + s)
    return fmt_utc(local)


def _row(r, *when_cols):
    d = dict(r)
    for c in when_cols:
        d[c + "_fa"] = format_dt(d[c]) if d.get(c) else None
    return d


# ---- goals
def add_goal(con, title, description="", target_date=None):
    title = (title or "").strip()
    if not title:
        raise ValidationError("title required")
    td = None
    if target_date:
        td = parse_when(target_date)[:10] if len(target_date) <= 10 else parse_when(target_date)[:10]
    cur = con.execute("INSERT INTO goals(title,description,target_date,created_at) VALUES (?,?,?,?)",
                      (title[:200], description[:4000], td, utcnow()))
    return get_goal(con, cur.lastrowid)


def get_goal(con, gid):
    r = con.execute("SELECT * FROM goals WHERE id=?", (gid,)).fetchone()
    if not r:
        raise KeyError("goal")
    d = dict(r)
    d["target_date_fa"] = format_date(date.fromisoformat(d["target_date"]), False) if d["target_date"] else None
    d["tasks_open"] = con.execute("SELECT COUNT(*) FROM tasks WHERE goal_id=? AND status='open'", (gid,)).fetchone()[0]
    d["tasks_done"] = con.execute("SELECT COUNT(*) FROM tasks WHERE goal_id=? AND status='done'", (gid,)).fetchone()[0]
    return d


def list_goals(con, status="active"):
    q = "SELECT id FROM goals" + (" WHERE status=?" if status else "") + " ORDER BY id DESC"
    return [get_goal(con, r[0]) for r in con.execute(q, (status,) if status else ())]


def update_goal(con, gid, **f):
    get_goal(con, gid)
    allowed = {"title", "description", "status", "progress", "target_date"}
    sets, vals = [], []
    for k, v in f.items():
        if k not in allowed or v is None:
            continue
        if k == "status" and v not in ("active", "done", "dropped"):
            raise ValidationError("bad status")
        if k == "progress":
            v = int(v)
            if not 0 <= v <= 100:
                raise ValidationError("bad progress")
        if k == "target_date":
            v = parse_when(v)[:10]
        sets.append(f"{k}=?"); vals.append(v)
    if sets:
        con.execute(f"UPDATE goals SET {','.join(sets)} WHERE id=?", (*vals, gid))
    return get_goal(con, gid)


def delete_goal(con, gid):
    con.execute("DELETE FROM goals WHERE id=?", (gid,))


# ---- tasks
def add_task(con, title, notes="", due=None, priority=2, goal_id=None):
    title = (title or "").strip()
    if not title:
        raise ValidationError("title required")
    if priority not in (1, 2, 3):
        raise ValidationError("bad priority")
    if goal_id is not None:
        get_goal(con, goal_id)
    cur = con.execute("INSERT INTO tasks(title,notes,due_at,priority,goal_id,created_at) VALUES (?,?,?,?,?,?)",
                      (title[:300], notes[:4000], parse_when(due), priority, goal_id, utcnow()))
    return get_task(con, cur.lastrowid)


def get_task(con, tid):
    r = con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not r:
        raise KeyError("task")
    return _row(r, "due_at")


def list_tasks(con, status="open", due_before=None, goal_id=None, limit=200):
    q, p = "SELECT id FROM tasks WHERE 1=1", []
    if status:
        q += " AND status=?"; p.append(status)
    if due_before:
        q += " AND due_at IS NOT NULL AND due_at<=?"; p.append(parse_when(due_before))
    if goal_id:
        q += " AND goal_id=?"; p.append(goal_id)
    q += " ORDER BY (position=0), position, (due_at IS NULL), due_at, priority, id LIMIT ?"
    p.append(limit)
    return [get_task(con, r[0]) for r in con.execute(q, p)]


def update_task(con, tid, **f):
    get_task(con, tid)
    sets, vals = [], []
    for k, v in f.items():
        if k == "due":
            if "due" in f:
                sets.append("due_at=?"); vals.append(parse_when(v) if v else None)
            continue
        if k not in {"title", "notes", "priority", "status", "goal_id"} or v is None:
            continue
        if k == "status":
            if v not in ("open", "done", "dropped"):
                raise ValidationError("bad status")
            sets.append("done_at=?"); vals.append(utcnow() if v == "done" else None)
        if k == "priority" and v not in (1, 2, 3):
            raise ValidationError("bad priority")
        if k == "goal_id":
            get_goal(con, v)
        sets.append(f"{k}=?"); vals.append(v)
    if sets:
        con.execute(f"UPDATE tasks SET {','.join(sets)} WHERE id=?", (*vals, tid))
    return get_task(con, tid)


def reorder_tasks(con, ids):
    if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids) or len(ids) > 500:
        raise ValidationError("bad ids")
    for pos, tid in enumerate(ids, 1):
        con.execute("UPDATE tasks SET position=? WHERE id=?", (pos, tid))


def delete_task(con, tid):
    con.execute("DELETE FROM tasks WHERE id=?", (tid,))


# ---- notes
def add_note(con, body, title="", tags=""):
    body = (body or "").strip()
    if not body:
        raise ValidationError("body required")
    now = utcnow()
    cur = con.execute("INSERT INTO notes(title,body,tags,created_at,updated_at) VALUES (?,?,?,?,?)",
                      (title[:200], body[:20000], tags[:200], now, now))
    return get_note(con, cur.lastrowid)


def get_note(con, nid):
    r = con.execute("SELECT * FROM notes WHERE id=?", (nid,)).fetchone()
    if not r:
        raise KeyError("note")
    return dict(r)


def update_note(con, nid, **f):
    n = get_note(con, nid)
    con.execute("UPDATE notes SET title=?,body=?,tags=?,pinned=?,updated_at=? WHERE id=?",
                (f.get("title", n["title"])[:200], (f.get("body") or n["body"])[:20000],
                 f.get("tags", n["tags"])[:200], int(bool(f["pinned"])) if "pinned" in f else n["pinned"], utcnow(), nid))
    return get_note(con, nid)


def delete_note(con, nid):
    con.execute("DELETE FROM notes WHERE id=?", (nid,))


def _fts_query(q):
    toks = re.findall(r"[\w]+", q, flags=re.UNICODE)
    return " ".join('"%s"*' % t for t in toks)


def search_notes(con, q="", limit=50):
    q = (q or "").strip()
    if not q:
        rows = con.execute("SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC LIMIT ?", (limit,))
    else:
        fq = _fts_query(q)
        if not fq:
            return []
        rows = con.execute("SELECT n.* FROM notes_fts f JOIN notes n ON n.id=f.rowid WHERE notes_fts MATCH ? "
                           "ORDER BY rank LIMIT ?", (fq, limit))
    return [dict(r) for r in rows]


# ---- reminders
def add_reminder(con, text, when, repeat=""):
    text = (text or "").strip()
    if not text:
        raise ValidationError("text required")
    if repeat not in ("", "daily", "weekly"):
        raise ValidationError("bad repeat")
    fire = parse_when(when)
    if not fire:
        raise ValidationError("when required")
    cur = con.execute("INSERT INTO reminders(text,fire_at,repeat,created_at) VALUES (?,?,?,?)",
                      (text[:500], fire, repeat, utcnow()))
    return get_reminder(con, cur.lastrowid)


def get_reminder(con, rid):
    r = con.execute("SELECT * FROM reminders WHERE id=?", (rid,)).fetchone()
    if not r:
        raise KeyError("reminder")
    return _row(r, "fire_at")


def list_reminders(con, pending_only=True):
    q = "SELECT id FROM reminders" + (" WHERE sent_at IS NULL" if pending_only else "") + " ORDER BY fire_at"
    return [get_reminder(con, r[0]) for r in con.execute(q)]


def delete_reminder(con, rid):
    con.execute("DELETE FROM reminders WHERE id=?", (rid,))


def due_reminders(con, now_utc: str):
    return [get_reminder(con, r[0]) for r in con.execute(
        "SELECT id FROM reminders WHERE sent_at IS NULL AND fire_at<=? ORDER BY fire_at", (now_utc,))]


def mark_reminder_sent(con, rid):
    """One-shot: mark sent. Repeating: move fire_at forward past now."""
    from datetime import timedelta
    from ..core.jalali import parse_utc
    r = get_reminder(con, rid)
    if not r["repeat"]:
        con.execute("UPDATE reminders SET sent_at=? WHERE id=?", (utcnow(), rid))
        return
    step = timedelta(days=1 if r["repeat"] == "daily" else 7)
    nxt = parse_utc(r["fire_at"])
    from datetime import datetime as dt, timezone
    now = dt.now(timezone.utc)
    while nxt <= now:
        nxt += step
    con.execute("UPDATE reminders SET fire_at=? WHERE id=?", (fmt_utc(nxt), rid))


def today_info():
    t = now_tehran()
    return {"date_fa": format_date(t.date()), "time": t.strftime("%H:%M"), "iso_date": t.date().isoformat(),
            "timezone": "Asia/Tehran"}
