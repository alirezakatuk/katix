import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError

from .db import audit, utcnow

def _now():
    return time.time()  # indirection so tests can step the clock


_ph = PasswordHasher()
# Verified against when the owner does not exist, so timing does not leak state.
_DUMMY = _ph.hash("dummy-password-for-timing")


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def check_password(pw_hash: str | None, pw: str) -> bool:
    try:
        return _ph.verify(pw_hash or _DUMMY, pw) and pw_hash is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_totp_secret() -> str:
    return pyotp.random_base32()


_DIGITS = {**{0x06F0 + i: 48 + i for i in range(10)}, **{0x0660 + i: 48 + i for i in range(10)}}      # Persian (۰-۹) and Arabic-Indic (٠-٩) -> ASCII
_JUNK = dict.fromkeys(map(ord, " \t\r\n-_.\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u00a0\u066c\u066b"), None)


def normalize_code(code) -> str:
    """What the owner typed/pasted -> plain ASCII digits (Persian/Arabic digits converted, spaces/dashes/RTL marks dropped). Never raises."""
    try:
        return str(code or "").translate(_DIGITS).translate(_JUNK)
    except Exception:
        return ""


def check_totp(con, secret: str, code) -> tuple[bool, str]:
    """(ok, reason). reason: ok | empty | format | wrong | replayed | expired.  `replayed` = a correct code of a 30 s step that was already used; `expired` = a code of a
    recent step outside the +-1 tolerance (slow typing or a skewed clock). The code itself is never logged."""
    code = normalize_code(code)
    if not code:
        return False, "empty"
    if not (code.isascii() and code.isdigit() and len(code) == 6):
        return False, "format"
    totp = pyotp.TOTP(secret)
    now = int(_now())
    for off in (0, -1, 1):
        step = now // 30 + off
        if hmac.compare_digest(totp.at(step * 30).encode(), code.encode()):
            try:
                con.execute("INSERT INTO totp_used(step) VALUES (?)", (step,))
            except Exception:
                return False, "replayed"
            con.execute("DELETE FROM totp_used WHERE step < ?", (step - 10,))
            return True, "ok"
    for off in (-4, -3, -2, 2, 3, 4):
        if hmac.compare_digest(totp.at((now // 30 + off) * 30).encode(), code.encode()):
            return False, "expired"
    return False, "wrong"


def verify_totp(con, secret: str, code: str) -> bool:
    """Accept a code once per 30 s step (replay protection), tolerate +-1 step of clock skew."""
    return check_totp(con, secret, code)[0]


def hash_token(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()


def create_session(con, ua: str, days: int, factor: str = "", stepup_s: int = 0):
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    exp = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute(
        "INSERT INTO sessions(token_hash,csrf,created_at,expires_at,ua,factor,stepup_until) VALUES (?,?,?,?,?,?,?)",
        (hash_token(token), csrf, utcnow(), exp, (ua or "")[:200], factor or None, (time.time() + stepup_s) if stepup_s else None),
    )
    return token, csrf


def get_session(con, token: str | None, days: int):
    if not token:
        return None
    r = con.execute("SELECT * FROM sessions WHERE token_hash=?", (hash_token(token),)).fetchone()
    if not r or r["expires_at"] < utcnow():
        return None
    # sliding expiry
    new_exp = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute("UPDATE sessions SET expires_at=? WHERE id=?", (new_exp, r["id"]))
    return r


def too_many_failures(con, ip: str, cfg) -> bool:
    since = time.time() - cfg.fail_window_s
    per_ip = con.execute(
        "SELECT COUNT(*) FROM login_attempts WHERE ip=? AND ok=0 AND ts>?", (ip, since)
    ).fetchone()[0]
    glob = con.execute("SELECT COUNT(*) FROM login_attempts WHERE ok=0 AND ts>?", (since,)).fetchone()[0]
    return per_ip >= cfg.max_fail_per_ip or glob >= cfg.max_fail_global


def record_attempt(con, ip: str, ok: bool):
    con.execute("INSERT INTO login_attempts(ip,ts,ok) VALUES (?,?,?)", (ip, time.time(), int(ok)))
    con.execute("DELETE FROM login_attempts WHERE ts < ?", (time.time() - 86400,))


def use_recovery_code(con, code: str) -> bool:
    code = normalize_code(code).lower() if len(normalize_code(code)) == 10 else (code or "").strip().lower()
    r = con.execute("SELECT id FROM recovery_codes WHERE code_hash=? AND used_at IS NULL", (hash_token(code),)).fetchone() if len(code) == 10 else None
    if not r:
        return False
    con.execute("UPDATE recovery_codes SET used_at=? WHERE id=?", (utcnow(), r["id"]))
    return True
