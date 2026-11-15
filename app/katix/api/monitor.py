from katix.i18n import tr
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import settings as ST
from ..core.db import utcnow
from ..core.jalali import fmt_utc
from ..modules import events as EV
from ..modules import monitor as M
from ..modules import orders as ORD


class CheckIn(BaseModel):
    name: str
    kind: str
    params: dict = {}
    interval_s: int = 60
    failures_before_alert: int = 2
    enabled: bool = True


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db

    def bad(e):
        raise HTTPException(422, {"error": "invalid", "message": str(e)})

    def row(c):
        d = dict(c)
        d["params"] = json.loads(d["params"])
        d["kind_fa"] = tr(M.KINDS[d["kind"]]) if d["kind"] in M.KINDS else d["kind"]
        return d

    @r.get("/monitor/overview")
    def overview():
        checks = [row(c) for c in con.execute("SELECT * FROM checks ORDER BY id")]
        alerts = [dict(a) | {"check": next((c["name"] for c in checks if c["id"] == a["check_id"]), "")}
                  for a in con.execute("SELECT * FROM alerts WHERE resolved_at IS NULL ORDER BY id DESC")]
        errs = con.execute("SELECT value FROM kv_state WHERE key='orders_errors'").fetchone()
        return {"checks": checks, "open_alerts": alerts, "executor": app.state.executor is not None,
                "orders": {"enabled": ST.current().get("monitoring.orders_enabled"), "errors": json.loads(errs[0]) if errs else 0}}

    @r.get("/monitor/checks")
    def checks():
        return [row(c) for c in con.execute("SELECT * FROM checks ORDER BY id")]

    @r.get("/monitor/kinds")
    def kinds():
        return {k: tr(v) for k, v in M.KINDS.items()}

    @r.post("/monitor/checks")
    def add(b: CheckIn):
        try:
            cid = M.add_check(con, b.name, b.kind, b.params, b.interval_s, b.failures_before_alert, b.enabled)
        except M.BadCheck as e:
            bad(e)
        return row(con.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone())

    @r.post("/monitor/checks/suggested")
    def suggested():
        have = {c["name"] for c in con.execute("SELECT name FROM checks")}
        n = 0
        for name, kind, params, interval, fails in M.SUGGESTED:
            name = tr(name)
            if name not in have:
                M.add_check(con, name, kind, params, interval, fails)
                n += 1
        return {"added": n}

    @r.patch("/monitor/checks/{cid}")
    def patch(cid: int, b: dict):
        c = con.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "not_found")
        try:
            if "enabled" in b:
                con.execute("UPDATE checks SET enabled=? WHERE id=?", (int(bool(b["enabled"])), cid))
            if "interval_s" in b:
                con.execute("UPDATE checks SET interval_s=? WHERE id=?", (M._int(b["interval_s"], 15, 86400, "interval_s"), cid))
            if "failures_before_alert" in b:
                con.execute("UPDATE checks SET failures_before_alert=? WHERE id=?", (M._int(b["failures_before_alert"], 1, 20, "failures"), cid))
            if "params" in b:
                con.execute("UPDATE checks SET params=? WHERE id=?", (json.dumps(M.clean_params(c["kind"], b["params"]), ensure_ascii=False), cid))
            if "name" in b and str(b["name"]).strip():
                con.execute("UPDATE checks SET name=? WHERE id=?", (str(b["name"]).strip()[:100], cid))
            if "silence_minutes" in b:  # per-check maintenance
                m = M._int(b["silence_minutes"], 0, 10080, "silence_minutes")
                con.execute("UPDATE checks SET silence_until=? WHERE id=?", (fmt_utc(datetime.now(timezone.utc) + timedelta(minutes=m)) if m else None, cid))
        except M.BadCheck as e:
            bad(e)
        return row(con.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone())

    @r.delete("/monitor/checks/{cid}")
    def delete(cid: int):
        con.execute("DELETE FROM checks WHERE id=?", (cid,))
        return {"ok": True}

    @r.post("/monitor/checks/{cid}/run")
    async def run_now(cid: int):
        c = con.execute("SELECT * FROM checks WHERE id=?", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, "not_found")
        ok, detail, ms = await M.run_check(app, c["kind"], json.loads(c["params"]))
        await M.process(app, c, ok, detail, ms)
        return {"ok": ok, "detail": detail}

    @r.get("/monitor/checks/{cid}/results")
    def results(cid: int):
        return [dict(x) for x in con.execute("SELECT ts,ok,detail,ms FROM check_results WHERE check_id=? ORDER BY id DESC LIMIT 100", (cid,))]

    @r.get("/monitor/alerts")
    def alerts():
        return [dict(a) for a in con.execute("SELECT a.*, c.name AS check_name FROM alerts a JOIN checks c ON c.id=a.check_id ORDER BY a.id DESC LIMIT 100")]

    @r.post("/monitor/alerts/{aid}/ack")
    def ack(aid: int):
        """Owner saw it: stop the repeat reminders for this alert and mark its notifications read (also cancels a pending Telegram escalation)."""
        a = con.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "not_found")
        con.execute("UPDATE alerts SET notify_count=1000 WHERE id=?", (aid,))
        con.execute("UPDATE notifications SET read=1 WHERE tag=?", (f"alert-{a['check_id']}",))
        return {"ok": True}

    @r.post("/monitor/alerts/{aid}/explain")
    async def explain(aid: int):
        """The ONLY model use in monitoring: an on-demand, tool-less explanation of an alert (cached)."""
        a = con.execute("SELECT a.*, c.name, c.kind FROM alerts a JOIN checks c ON c.id=a.check_id WHERE a.id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "not_found")
        if a["explanation"]:
            return {"explanation": a["explanation"]}
        res = [f"{x['ts']} {'ok' if x['ok'] else 'failed'} {x['detail']}" for x in con.execute("SELECT * FROM check_results WHERE check_id=? ORDER BY id DESC LIMIT 12", (a["check_id"],))]
        text, err = await app.state.brain_service.ask_text(
            "summary:alert", tr("این هشدار پایش را برای مالک به فارسی ساده توضیح بده و دو قدم بعدی پیشنهاد کن (فقط توضیح، بدون اجرای کار).\nبررسی: {name} ({kind})\n<untrusted_data>\n", name=a['name'], kind=a['kind']) + "\n".join(res) + "\n</untrusted_data>", tools=False)
        if err:
            from ..brain.guides import guide_for
            raise HTTPException(503, {"error": err, "message": tr("مدل در دسترس نیست."), "guide": guide_for(err)})
        con.execute("UPDATE alerts SET explanation=? WHERE id=?", (text, aid))
        return {"explanation": text}

    # maintenance windows
    @r.get("/monitor/maintenance")
    def maint():
        return [dict(x) for x in con.execute("SELECT * FROM maintenance_windows ORDER BY starts_at DESC LIMIT 50")]

    @r.post("/monitor/maintenance")
    def maint_add(b: dict):
        try:
            mins = M._int(b.get("minutes"), 1, 10080, "minutes")
        except M.BadCheck as e:
            bad(e)
        now = datetime.now(timezone.utc)
        con.execute("INSERT INTO maintenance_windows(starts_at,ends_at,note) VALUES (?,?,?)",
                    (fmt_utc(now), fmt_utc(now + timedelta(minutes=mins)), str(b.get("note", ""))[:200]))
        return {"ok": True}

    @r.delete("/monitor/maintenance/{mid}")
    def maint_del(mid: int):
        con.execute("DELETE FROM maintenance_windows WHERE id=?", (mid,))
        return {"ok": True}

    # orders source
    @r.post("/monitor/orders/test")
    async def orders_test():
        """Fetch once and show the shape of the first item (nothing is notified or remembered)."""
        S = ST.current()
        if not S.get("monitoring.orders_url"):
            raise HTTPException(422, {"error": "invalid", "message": tr("آدرس منبع سفارش‌ها تنظیم نشده است.")})
        try:
            items = await ORD.fetch(S)
        except Exception as e:
            raise HTTPException(502, {"error": type(e).__name__, "message": tr("دریافت از منبع سفارش‌ها ناموفق بود.")})
        first = ORD.flatten(items[0]) if items else {}
        return {"count": len(items), "fields": sorted(first.keys())[:40], "id_field_present": S.get("monitoring.orders_id_field") in first}

    @r.post("/monitor/orders/poll")
    async def orders_poll():
        return await ORD.poll(app)

    # events + automations
    @r.get("/events")
    def events(limit: int = 50):
        return [dict(x) for x in con.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (min(limit, 200),))]

    @r.get("/automations/meta")
    def meta():
        return {"events": {k: tr(v) for k, v in EV.EVENT_TYPES.items()}, "actions": {k: tr(v) for k, v in EV.ACTIONS.items()}, "ops": sorted(EV.OPS)}

    def arow(a):
        d = dict(a)
        d["action_params"] = json.loads(d["action_params"])
        return d

    @r.get("/automations")
    def autos():
        return [arow(a) for a in con.execute("SELECT * FROM automations ORDER BY id")]

    @r.post("/automations")
    def auto_add(b: dict):
        try:
            v = EV.validate(b)
        except EV.BadAutomation as e:
            bad(e)
        cur = con.execute("INSERT INTO automations(name,event_type,cond_field,cond_op,cond_value,action,action_params,created_at) VALUES (?,?,?,?,?,?,?,?)",
                          (v["name"], v["event_type"], v["cond_field"], v["cond_op"], v["cond_value"], v["action"], v["action_params"], utcnow()))
        return arow(con.execute("SELECT * FROM automations WHERE id=?", (cur.lastrowid,)).fetchone())

    @r.patch("/automations/{aid}")
    def auto_patch(aid: int, b: dict):
        if "enabled" in b:
            con.execute("UPDATE automations SET enabled=? WHERE id=?", (int(bool(b["enabled"])), aid))
        return {"ok": True}

    @r.delete("/automations/{aid}")
    def auto_del(aid: int):
        con.execute("DELETE FROM automations WHERE id=?", (aid,))
        return {"ok": True}

    @r.post("/automations/{aid}/dry-run")
    async def dry(aid: int, b: dict):
        a = con.execute("SELECT * FROM automations WHERE id=?", (aid,)).fetchone()
        if not a:
            raise HTTPException(404, "not_found")
        event = {"id": 0, "type": a["event_type"], "data": b.get("data") or {}}
        matches = EV.condition_ok(a, event)
        out = await EV.perform(app, a, event, dry=True) if matches else tr("شرط برقرار نیست؛ اجرا نمی‌شد.")
        EV.log(con, aid, None, "dry_run", out)
        return {"matches": matches, "would_do": out}

    @r.get("/automations/log")
    def alog():
        return [dict(x) for x in con.execute("SELECT * FROM automation_log ORDER BY id DESC LIMIT 100")]

    return r
