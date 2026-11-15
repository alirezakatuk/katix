from katix.i18n import tr
import json
import secrets
import time
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request

from ..core import db as dbm
from ..core import webauthn as WA

CHALLENGE_TTL = 300


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api/auth", dependencies=[Depends(app.state.require_session)])
    con = app.state.db
    S = app.state.settings

    def rp():
        u = urlparse(S.get("system.public_url"))
        origin = f"{u.scheme}://{u.netloc}"
        return u.hostname, origin

    def new_challenge(purpose, sid):
        ch = WA.b64u(secrets.token_bytes(32))
        con.execute("DELETE FROM webauthn_challenges WHERE ts<?", (time.time() - CHALLENGE_TTL,))
        con.execute("INSERT INTO webauthn_challenges(challenge,purpose,session_id,ts) VALUES (?,?,?,?)", (ch, purpose, sid, time.time()))
        return ch

    def take_challenge(ch, purpose, sid):
        row = con.execute("SELECT * FROM webauthn_challenges WHERE challenge=? AND purpose=?", (ch, purpose)).fetchone()
        con.execute("DELETE FROM webauthn_challenges WHERE challenge=?", (ch,))        # single use, even on failure
        if not row or row["ts"] < time.time() - CHALLENGE_TTL or row["session_id"] != sid:
            raise HTTPException(400, {"error": "bad_challenge", "message": tr("درخواست منقضی شده است؛ دوباره امتحان کنید.")})

    def fail(e):
        raise HTTPException(400, {"error": "webauthn", "message": tr("تأیید Face ID نامعتبر بود.")})

    def verify_assertion_for(b, purpose, sid, host, origin):
        try:
            cd = WA.unb64u(b["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            take_challenge(ch, purpose, sid)
            row = con.execute("SELECT * FROM passkeys WHERE cred_id=?", (b["id"],)).fetchone()
            if not row:
                raise WA.WebAuthnError("unknown credential")
            count = WA.verify_assertion(WA.unb64u(b["authenticatorData"]), cd, WA.unb64u(b["signature"]), ch, origin, host, WA.unb64u(row["pub_x"]), WA.unb64u(row["pub_y"]), row["sign_count"])
        except HTTPException:
            raise
        except (WA.WebAuthnError, KeyError, ValueError):
            app.state.audit("owner", purpose + "_failed", {})
            fail(None)
        con.execute("UPDATE passkeys SET sign_count=?, last_used=? WHERE id=?", (count, dbm.utcnow(), row["id"]))
        return row

    @r.get("/passkeys")
    def list_():
        return [dict(x) for x in con.execute("SELECT id,name,created_at,last_used FROM passkeys ORDER BY id")]

    @r.post("/passkeys/options")
    def reg_options(request: Request, b: dict):
        app.state.need_totp(b.get("totp"))                    # adding a way to unlock the app is a security change
        host, _ = rp()
        sid = request.state.session["id"]
        return {"challenge": new_challenge("register", sid), "rp": {"id": host, "name": "Katix"}, "user": {"id": WA.b64u(b"katix-owner"), "name": "owner", "displayName": "Katix"},
                "pubKeyCredParams": [{"type": "public-key", "alg": -7}], "timeout": 60000, "attestation": "none",
                "authenticatorSelection": {"authenticatorAttachment": "platform", "residentKey": "required", "userVerification": "required"},
                "excludeCredentials": [{"type": "public-key", "id": x["cred_id"]} for x in con.execute("SELECT cred_id FROM passkeys")]}

    @r.post("/passkeys/register")
    def register(request: Request, b: dict):
        host, origin = rp()
        sid = request.state.session["id"]
        try:
            cd = WA.unb64u(b["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            take_challenge(ch, "register", sid)
            cred_id, x, y, count = WA.verify_registration(WA.unb64u(b["attestationObject"]), cd, ch, origin, host)
        except HTTPException:
            raise
        except (WA.WebAuthnError, KeyError, ValueError):
            fail(None)
        try:
            con.execute("INSERT INTO passkeys(cred_id,pub_x,pub_y,sign_count,name,created_at) VALUES (?,?,?,?,?,?)",
                        (WA.b64u(cred_id), WA.b64u(x), WA.b64u(y), count, str(b.get("name") or "Face ID")[:60], dbm.utcnow()))
        except Exception:
            raise HTTPException(409, {"error": "exists", "message": tr("این Face ID قبلاً ثبت شده است.")})
        app.state.audit("owner", "passkey_registered", {})
        return {"ok": True}

    @r.delete("/passkeys/{pid}")
    def delete(pid: int, b: dict):
        app.state.need_totp(b.get("totp"))
        con.execute("DELETE FROM passkeys WHERE id=?", (pid,))
        app.state.audit("owner", "passkey_deleted", {"id": pid})
        return {"ok": True}

    @r.post("/lock")
    def lock(request: Request):
        con.execute("UPDATE sessions SET locked=1 WHERE id=?", (request.state.session["id"],))
        return {"locked": True}

    @r.get("/unlock/options")
    def unlock_options(request: Request):
        host, _ = rp()
        creds = [x["cred_id"] for x in con.execute("SELECT cred_id FROM passkeys")]
        if not creds:
            raise HTTPException(409, {"error": "no_passkey", "message": tr("Face ID ثبت نشده است؛ با رمز و کد وارد شوید.")})
        return {"challenge": new_challenge("unlock", request.state.session["id"]), "rpId": host, "timeout": 60000, "userVerification": "required",
                "allowCredentials": [{"type": "public-key", "id": c} for c in creds]}

    @r.post("/unlock")
    def unlock(request: Request, b: dict):
        host, origin = rp()
        sid = request.state.session["id"]
        try:
            cd = WA.unb64u(b["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            take_challenge(ch, "unlock", sid)
            row = con.execute("SELECT * FROM passkeys WHERE cred_id=?", (b["id"],)).fetchone()
            if not row:
                raise WA.WebAuthnError("unknown credential")
            count = WA.verify_assertion(WA.unb64u(b["authenticatorData"]), cd, WA.unb64u(b["signature"]), ch, origin, host, WA.unb64u(row["pub_x"]), WA.unb64u(row["pub_y"]), row["sign_count"])
        except HTTPException:
            raise
        except (WA.WebAuthnError, KeyError, ValueError):
            app.state.audit("owner", "unlock_failed", {})
            fail(None)
        con.execute("UPDATE passkeys SET sign_count=?, last_used=? WHERE id=?", (count, dbm.utcnow(), row["id"]))
        con.execute("UPDATE sessions SET locked=0, last_active=? WHERE id=?", (time.time(), sid))
        app.state.audit("owner", "unlocked_with_passkey", {})
        return {"ok": True}

    # ---- web step-up with Face ID: opens a short window (security.stepup_minutes) in which sensitive changes need no code
    @r.get("/stepup/options")
    def stepup_options(request: Request):
        host, _ = rp()
        creds = [x["cred_id"] for x in con.execute("SELECT cred_id FROM passkeys")]
        if not creds:
            raise HTTPException(409, {"error": "no_passkey", "message": tr("Face ID ثبت نشده است.")})
        return {"challenge": new_challenge("stepup", request.state.session["id"]), "rpId": host, "timeout": 60000, "userVerification": "required",
                "allowCredentials": [{"type": "public-key", "id": c} for c in creds]}

    @r.post("/stepup/end")
    def stepup_end(request: Request):
        """Close the step-up window now (the next sensitive action asks for Face ID or a code again)."""
        con.execute("UPDATE sessions SET stepup_until=NULL WHERE id=?", (request.state.session["id"],))
        return {"ok": True}

    @r.post("/stepup")
    def stepup(request: Request, b: dict):
        host, origin = rp()
        sid = request.state.session["id"]
        verify_assertion_for(b, "stepup", sid, host, origin)
        until = time.time() + S.get("security.stepup_minutes") * 60
        con.execute("UPDATE sessions SET stepup_until=? WHERE id=?", (until, sid))
        app.state.audit("owner", "stepup_ok", {"factor": "passkey", "minutes": S.get("security.stepup_minutes")})
        return {"ok": True, "until": until}

    return r


def build_public(app):
    """Passwordless login: a passkey assertion with user verification counts as BOTH factors (possession + biometric/passcode). Public, rate-limited like the password login."""
    from fastapi import Response
    from ..core import security as sec
    r = APIRouter(prefix="/api/auth/passkey")
    con, S, cfg = app.state.db, app.state.settings, app.state.cfg

    def rp():
        u = urlparse(S.get("system.public_url"))
        return u.hostname, f"{u.scheme}://{u.netloc}"

    @r.post("/options")
    def options(request: Request):
        ip = app.state.client_ip(request)
        if sec.too_many_failures(con, ip, cfg):
            raise HTTPException(429, "too_many_attempts")
        host, _ = rp()
        creds = [x["cred_id"] for x in con.execute("SELECT cred_id FROM passkeys")]
        if not creds:
            raise HTTPException(409, {"error": "no_passkey", "message": tr("Face ID هنوز ثبت نشده است؛ با رمز و کد وارد شوید.")})
        con.execute("DELETE FROM webauthn_challenges WHERE ts<?", (time.time() - CHALLENGE_TTL,))
        ch = WA.b64u(secrets.token_bytes(32))
        con.execute("INSERT INTO webauthn_challenges(challenge,purpose,session_id,ts) VALUES (?,?,?,?)", (ch, "login", None, time.time()))
        return {"challenge": ch, "rpId": host, "timeout": 60000, "userVerification": "required", "allowCredentials": [{"type": "public-key", "id": c} for c in creds]}

    @r.post("/login")
    def login(request: Request, response: Response, b: dict):
        ip = app.state.client_ip(request)
        if sec.too_many_failures(con, ip, cfg):
            raise HTTPException(429, "too_many_attempts")
        host, origin = rp()
        bad = HTTPException(401, {"error": "webauthn", "message": tr("ورود با Face ID ناموفق بود.")})
        try:
            cd = WA.unb64u(b["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            row = con.execute("SELECT * FROM webauthn_challenges WHERE challenge=? AND purpose='login'", (ch,)).fetchone()
            con.execute("DELETE FROM webauthn_challenges WHERE challenge=?", (ch,))             # single use, even on failure
            if not row or row["ts"] < time.time() - CHALLENGE_TTL:
                raise WA.WebAuthnError("challenge")
            key = con.execute("SELECT * FROM passkeys WHERE cred_id=?", (b["id"],)).fetchone()
            if not key:
                raise WA.WebAuthnError("unknown credential")
            count = WA.verify_assertion(WA.unb64u(b["authenticatorData"]), cd, WA.unb64u(b["signature"]), ch, origin, host, WA.unb64u(key["pub_x"]), WA.unb64u(key["pub_y"]), key["sign_count"])
        except (WA.WebAuthnError, KeyError, ValueError, TypeError):
            sec.record_attempt(con, ip, False)
            app.state.audit("anon", "passkey_login_failed", {"ip": ip})
            raise bad
        sec.record_attempt(con, ip, True)
        con.execute("UPDATE passkeys SET sign_count=?, last_used=? WHERE id=?", (count, dbm.utcnow(), key["id"]))
        token, csrf = sec.create_session(con, request.headers.get("user-agent", ""), cfg.session_days, factor="passkey", stepup_s=S.get("security.stepup_minutes") * 60)
        response.set_cookie("katix_session", token, httponly=True, secure=cfg.secure_cookies, samesite="strict", max_age=cfg.session_days * 86400, path="/")
        app.state.audit("owner", "login_ok", {"ip": ip, "factor": "passkey"})
        return {"csrf": csrf}

    return r
