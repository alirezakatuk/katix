"""First-run onboarding without SSH: `python -m katix.admin setup-link` prints a single-use link (https://<host>/setup#<token>, 24 h). The page lets the owner
choose a password, add the TOTP secret to an authenticator (otpauth link), confirm with a code and save recovery codes. Impossible without a valid token, and the
whole flow is closed forever once an owner exists. Public routes (no session) but rate-limited like login; the token is only ever stored hashed."""
from katix.i18n import tr
import secrets as pysecrets
import time

import pyotp
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from ..core import db as dbm
from ..core import security as sec

TOKEN_TTL_S = 24 * 3600


def issue_token(con, ttl_s=TOKEN_TTL_S, now=None):
    """Used by the CLI. Returns the plaintext token (shown once). Invalidates earlier unused tokens."""
    now = now or time.time()
    if con.execute("SELECT 1 FROM owner").fetchone():
        raise ValueError("owner already exists")
    con.execute("UPDATE setup_tokens SET used_at=? WHERE used_at IS NULL", (now,))
    tok = pysecrets.token_urlsafe(32)
    con.execute("INSERT INTO setup_tokens(token_hash,created_at,expires_at) VALUES (?,?,?)", (sec.hash_token(tok), now, now + ttl_s))
    dbm.audit(con, "cli", "setup_link_issued", {"ttl_h": round(ttl_s / 3600, 1)})
    return tok


class BeginIn(BaseModel):
    token: str


class FinishIn(BaseModel):
    token: str
    password: str
    totp: str
    lang: str | None = None


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api/setup")
    con, cfg = app.state.db, app.state.cfg

    def ip_of(request):
        return app.state.client_ip(request)

    def gate(request, token):
        ip = ip_of(request)
        if sec.too_many_failures(con, ip, cfg):
            raise HTTPException(429, "too_many_attempts")
        if con.execute("SELECT 1 FROM owner").fetchone():
            raise HTTPException(409, {"error": "already_setup", "message": tr("راه‌اندازی اولیه قبلاً انجام شده است.")})
        row = con.execute("SELECT * FROM setup_tokens WHERE token_hash=?", (sec.hash_token(token or ""),)).fetchone()
        if not row or row["used_at"] is not None or row["expires_at"] < time.time():
            sec.record_attempt(con, ip, False)
            dbm.audit(con, "anon", "setup_bad_token", {"ip": ip})
            raise HTTPException(403, {"error": "bad_token", "message": tr("لینک راه‌اندازی نامعتبر یا منقضی است. روی سرور دوباره بسازید.")})
        return row

    @r.get("/status")
    def status():
        return {"needed": con.execute("SELECT 1 FROM owner").fetchone() is None}

    @r.post("/begin")
    def begin(b: BeginIn, request: Request):
        row = gate(request, b.token)
        secret = row["pending_secret"]
        if not secret:
            secret = sec.new_totp_secret()
            con.execute("UPDATE setup_tokens SET pending_secret=? WHERE token_hash=? AND pending_secret IS NULL", (secret, row["token_hash"]))
            secret = con.execute("SELECT pending_secret FROM setup_tokens WHERE token_hash=?", (row["token_hash"],)).fetchone()[0]
        return {"secret": secret, "uri": pyotp.TOTP(secret).provisioning_uri(name="owner", issuer_name="Katix"),
                "expires_in": int(row["expires_at"] - time.time())}

    @r.post("/finish")
    def finish(b: FinishIn, request: Request, response: Response):
        row = gate(request, b.token)
        if len(b.password) < 12:
            raise HTTPException(422, {"error": "weak_password", "message": tr("رمز عبور باید دست‌کم ۱۲ نویسه باشد.")})
        if not row["pending_secret"] or not sec.verify_totp(con, row["pending_secret"], b.totp):
            sec.record_attempt(con, ip_of(request), False)
            raise HTTPException(422, {"error": "bad_code", "message": tr("کد برنامه‌ی احراز هویت درست نیست؛ کلید را اضافه کرده‌اید؟")})
        # single-use, atomic: only one caller can flip used_at from NULL
        cur = con.execute("UPDATE setup_tokens SET used_at=? WHERE token_hash=? AND used_at IS NULL AND expires_at>?", (time.time(), row["token_hash"], time.time()))
        if cur.rowcount != 1:
            raise HTTPException(403, {"error": "bad_token", "message": tr("این لینک دیگر معتبر نیست.")})
        con.execute("INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES (1,?,?,?)", (sec.hash_password(b.password), row["pending_secret"], dbm.utcnow()))
        codes = [pysecrets.token_hex(5) for _ in range(8)]
        for c in codes:
            con.execute("INSERT INTO recovery_codes(code_hash) VALUES (?)", (sec.hash_token(c),))
        con.execute("UPDATE setup_tokens SET pending_secret=NULL")
        if b.lang in ("fa", "en"):
            app.state.settings.apply({"ui.language": b.lang}, "owner")
        dbm.audit(con, "owner", "owner_setup_done", {"ip": ip_of(request)})
        token, csrf = sec.create_session(con, request.headers.get("user-agent", ""), cfg.session_days)
        response.set_cookie("katix_session", token, httponly=True, secure=cfg.secure_cookies, samesite="strict", max_age=cfg.session_days * 86400, path="/")
        return {"csrf": csrf, "recovery_codes": codes}

    return r
