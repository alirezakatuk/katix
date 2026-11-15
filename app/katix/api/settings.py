"""REQ-001 API: settings (registry-driven), history/revert, export/import, secrets tests, proposals, memory,
scheduled prompts, sessions, audit viewer, panic, account security. All routes require a session (+CSRF via middleware);
sensitive writes additionally require a FRESH TOTP code in the body."""
from katix.i18n import tr
import json
import secrets as pysecrets

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..core import db as dbm
from ..core import jalali
from ..core import registry as R
from ..core import security as sec
from ..core.settings import Forbidden
from ..integrations.executor import ExecError


class ChangeIn(BaseModel):
    changes: dict
    totp: str | None = None
    executor_totp: str | None = None
    executor_proof: dict | None = None


class TotpIn(BaseModel):
    totp: str | None = None


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])
    con = app.state.db
    S = app.state.settings

    need_totp = app.state.need_totp

    def run(fn):
        try:
            return fn()
        except R.Invalid as e:
            raise HTTPException(422, {"error": "invalid", "message": str(e)})
        except Forbidden as e:
            raise HTTPException(403, {"error": "forbidden", "message": str(e)})
        except KeyError:
            raise HTTPException(404, "not_found")

    # ---- settings
    @r.get("/settings/schema")
    def schema():
        return S.schema()

    @r.put("/settings")
    async def put_settings(b: ChangeIn):
        exec_keys = [k for k in b.changes if k in R.BY_KEY and R.BY_KEY[k].store == "executor"]
        db_changes = {k: v for k, v in b.changes.items() if k not in exec_keys}
        # validate first (no TOTP burn on invalid input), then gate, then apply
        run(lambda: S.validate_changes(db_changes))
        exec_clean = {}
        for k in exec_keys:
            try:
                exec_clean[k] = R.validate(R.BY_KEY[k], b.changes[k])
            except R.Invalid as e:
                raise HTTPException(422, {"error": "invalid", "message": str(e)})
        ok = False
        if S.max_sens(list(b.changes)) != R.NORMAL:
            ok = need_totp(b.totp)
        if exec_clean:
            # security-critical: the EXECUTOR verifies its own TOTP; the app container cannot widen its own powers
            ex = app.state.executor
            if ex is None:
                raise HTTPException(503, {"error": "unavailable", "message": tr("اجراکننده سرور در دسترس نیست.")})
            try:
                ex.call("policy_set", changes={R.EXEC_MAP[k][0]: R.EXEC_MAP[k][1](v) for k, v in exec_clean.items()},
                        proof={"totp": b.executor_totp, "passkey": (b.executor_proof or {}).get("passkey")})
            except ExecError as e:
                code = 403 if e.code == "bad_totp" else 503 if e.code == "unavailable" else 422
                err = "executor_totp_required" if e.code == "bad_totp" else e.code
                raise HTTPException(code, {"error": err, "message": e.message or tr("کد دو مرحله‌ای اجراکننده لازم است.")})
            dbm.audit(con, "owner", "executor_policy_changed", {"keys": sorted(exec_clean)})
            app.state.policy_cache.clear()
        if db_changes:
            run(lambda: S.apply(db_changes, "owner", ok))
        return {"ok": True}

    @r.post("/settings/reset")
    async def reset(b: dict):
        key = b.get("key")
        if key not in R.BY_KEY:
            raise HTTPException(404, "not_found")
        ok = need_totp(b.get("totp")) if R.BY_KEY[key].sens != R.NORMAL else False
        run(lambda: S.reset(key, "owner", ok))
        return {"ok": True}

    @r.get("/settings/history")
    def history(key: str | None = None):
        return S.history(key)

    @r.post("/settings/history/{hid}/revert")
    async def revert(hid: int, b: TotpIn):
        h = con.execute("SELECT key FROM settings_history WHERE id=?", (hid,)).fetchone()
        if not h:
            raise HTTPException(404, "not_found")
        d = R.BY_KEY.get(h["key"])
        ok = need_totp(b.totp) if d and d.sens != R.NORMAL else False
        run(lambda: S.revert(hid, ok))
        return {"ok": True}

    @r.post("/settings/export")
    def export(b: dict):
        inc = bool(b.get("include_secrets"))
        ok = need_totp(b.get("totp")) if inc else False
        return run(lambda: S.export(inc and ok, b.get("passphrase")))

    @r.post("/settings/import")
    async def import_(b: dict):
        doc = b.get("doc") or {}
        ok = need_totp(b.get("totp")) if b.get("totp") else False
        return {"applied": list(run(lambda: S.import_(doc, b.get("passphrase"), ok)))}

    @r.post("/settings/test/{what}")
    async def test(what: str):
        if what == "telegram":
            tg = app.state.telegram
            if not tg:
                return {"ok": False, "message": tr("تلگرام تنظیم یا فعال نشده است.")}
            try:
                me = await tg.call("getMe")
                return {"ok": True, "message": tr("اتصال برقرار است: @") + str(me.get("username", ""))}
            except Exception:
                return {"ok": False, "message": tr("اتصال به تلگرام ناموفق بود؛ توکن را بررسی کنید.")}
        if what == "claude":
            text, err = await app.state.brain_service.ask_text("test", tr("فقط بنویس: آماده"), tools=False)
            from ..brain.guides import guide_for
            return {"ok": not err, "message": tr("Claude پاسخ داد ✓") if not err else tr("فراخوانی Claude ناموفق بود."), "guide": guide_for(err) if err else None}
        raise HTTPException(404, "not_found")

    # ---- model proposals
    @r.get("/settings/proposals")
    def proposals():
        return [dict(x) for x in con.execute("SELECT * FROM setting_proposals WHERE status='pending' ORDER BY id DESC")]

    @r.post("/settings/proposals/{pid}/{action}")
    async def decide(pid: int, action: str, b: TotpIn):
        p = con.execute("SELECT * FROM setting_proposals WHERE id=? AND status='pending'", (pid,)).fetchone()
        if not p or action not in ("approve", "reject"):
            raise HTTPException(404, "not_found")
        if action == "reject":
            con.execute("UPDATE setting_proposals SET status='rejected' WHERE id=?", (pid,))
            return {"ok": True}
        d = R.BY_KEY[p["key"]]
        ok = need_totp(b.totp) if d.sens != R.NORMAL else False
        run(lambda: S.apply({p["key"]: json.loads(p["value"])}, "model-proposal", ok))
        con.execute("UPDATE setting_proposals SET status='approved' WHERE id=?", (pid,))
        return {"ok": True}

    # ---- ui config (modules + appearance) for the shell
    @r.get("/ui/config")
    def ui_config():
        return {"modules": {k: S.get(f"modules.{k}.enabled") for k, _ in R.MODULES},
                "ui": {**{k: S.get(f"ui.{k}") for k in ("theme", "accent", "font_size", "density", "home", "dashboard_cards")}, "voice_autoplay": S.get("voice.autoplay")},
                "language": S.get("ui.language"), "calendar": jalali.calendar(), "week_start": ("saturday" if S.get("ui.language") == "fa" else "monday") if S.get("owner.week_start") == "auto" else S.get("owner.week_start"), "owner_name": S.get("owner.name"), "timezone": S.get("owner.timezone"), "wizard_done": S.get("system.wizard_done"),
                "panic": S.get("system.panic"), "push_badge": S.get("push.badge"), "sound": S.get("notify.sound")}

    # ---- memory
    @r.get("/memories")
    def memories():
        return [dict(x) for x in con.execute("SELECT * FROM memories ORDER BY pinned DESC, id DESC")]

    @r.post("/memories")
    def mem_add(b: dict):
        t = str(b.get("text", "")).strip()
        if not t or len(t) > 500:
            raise HTTPException(422, "bad text")
        return {"id": con.execute("INSERT INTO memories(text,source,created_at) VALUES (?,?,?)", (t, "owner", dbm.utcnow())).lastrowid}

    @r.patch("/memories/{mid}")
    def mem_edit(mid: int, b: dict):
        if "text" in b:
            t = str(b["text"]).strip()
            if not t or len(t) > 500:
                raise HTTPException(422, "bad text")
            con.execute("UPDATE memories SET text=? WHERE id=?", (t, mid))
        if "pinned" in b:
            con.execute("UPDATE memories SET pinned=? WHERE id=?", (int(bool(b["pinned"])), mid))
        return {"ok": True}

    @r.delete("/memories/{mid}")
    def mem_del(mid: int):
        con.execute("DELETE FROM memories WHERE id=?", (mid,))
        return {"ok": True}

    # ---- user-defined scheduled prompts
    def _prompt_ok(b):
        import re
        if not str(b.get("title", "")).strip() or not str(b.get("prompt", "")).strip() or len(b["prompt"]) > 2000:
            raise HTTPException(422, "title/prompt required")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(b.get("at_time", ""))):
            raise HTTPException(422, "bad time")
        wd = b.get("weekday")
        if wd is not None and wd not in range(7):
            raise HTTPException(422, "bad weekday")

    @r.get("/prompts")
    def prompts():
        return [dict(x) for x in con.execute("SELECT * FROM scheduled_prompts ORDER BY id")]

    @r.post("/prompts")
    def prompt_add(b: dict):
        _prompt_ok(b)
        return {"id": con.execute("INSERT INTO scheduled_prompts(title,prompt,weekday,at_time) VALUES (?,?,?,?)",
                                  (b["title"].strip()[:100], b["prompt"].strip(), b.get("weekday"), b["at_time"])).lastrowid}

    @r.patch("/prompts/{pid}")
    def prompt_edit(pid: int, b: dict):
        if "enabled" in b:
            con.execute("UPDATE scheduled_prompts SET enabled=? WHERE id=?", (int(bool(b["enabled"])), pid))
        return {"ok": True}

    @r.delete("/prompts/{pid}")
    def prompt_del(pid: int):
        con.execute("DELETE FROM scheduled_prompts WHERE id=?", (pid,))
        return {"ok": True}

    # ---- "بخش‌ها": one screen to switch every part (and its sub-features) on or off
    @r.get("/settings/sections")
    def sections():
        out = []
        route = S.get("notify.routing")
        for sec_ in R.SECTION_CATALOG:
            on = S.get(f"modules.{sec_['module']}.enabled") if sec_["module"] else S.get(sec_["master"])
            subs = []
            for sb in sec_["subs"]:
                if isinstance(sb, dict):
                    subs.append({"key": sb["key"], "member": sb["member"], "label": tr(sb["label"]), "on": sb["member"] in (S.get(sb["key"]) or [])})
                else:
                    d = R.BY_KEY[sb]
                    subs.append({"key": sb, "label": tr(d.label), "on": bool(S.get(sb))})
            item = {"id": sec_["id"], "icon": sec_["icon"], "title": tr(sec_["title"]), "desc": tr(sec_["desc"]), "key": f"modules.{sec_['module']}.enabled" if sec_["module"] else sec_["master"], "on": bool(on), "subs": subs}
            if sec_.get("classes"):
                item["classes"] = [{"kind": k, "label": tr(lab), "on": "push" in (route.get(k) or [])} for k, lab in R.PUSH_CLASSES]
            out.append(item)
        return {"sections": out}

    # ---- sessions, audit, panic
    @r.get("/security/sessions")
    def sessions():
        return [dict(x) for x in con.execute("SELECT id,created_at,expires_at,ua FROM sessions ORDER BY id DESC")]

    @r.delete("/security/sessions/{sid}")
    def revoke(sid: int):
        con.execute("DELETE FROM sessions WHERE id=?", (sid,))
        return {"ok": True}

    @r.get("/security/audit")
    def audit(limit: int = 100):
        return {"chain_ok": dbm.verify_audit_chain(con),
                "entries": [dict(x) for x in con.execute("SELECT id,ts,actor,event,detail FROM audit_log ORDER BY id DESC LIMIT ?", (min(limit, 500),))]}

    @r.post("/security/panic")
    async def panic(b: dict):
        on = bool(b.get("on"))
        if not on:
            need_totp(b.get("totp"))  # lifting the brake is the sensitive direction
        S.apply({"system.panic": on}, "owner", True)
        if on and app.state.executor is not None:
            try:
                app.state.executor.call("panic", on=True)
            except ExecError:
                pass
        if on and getattr(app.state, "manager", None) is not None:
            try:
                app.state.manager.call("panic", source="web")   # stops every Manager job at once
            except Exception:
                pass
        dbm.audit(con, "owner", "panic_on" if on else "panic_off", {})
        return {"panic": on}

    # ---- account (security-critical: password / TOTP / recovery codes)
    @r.post("/account/password")
    def change_password(b: dict):
        o = con.execute("SELECT * FROM owner WHERE id=1").fetchone()
        if not sec.check_password(o["pw_hash"], str(b.get("current", ""))):
            raise HTTPException(403, {"error": "bad_password", "message": tr("رمز فعلی نادرست است.")})
        new = str(b.get("new", ""))
        if len(new) < 12:
            raise HTTPException(422, {"error": "invalid", "message": tr("رمز جدید باید حداقل ۱۲ نویسه باشد.")})
        need_totp(b.get("totp"))
        con.execute("UPDATE owner SET pw_hash=? WHERE id=1", (sec.hash_password(new),))
        con.execute("DELETE FROM sessions")  # everyone (incl. this browser) logs in again
        dbm.audit(con, "owner", "password_changed", {})
        return {"ok": True}

    @r.post("/account/totp/reenroll")
    def reenroll(b: dict):
        o = con.execute("SELECT * FROM owner WHERE id=1").fetchone()
        if not sec.check_password(o["pw_hash"], str(b.get("password", ""))):
            raise HTTPException(403, {"error": "bad_password", "message": tr("رمز نادرست است.")})
        need_totp(b.get("totp"))
        secret = sec.new_totp_secret()
        con.execute("UPDATE owner SET totp_secret=? WHERE id=1", (secret,))
        con.execute("DELETE FROM sessions")
        dbm.audit(con, "owner", "totp_reenrolled", {})
        import pyotp
        return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(name="owner", issuer_name="Katix")}

    # ---- second and third authenticator entries (executor, manager): each secret is shown ONCE, only after a fresh web TOTP
    ENROLL = {"executor": "executor", "manager": "manager"}

    def enroll_client(which):
        c = getattr(app.state, which, None)
        if c is None:
            raise HTTPException(503, {"error": "unavailable", "message": tr("سرویس میزبان در دسترس نیست.")})
        return c

    @r.get("/account/enroll")
    def enroll_status():
        out = {}
        for which in ENROLL:
            try:
                out[which] = {"available": True, "shown": bool(enroll_client(which).call("enroll_status")["shown"])}
            except Exception:
                out[which] = {"available": False, "shown": None}
        return out

    @r.post("/account/enroll/{which}")
    def enroll_reveal(which: str, b: dict):
        if which not in ENROLL:
            raise HTTPException(404)
        need_totp(b.get("totp"))                                   # the owner just proved the web code
        try:
            res = enroll_client(which).call("enroll_reveal")
        except Exception as e:
            code = getattr(e, "code", "")
            if code == "already_shown":
                raise HTTPException(409, {"error": "already_shown", "message": tr("این کلید قبلاً یک بار نشان داده شده است. مدیر سرور باید دوباره آن را آزاد کند (enroll-reset).")})
            raise HTTPException(503, {"error": "unavailable", "message": tr("سرویس میزبان در دسترس نیست.")})
        dbm.audit(con, "owner", "enroll_revealed", {"which": which})
        return {"secret": res["secret"], "uri": res["uri"]}

    @r.post("/account/recovery-codes")
    def recovery(b: dict):
        need_totp(b.get("totp"))
        con.execute("DELETE FROM recovery_codes")
        codes = [pysecrets.token_hex(5) for _ in range(8)]
        for c in codes:
            con.execute("INSERT INTO recovery_codes(code_hash) VALUES (?)", (sec.hash_token(c),))
        dbm.audit(con, "owner", "recovery_codes_generated", {})
        return {"codes": codes}  # shown once; only hashes are stored

    return r
