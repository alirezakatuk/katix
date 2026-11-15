from katix.i18n import tr
import asyncio
import functools
import contextvars
import os
import time
import secrets
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .brain import tools as tools_mod
from .brain.base import ClaudeCliBrain
from .brain.service import BrainService
from .core import db as dbm
from .core import jalali
from .core import registry as R
from .core import security as sec
from .core import settings as ST
from .core.config import Config
from .core.notifier import Notifier
from .core.scheduler import Scheduler
from .integrations.executor import ExecError, ExecutorClient
from .integrations.manager import ManagerClient, ManagerError

COOKIE = "katix_session"
cur_session = contextvars.ContextVar("cur_session", default=None)
SAFE = {"GET", "HEAD", "OPTIONS"}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; media-src 'self' blob: data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
MAX_BODY, MAX_BODY_BIG = 1_000_000, 6_000_000          # bytes; only audio upload and config import may be large
BIG_BODY_PATHS = {"/api/voice/transcribe", "/api/settings/import"}
PUBLIC_POST = {"/api/auth/login", "/api/auth/passkey/options", "/api/auth/passkey/login", "/api/setup/begin", "/api/setup/finish", "/api/push/ack", "/api/push/resubscribe"}   # no CSRF header possible (login) or HMAC/device-token authenticated (service worker)
LOCK_OK = {"/api/auth/me", "/api/auth/logout", "/api/health", "/api/auth/login"}   # reachable while the session is locked (plus /api/auth/unlock*)
WEEK = {"saturday": 5, "sunday": 6, "monday": 0}


def make_brain(cfg):
    if os.environ.get("KATIX_FAKE_BRAIN") == "1":  # e2e/dev only; never set in production compose
        from .brain.base import FakeBrain
        return FakeBrain()
    return ClaudeCliBrain(binary=os.environ.get("KATIX_CLAUDE_BIN", "claude"), home=os.path.join(cfg.data_dir, "claude-home"))


class LoginIn(BaseModel):
    password: str
    totp: str
    lang: str | None = None      # set only when the owner switched language on the login screen


def effective_week_start(S):
    w = S.get("owner.week_start")
    return w if w != "auto" else ("saturday" if S.get("ui.language") == "fa" else "monday")


def apply_locale(S):
    jalali.configure(S.get("owner.timezone"), WEEK.get(effective_week_start(S)), S.get("owner.calendar"))


