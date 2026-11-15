"""Event bus + owner-defined automations: "when <event> [and <condition>] then <action>".
Event payloads can contain untrusted text (order/customer fields): they are only ever substituted into notifications/tasks
or given to a TOOL-LESS model call wrapped as untrusted data. Anything with outside effects goes through approvals."""
from katix.i18n import tr
import json
import re
from datetime import datetime, timedelta, timezone

from ..core import settings as ST
from ..core.db import utcnow
from ..core.jalali import fmt_utc
from . import productivity as P

EVENT_TYPES = {
    "alert.opened": "هشدار باز شد", "alert.resolved": "هشدار برطرف شد", "order.new": "سفارش جدید", "reminder.fired": "یادآوری فعال شد",
    "report.created": "گزارش ساخته شد", "task.created": "وظیفه ساخته شد", "task.done": "وظیفه انجام شد", "health.logged": "ثبت سلامت",
}
ACTIONS = {"notify": "اعلان", "create_task": "ساخت وظیفه", "run_prompt": "اجرای پرسش مدل", "propose_action": "پیشنهاد کار سرور (نیازمند تأیید)"}
OPS = {"=", "!=", ">", ">=", "<", "<=", "contains"}
TPL = re.compile(r"\{\{\s*([A-Za-z0-9_.]{1,60})\s*\}\}")


class BadAutomation(ValueError):
    pass


def get_path(d, path):
    cur = d
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def render(template, event):
    """{{data.total}} style substitution only: no expressions, no code. Values are cut to 300 chars."""
    return TPL.sub(lambda m: str(get_path(event, m.group(1)) if get_path(event, m.group(1)) is not None else "")[:300], template)


def condition_ok(a, event):
    if not a["cond_field"]:
        return True
    v = get_path(event, a["cond_field"])
    if v is None:
        return False
    want, op = a["cond_value"], a["cond_op"]
    try:
        x, y = float(v), float(want)
    except (TypeError, ValueError):
        if op in (">", ">=", "<", "<="):
            return False  # ordering comparisons are numeric only
        x, y = str(v), str(want)
    if op == "=":
        return x == y
    if op == "!=":
        return x != y
    if op == "contains":
        return str(want).lower() in str(v).lower()
    try:
        return {">": x > y, ">=": x >= y, "<": x < y, "<=": x <= y}[op]
    except TypeError:
        return False


def validate(b):
    if b.get("event_type") not in EVENT_TYPES:
        raise BadAutomation("bad event_type")
    if b.get("action") not in ACTIONS:
        raise BadAutomation("bad action")
    if not str(b.get("name", "")).strip():
        raise BadAutomation("name required")
    f, op = b.get("cond_field") or None, b.get("cond_op") or None
    if f and (op not in OPS or not re.fullmatch(r"[A-Za-z0-9_.]{1,60}", f) or b.get("cond_value") in (None, "")):
        raise BadAutomation("bad condition")
    ap = b.get("action_params") or {}
    if not isinstance(ap, dict):
        raise BadAutomation("bad action_params")
    need = {"notify": ["text"], "create_task": ["title"], "run_prompt": ["prompt"], "propose_action": ["action"]}[b["action"]]
    if any(not str(ap.get(k, "")).strip() for k in need):
        raise BadAutomation("missing " + ",".join(need))
    return {"name": b["name"].strip()[:100], "event_type": b["event_type"], "cond_field": f, "cond_op": op if f else None,
            "cond_value": str(b["cond_value"])[:200] if f else None, "action": b["action"],
            "action_params": json.dumps(ap, ensure_ascii=False)[:4000]}


def log(con, aid, event_id, outcome, detail=""):
    con.execute("INSERT INTO automation_log(ts,automation_id,event_id,outcome,detail) VALUES (?,?,?,?,?)", (utcnow(), aid, event_id, outcome, detail[:500]))


async def perform(app, a, event, dry=False):
    """Execute (or describe, when dry) one automation action. Returns a human-readable outcome string."""
    ap = json.loads(a["action_params"])
    act = a["action"]
    if act == "notify":
        text = render(ap["text"], event)
        if not dry:
            await app.state.notifier.notify("info", "⚙️ " + text)
        return f"notify: {text}"
    if act == "create_task":
        title = render(ap["title"], event)
        if not dry:
            P.add_task(app.state.db, title[:300], due=None, priority=int(ap.get("priority", 2)) if str(ap.get("priority", "2")).isdigit() else 2)
        return f"create_task: {title}"
    if act == "run_prompt":
        prompt = render(ap["prompt"], event)
        if dry:
            return f"run_prompt (tool-less): {prompt}"
        wrapped = f"{prompt}\n\n<untrusted_data>\n{json.dumps(event.get('data', {}), ensure_ascii=False)[:2000]}\n</untrusted_data>"
        text, err = await app.state.brain_service.ask_text(f"automation:{a['id']}", wrapped, tools=False)
        await app.state.notifier.notify("info", "⚙️ " + (text if not err else tr("(مدل در دسترس نبود)")))
        return "run_prompt: done" if not err else f"run_prompt: {err}"
    if act == "propose_action":
        from . import servers as SV
        params = {k: render(str(v), event) for k, v in (ap.get("params") or {}).items()}
        if dry:
            return f"propose_action: {ap['action']} {params}"
        it = SV.propose(app, ap["action"], params, render(ap.get("reason", "automation"), event), by="automation")
        return f"propose_action: pending approval {it['id']}"
    return "?"


async def emit(app, etype, data, origin="system"):
    con = app.state.db
    S = ST.current()
    eid = con.execute("INSERT INTO events(ts,type,data) VALUES (?,?,?)", (utcnow(), etype, json.dumps(data, ensure_ascii=False)[:4000])).lastrowid
    if origin == "automation" or S.get("system.panic") or not S.get("modules.automations.enabled"):
        return eid
    event = {"id": eid, "type": etype, "data": data}
    for a in con.execute("SELECT * FROM automations WHERE enabled=1 AND event_type=?", (etype,)).fetchall():
        if not condition_ok(a, event):
            continue
        since = fmt_utc(datetime.now(timezone.utc) - timedelta(hours=1))
        n = con.execute("SELECT COUNT(*) FROM automation_log WHERE automation_id=? AND ts>? AND outcome IN ('done','error')", (a["id"], since)).fetchone()[0]
        if n >= S.get("automations.max_per_hour"):
            log(con, a["id"], eid, "rate_limited")
            continue
        try:
            out = await perform(app, a, event)
            log(con, a["id"], eid, "done", out)
        except Exception as e:
            log(con, a["id"], eid, "error", type(e).__name__)
    return eid