def create_app(cfg: Config | None = None, brain=None) -> FastAPI:
    from .core import logbuf
    logbuf.install()
    cfg = cfg or Config()
    con = dbm.connect(cfg.db_path)
    dbm.migrate(con, cfg.migrations_dir)
    S = ST.Settings(con, cfg.data_dir)
    ST.set_current(S)
    cfg.settings = S
    apply_locale(S)
    S.subscribe(["owner.", "ui.language"], lambda keys: apply_locale(S))

    @asynccontextmanager
    async def lifespan(app):
        tasks = []
        app.state.loop = asyncio.get_running_loop()
        if os.environ.get("KATIX_BACKGROUND") == "1":
            tasks.append(asyncio.create_task(app.state.scheduler.run_forever()))
            app.state.telegram_ctl.start()
        yield
        await app.state.telegram_ctl.stop()
        for t in tasks:
            t.cancel()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.cfg, app.state.db, app.state.settings = cfg, con, S
    app.state.brain_service = BrainService(con, brain or make_brain(cfg))
    app.state.audit = functools.partial(dbm.audit, con)
    app.state.internal_token = secrets.token_urlsafe(32)

    def client_ip(request: Request) -> str:
        if cfg.trust_proxy:
            xff = request.headers.get("x-forwarded-for")
            if xff:
                return xff.split(",")[-1].strip()
        return request.client.host if request.client else "unknown"

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        request.state.session = None
        tok = request.cookies.get(COOKIE)
        if tok:
            request.state.session = sec.get_session(con, tok, cfg.session_days)
        sess = request.state.session
        cur_session.set(sess)
        if sess is not None and path.startswith("/api/") and path not in PUBLIC_POST:
            import time as _t
            now_t = _t.time()
            window = 0.5 if S.get("security.require_unlock_on_open") else S.get("security.autolock_min")
            if window and not sess["locked"] and sess["last_active"] and now_t - sess["last_active"] > window * 60 and not path.startswith("/api/auth/lock"):
                if con.execute("SELECT 1 FROM passkeys LIMIT 1").fetchone():
                    con.execute("UPDATE sessions SET locked=1 WHERE id=?", (sess["id"],))
                    request.state.session = sess = con.execute("SELECT * FROM sessions WHERE id=?", (sess["id"],)).fetchone()
                else:                                         # no quick-unlock method registered: the session simply ends (log in again)
                    con.execute("DELETE FROM sessions WHERE id=?", (sess["id"],))
                    request.state.session = sess = None
            if sess is not None and sess["locked"] and path not in LOCK_OK and not path.startswith("/api/auth/unlock"):
                return JSONResponse({"error": "locked"}, status_code=423)
            if sess is not None and not sess["locked"] and (not sess["last_active"] or now_t - sess["last_active"] > 10):
                con.execute("UPDATE sessions SET last_active=? WHERE id=?", (now_t, sess["id"]))
        if path.startswith("/api/"):
            for prefix, mod in R.MODULE_PREFIXES.items():
                if (path == prefix or path.startswith(prefix + "/")) and not S.get(f"modules.{mod}.enabled"):
                    return JSONResponse({"error": "module_disabled"}, status_code=404)
        if request.method not in SAFE:
            limit = MAX_BODY_BIG if path in BIG_BODY_PATHS else MAX_BODY
            try:
                if int(request.headers.get("content-length", 0)) > limit:
                    return JSONResponse({"error": "too_large"}, status_code=413)
            except ValueError:
                return JSONResponse({"error": "bad_length"}, status_code=400)
            if "chunked" in request.headers.get("transfer-encoding", "").lower():
                return JSONResponse({"error": "chunked_not_allowed"}, status_code=411)
        if request.method not in SAFE and path.startswith("/api/"):
            origin = request.headers.get("origin")
            host = request.headers.get("host", "")
            allowed = {f"http://{host}", f"https://{host}", S.get("system.public_url").rstrip("/"), *cfg.allowed_origins}
            if origin is not None and origin not in allowed:
                return JSONResponse({"error": "bad_origin"}, status_code=403)
            if path not in PUBLIC_POST:
                s = request.state.session
                if s is not None and not secrets.compare_digest(request.headers.get("x-csrf", ""), s["csrf"]):
                    return JSONResponse({"error": "csrf"}, status_code=403)
        cid = request.headers.get("x-client-id", "")[:64] if request.method in ("POST", "PUT", "PATCH") and request.state.session is not None else ""
        if cid:   # offline-queue replay: the same client id is applied at most once
            if con.execute("SELECT 1 FROM client_ops WHERE client_id=?", (cid,)).fetchone():
                return JSONResponse({"ok": True, "duplicate": True}, status_code=200)
        resp = await call_next(request)
        if cid and resp.status_code < 400:
            con.execute("INSERT OR IGNORE INTO client_ops(client_id,ts) VALUES (?,?)", (cid, dbm.utcnow()))
        if path == "/sw.js":
            resp.headers["Service-Worker-Allowed"] = "/"
            resp.headers["Cache-Control"] = "no-cache"
        if request.url.scheme == "https" or (cfg.trust_proxy and request.headers.get("x-forwarded-proto") == "https"):
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        resp.headers["Permissions-Policy"] = "camera=(), geolocation=(), microphone=(self)"
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store" if path.startswith("/api/") else resp.headers.get("Cache-Control", "no-cache")
        if path.startswith(("/fonts/", "/icons/")) and resp.status_code == 200:       # never-changing binary assets: a week in the HTTP cache (the service worker caches them too)
            resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp

    def require_session(request: Request):
        if request.state.session is None:
            raise HTTPException(401, "unauthenticated")
        return request.state.session

    app.state.require_session = require_session

    REASON_FA = {"empty": "کد دو مرحله‌ای لازم است.", "format": "کد باید ۶ رقم باشد.", "wrong": "کد نادرست است. مطمئن شوید کد ورودِ «Katix» را می‌زنید (نه کد اجراکننده یا مدیر).",
                 "replayed": "این کد قبلاً استفاده شده است؛ منتظر کد بعدی (۳۰ ثانیه) بمانید.", "expired": "این کد منقضی شده یا ساعت گوشی دقیق نیست؛ کد تازه را بزنید.",
                 "other_entry": "این کد مربوط به «{who}» است، نه ورود به سایت. کد ورودِ «Katix» را بزنید."}

    def which_other_entry(code):
        """If the code matches the executor's or the manager's authenticator entry, say so (the services answer without consuming the code; strictly rate-limited there)."""
        for svc, fa_name in (("executor", "Katix executor"), ("manager", "Katix manager")):
            c = getattr(app.state, svc, None)
            if c is None:
                continue
            try:
                if c.call("totp_probe", code=code).get("match"):
                    return fa_name
            except Exception:
                continue
        return None

    def need_totp(code):
        """Owner's strong factor: inside a valid step-up window no code is asked; otherwise a fresh, single-use TOTP. A successful check opens the window for this session, so a save that sends
        several requests (or the next change a minute later) never asks again. Raises 403 {error: totp_required, reason} otherwise; the audit entry records the REASON, never the code."""
        s = cur_session.get()
        if s is not None and s["stepup_until"] and s["stepup_until"] > time.time():
            return True
        o = con.execute("SELECT totp_secret FROM owner WHERE id=1").fetchone()
        ok, reason = sec.check_totp(con, o["totp_secret"], code) if o else (False, "empty")
        if ok:
            if s is not None:
                con.execute("UPDATE sessions SET stepup_until=? WHERE id=?", (time.time() + S.get("security.stepup_minutes") * 60, s["id"]))
            return True
        if reason != "empty":                                  # an empty first probe (the UI then asks for the code) is not a failure
            if reason in ("wrong", "format"):
                who = which_other_entry(sec.normalize_code(code))
                if who:
                    reason = "other_entry"
                    dbm.audit(con, "owner", "totp_check_failed", {"reason": reason, "entry": who})
                    raise HTTPException(403, {"error": "totp_required", "reason": reason, "message": tr(REASON_FA["other_entry"], who=who)})
            dbm.audit(con, "owner", "totp_check_failed", {"reason": reason})
        raise HTTPException(403, {"error": "totp_required", "reason": reason, "message": tr(REASON_FA.get(reason, REASON_FA["empty"]))})

    app.state.need_totp = need_totp

    import hashlib as _h
    web_dir = os.path.join(os.path.dirname(__file__), "web")
    _hh = _h.sha1()
    for root_, _, fs_ in sorted(os.walk(web_dir)):
        for f_ in sorted(fs_):
            if f_.endswith((".js", ".css", ".html", ".webmanifest")):
                _hh.update(open(os.path.join(root_, f_), "rb").read())
    BUILD = _hh.hexdigest()[:10]

    @app.get("/api/health")
    def health():
        return {"ok": True, "build": BUILD}

    @app.post("/api/auth/login")
    def login(body: LoginIn, request: Request, response: Response):
        ip = client_ip(request)
        if sec.too_many_failures(con, ip, cfg):
            dbm.audit(con, "anon", "login_locked", {"ip": ip})
            raise HTTPException(429, "too_many_attempts")
        owner = con.execute("SELECT * FROM owner WHERE id=1").fetchone()
        pw_ok = sec.check_password(owner["pw_hash"] if owner else None, body.password)
        # second factor: TOTP, or a one-time recovery code; checked only after the password is right
        second = bool(owner) and pw_ok and (sec.verify_totp(con, owner["totp_secret"], body.totp) or sec.use_recovery_code(con, body.totp))
        if not (pw_ok and second):
            sec.record_attempt(con, ip, False)
            dbm.audit(con, "anon", "login_failed", {"ip": ip})
            raise HTTPException(401, "invalid_credentials")
        sec.record_attempt(con, ip, True)
        token, csrf = sec.create_session(con, request.headers.get("user-agent", ""), cfg.session_days, factor="password+totp", stepup_s=S.get("security.stepup_minutes") * 60)
        response.set_cookie(COOKIE, token, httponly=True, secure=cfg.secure_cookies, samesite="strict",
                            max_age=cfg.session_days * 86400, path="/")
        dbm.audit(con, "owner", "login_ok", {"ip": ip, "factor": "password+totp"})
        if body.lang in ("fa", "en") and body.lang != S.get("ui.language"):
            S.apply({"ui.language": body.lang}, "owner")
        return {"csrf": csrf}

    @app.get("/api/ui/lang")
    def ui_lang():
        """Public on purpose: the login screen needs the language before there is a session. Reveals nothing but fa|en."""
        return {"language": S.get("ui.language")}

    @app.get("/api/auth/me")
    def me(s=Depends(require_session)):
        return {"authenticated": True, "csrf": s["csrf"], "locked": bool(s["locked"]), "passkeys": con.execute("SELECT COUNT(*) FROM passkeys").fetchone()[0]}

    @app.post("/api/auth/logout")
    def logout(response: Response, s=Depends(require_session)):
        con.execute("DELETE FROM sessions WHERE id=?", (s["id"],))
        response.delete_cookie(COOKIE, path="/")
        dbm.audit(con, "owner", "logout", {})
        return {"ok": True}

    @app.post("/api/auth/logout-all")
    def logout_all(response: Response, s=Depends(require_session)):
        con.execute("DELETE FROM sessions")
        response.delete_cookie(COOKIE, path="/")
        dbm.audit(con, "owner", "logout_all", {})
        return {"ok": True}

    # ---- subsystems
    from .api import chat as chat_api, internal as internal_api, notifications as notif_api, productivity as prod_api
    from .api import reports as reports_api, settings as settings_api, servers as servers_api, monitor as monitor_api, news_content as news_content_api, wellness as wellness_api, voice as voice_api, system as system_api, dashboard as dashboard_api, push as push_api, passkeys as passkeys_api, manager as manager_api, setup as setup_api, hostpk as hostpk_api
    from .integrations.telegram import TelegramCtl
    from .modules import reports as reports_mod
    from .modules.prompts_job import run_scheduled_prompts
    from .modules.reminder_job import deliver_due_reminders

    from .modules.voice import VoiceService
    app.state.voice = VoiceService(app)
    app.state.scheduler = Scheduler()
    app.state.telegram_ctl = TelegramCtl(app)
    from .push.service import PushService, digest_job as push_digest_job, escalation_job
    app.state.push = PushService(app)
    app.state.notifier = Notifier(con, lambda: app.state.telegram, lambda: app.state.push)
    S.subscribe(["telegram.", "modules.telegram"], app.state.telegram_ctl.reload)
    app.state.telegram_ctl.reload()  # builds client/bot objects (polling starts in lifespan)
    app.state.executor = ExecutorClient(os.environ.get("KATIX_EXECUTOR_SOCKET", "/run/katix/executor.sock"),
                                        os.environ.get("KATIX_EXECUTOR_KEY", "/run/katix/link.key")) \
        if os.environ.get("KATIX_EXECUTOR_SOCKET", "/run/katix/executor.sock") and os.path.exists(os.environ.get("KATIX_EXECUTOR_KEY", "/run/katix/link.key")) else None
    _ms = os.environ.get("KATIX_MANAGER_SOCKET", "/run/katix/manager.sock")
    app.state.manager = ManagerClient(_ms, os.environ.get("KATIX_MANAGER_KEY", "/run/katix/manager.key")) if _ms else None
    app.state.policy_cache = {}

    def policy_source():
        import time as _t
        c = app.state.policy_cache
        if c.get("exp", 0) > _t.time():
            return c.get("pol")
        pol = None
        if app.state.executor is not None:
            try:
                pol = app.state.executor.call("policy_get")["policy"]
            except ExecError:
                pol = None
        c.update(pol=pol, exp=_t.time() + 5)
        return pol

    S.policy_source = policy_source

    def notify_nowait(kind, text, buttons=None, **kw):
        """Callable from sync code (brain tools run in a worker thread): schedule delivery on the event loop when there is one."""
        coro = app.state.notifier.notify(kind, text, buttons, **kw)
        loop = getattr(app.state, "loop", None)
        try:
            asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            if loop is not None and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                coro.close()
                con.execute("INSERT INTO notifications(ts,kind,text) VALUES (?,?,?)", (dbm.utcnow(), kind, text))

    app.state.notify_nowait = notify_nowait

    from .modules import events as events_mod, monitor as monitor_mod, orders as orders_mod

    async def emit(etype, data, origin="system"):
        return await events_mod.emit(app, etype, data, origin)

    def emit_nowait(etype, data):
        coro = emit(etype, data)
        try:
            asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            loop = getattr(app.state, "loop", None)
            if loop is not None and loop.is_running():
                asyncio.run_coroutine_threadsafe(coro, loop)
            else:
                coro.close()

    app.state.emit, app.state.emit_nowait = emit, emit_nowait
    from .modules import servers as servers_mod
    app.state.tools = tools_mod.build(con, S, extra=servers_mod.tool_specs(app))

    def call_tool(name, args):
        """Single choke point for brain tools: honours brain.tools_enabled and per-module switches."""
        mod = R.TOOL_MODULE.get(name)
        if name not in S.get("brain.tools_enabled") or (mod and not S.get(f"modules.{mod}.enabled")):
            raise tools_mod.ToolError("tool disabled")
        res = tools_mod.call(app.state.tools, name, args)
        turn = getattr(app.state, "active_turn", None)
        if turn is not None:
            turn.record(name, args, res)
        return res

    app.state.active_turn = None
    app.state.call_tool = call_tool
    br = app.state.brain_service.brain
    if hasattr(br, "configure_tools"):
        br.configure_tools(app.state.internal_token)

    app.state.scheduler.add("reminders", 20, lambda: deliver_due_reminders(app))
    app.state.scheduler.add("reports", 60, lambda: reports_mod.run_scheduled(app), run_at_start=True)
    app.state.scheduler.add("prompts", 60, lambda: run_scheduled_prompts(app))
    app.state.scheduler.add("push_escalation", 30, lambda: escalation_job(app))
    app.state.scheduler.add("push_digest", 60, lambda: push_digest_job(app))
    app.state.scheduler.add("monitor", 15, lambda: monitor_mod.run_due(app))

    async def orders_job():
        import time as _t
        last = getattr(app.state, "orders_last", 0)
        if _t.time() - last >= S.get("monitoring.orders_interval_s"):
            app.state.orders_last = _t.time()
            await orders_mod.poll(app)

    async def cleanup_job():
        con.execute("DELETE FROM sessions WHERE expires_at<?", (dbm.utcnow(),))
        monitor_mod.cleanup(con, S.get("monitoring.result_retention_days"))
        news_mod.cleanup(con, S.get("news.retention_days"))
        backup_mod.retention_job(con)

    from .modules import content as content_mod, news as news_mod
    app.state.scheduler.add("news_fetch", 60, lambda: news_mod.fetch_all(app))
    app.state.scheduler.add("news_digest", 60, lambda: news_mod.digest_job(app))
    from .modules import health as health_mod
    app.state.scheduler.add("health_reminders", 60, lambda: health_mod.reminders_job(app))
    app.state.scheduler.add("content_publish", 30, lambda: content_mod.publish_job(app))
    app.state.scheduler.add("orders", 10, orders_job)
    from .modules import backup as backup_mod
    app.state.scheduler.add("backup", 300, lambda: backup_mod.backup_job(app))
    app.state.scheduler.add("cleanup", 86400, cleanup_job)
    for mod in (chat_api, prod_api, internal_api, notif_api, reports_api, settings_api, servers_api, monitor_api, news_content_api, wellness_api, voice_api, system_api, dashboard_api, push_api, passkeys_api, manager_api, hostpk_api):
        app.include_router(mod.build_router(app))
    app.include_router(push_api.build_public(app))
    app.include_router(setup_api.build_router(app))
    app.include_router(passkeys_api.build_public(app))
    app.state.client_ip = client_ip

    def index_page():
        """index.html with <html lang dir> for the owner's UI language (no flash of the wrong direction before the script runs)."""
        from fastapi.responses import HTMLResponse
        page = open(os.path.join(os.path.dirname(__file__), "web", "index.html"), encoding="utf8").read()
        fa = S.get("ui.language") == "fa"
        return HTMLResponse(page.replace('<html lang="en" dir="ltr">', '<html lang="fa" dir="rtl">' if fa else '<html lang="en" dir="ltr">', 1), headers={"Cache-Control": "no-store"})

    app.add_api_route("/setup", index_page, methods=["GET"], include_in_schema=False)
    app.add_api_route("/", index_page, methods=["GET"], include_in_schema=False)

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def manifest():
        from fastapi.responses import JSONResponse
        from . import manifest_i18n
        return JSONResponse(manifest_i18n.build(S.get("ui.language")), media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})

    from starlette.middleware.gzip import GZipMiddleware

    class StaticGZip:
        """gzip for the public static shell only (JS/CSS/HTML/manifest). API responses are never compressed (BREACH-style attacks on secrets; SSE streams)."""
        def __init__(self, inner):
            self.inner, self.gz = inner, GZipMiddleware(inner, minimum_size=600)

        async def __call__(self, scope, receive, send):
            path = scope.get("path", "")
            if scope["type"] == "http" and (path in ("/", "/setup") or path.endswith((".js", ".css", ".html", ".webmanifest", ".json", ".svg"))):      # text only: fonts/PNGs are already compressed
                return await self.gz(scope, receive, send)
            return await self.inner(scope, receive, send)
    app.add_middleware(StaticGZip)

    app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "web"), html=True), name="web")
    return app
