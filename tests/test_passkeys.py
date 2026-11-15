import hashlib, json, os, struct, time
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from conftest import login, fresh_totp, env  # noqa
from katix.core import webauthn as WA

HOST, ORIGIN = "katix.example.com", "https://katix.example.com"


def cbor(o):
    if isinstance(o, bool):
        return b"\xf5" if o else b"\xf4"
    if isinstance(o, int):
        if o >= 0:
            return _hdr(0, o)
        return _hdr(1, -1 - o)
    if isinstance(o, bytes):
        return _hdr(2, len(o)) + o
    if isinstance(o, str):
        b = o.encode(); return _hdr(3, len(b)) + b
    if isinstance(o, list):
        return _hdr(4, len(o)) + b"".join(cbor(x) for x in o)
    if isinstance(o, dict):
        return _hdr(5, len(o)) + b"".join(cbor(k) + cbor(v) for k, v in o.items())
    raise TypeError(o)


def _hdr(major, n):
    if n < 24: return bytes([major << 5 | n])
    if n < 256: return bytes([major << 5 | 24, n])
    if n < 65536: return bytes([major << 5 | 25]) + n.to_bytes(2, "big")
    return bytes([major << 5 | 26]) + n.to_bytes(4, "big")


class Authenticator:
    """A synthetic platform authenticator (what Face ID/Touch ID does): ES256 key, UV flag, counter."""

    def __init__(self, rp=HOST, origin=ORIGIN):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.rp, self.origin, self.count = rp, origin, 0

    def _pub(self):
        n = self.key.public_key().public_numbers()
        return n.x.to_bytes(32, "big"), n.y.to_bytes(32, "big")

    def create(self, challenge, flags=0x45, rp=None, origin=None, typ="webauthn.create"):
        x, y = self._pub()
        cose = cbor({1: 2, 3: -7, -1: 1, -2: x, -3: y})
        ad = hashlib.sha256((rp or self.rp).encode()).digest() + bytes([flags]) + struct.pack(">I", self.count) + b"\x00" * 16 + struct.pack(">H", len(self.cred_id)) + self.cred_id + cose
        cd = json.dumps({"type": typ, "challenge": challenge, "origin": origin or self.origin}).encode()
        return {"id": WA.b64u(self.cred_id), "clientDataJSON": WA.b64u(cd), "attestationObject": WA.b64u(cbor({"fmt": "none", "attStmt": {}, "authData": ad}))}

    def get(self, challenge, flags=0x05, rp=None, origin=None, count=None, typ="webauthn.get", key=None):
        self.count = (self.count + 1) if count is None else count
        ad = hashlib.sha256((rp or self.rp).encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
        cd = json.dumps({"type": typ, "challenge": challenge, "origin": origin or self.origin}).encode()
        sig = (key or self.key).sign(ad + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": WA.b64u(self.cred_id), "clientDataJSON": WA.b64u(cd), "authenticatorData": WA.b64u(ad), "signature": WA.b64u(sig)}


def reg(c, secret, a=None, **kw):
    a = a or Authenticator()
    opts = c.post("/api/auth/passkeys/options", json={"totp": fresh_totp(secret)}).json()
    r = c.post("/api/auth/passkeys/register", json={**a.create(opts["challenge"], **kw), "name": "iPhone"})
    return a, opts, r


def start(env_):
    app, c, secret = env_
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    return app, c, secret


# ---------- primitives
def test_cbor_decoder_roundtrip_on_webauthn_shapes():
    o = {"fmt": "none", "attStmt": {}, "authData": b"\x01" * 300, 1: 2, -2: b"x" * 32, "l": [1, -5, 70000, True]}
    assert WA.cbor_decode(cbor(o))[0] == o
    for bad in (b"", b"\xff", b"\x5f", b"\xa1"):
        with pytest.raises(WA.WebAuthnError):
            WA.cbor_decode(bad)


# ---------- registration
def test_register_needs_totp_and_valid_attestation(env):
    app, c, secret = start(env)
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")           # the login opened a short step-up window; this test is about a session WITHOUT a recent proof
    assert c.post("/api/auth/passkeys/options", json={}).status_code == 403
    a, opts, r = reg(c, secret)
    assert r.status_code == 200 and opts["rp"]["id"] == HOST and opts["pubKeyCredParams"] == [{"type": "public-key", "alg": -7}] and opts["authenticatorSelection"]["userVerification"] == "required"
    assert c.get("/api/auth/passkeys").json()[0]["name"] == "iPhone"
    assert reg(c, secret, a)[2].status_code == 409                       # same credential twice


@pytest.mark.parametrize("kw", [{"flags": 0x41}, {"flags": 0x05}, {"rp": "evil.example"}, {"origin": "https://evil.example"}, {"typ": "webauthn.get"}])
def test_bad_registrations_are_refused(env, kw):
    app, c, secret = start(env)
    a, opts, r = reg(c, secret, **kw)                                    # UV missing / not attested / wrong rp / origin / type
    assert r.status_code == 400 and c.get("/api/auth/passkeys").json() == []


def test_challenge_is_single_use_and_expires(env):
    app, c, secret = start(env)
    a = Authenticator()
    opts = c.post("/api/auth/passkeys/options", json={"totp": fresh_totp(secret)}).json()
    body = {**a.create(opts["challenge"]), "name": "x"}
    bad = {**Authenticator().create(opts["challenge"], rp="evil.example"), "name": "x"}
    assert c.post("/api/auth/passkeys/register", json=bad).status_code == 400            # fails verification...
    assert c.post("/api/auth/passkeys/register", json=body).status_code == 400          # ...and still burns the challenge: no second guess
    opts = c.post("/api/auth/passkeys/options", json={"totp": fresh_totp(secret)}).json()
    app.state.db.execute("UPDATE webauthn_challenges SET ts=ts-1000")
    assert c.post("/api/auth/passkeys/register", json={**a.create(opts["challenge"]), "name": "x"}).status_code == 400


# ---------- lock / unlock
def test_lock_blocks_api_until_unlocked_with_face_id(env):
    app, c, secret = start(env)
    a, _, r = reg(c, secret)
    assert c.post("/api/auth/lock").json() == {"locked": True}
    assert c.get("/api/tasks").status_code == 423 and c.post("/api/tasks", json={"title": "x"}).status_code == 423
    me = c.get("/api/auth/me").json()
    assert me["locked"] is True and me["passkeys"] == 1 and me["csrf"]
    assert c.get("/api/health").status_code == 200
    opts = c.get("/api/auth/unlock/options").json()
    assert opts["rpId"] == HOST and opts["userVerification"] == "required" and opts["allowCredentials"][0]["id"] == WA.b64u(a.cred_id)
    assert c.post("/api/auth/unlock", json=a.get(opts["challenge"])).status_code == 200
    assert c.get("/api/tasks").status_code == 200 and c.get("/api/auth/me").json()["locked"] is False
    assert app.state.db.execute("SELECT sign_count FROM passkeys").fetchone()[0] == 1


@pytest.mark.parametrize("kw", [{"flags": 0x01}, {"rp": "evil.example"}, {"origin": "https://evil.example"}, {"typ": "webauthn.create"}])
def test_bad_assertions_do_not_unlock(env, kw):
    app, c, secret = start(env)
    a, _, _ = reg(c, secret)
    c.post("/api/auth/lock")
    opts = c.get("/api/auth/unlock/options").json()
    a.count = 5
    assert c.post("/api/auth/unlock", json=a.get(opts["challenge"], **kw)).status_code == 400     # no UV / wrong rp / origin / type / counter went back
    assert c.get("/api/tasks").status_code == 423


def test_assertion_signed_by_another_key_or_unknown_credential_fails(env):
    app, c, secret = start(env)
    a, _, _ = reg(c, secret)
    c.post("/api/auth/lock")
    opts = c.get("/api/auth/unlock/options").json()
    assert c.post("/api/auth/unlock", json=a.get(opts["challenge"], key=ec.generate_private_key(ec.SECP256R1()))).status_code == 400
    opts = c.get("/api/auth/unlock/options").json()
    other = Authenticator()
    assert c.post("/api/auth/unlock", json=other.get(opts["challenge"])).status_code == 400
    assert c.get("/api/tasks").status_code == 423


def test_unlock_challenge_is_single_use_and_bound_to_the_session(env):
    app, c, secret = start(env)
    a, _, _ = reg(c, secret)
    c.post("/api/auth/lock")
    opts = c.get("/api/auth/unlock/options").json()
    good = a.get(opts["challenge"])
    assert c.post("/api/auth/unlock", json=good).status_code == 200
    c.post("/api/auth/lock")
    assert c.post("/api/auth/unlock", json=good).status_code == 400                # replay of the same assertion/challenge
    # a challenge issued to ANOTHER session cannot be used here
    opts2 = c.get("/api/auth/unlock/options").json()
    app.state.db.execute("UPDATE webauthn_challenges SET session_id=999")
    assert c.post("/api/auth/unlock", json=a.get(opts2["challenge"])).status_code == 400


def test_no_passkey_means_no_unlock_options(env):
    app, c, secret = start(env)
    assert c.get("/api/auth/unlock/options").status_code == 409


# ---------- auto-lock settings
def test_autolock_locks_idle_sessions_with_a_passkey_and_ends_sessions_without(env):
    app, c, secret = start(env)
    app.state.settings.apply({"security.autolock_min": 5}, totp_ok=True)
    assert c.get("/api/tasks").status_code == 200
    app.state.db.execute("UPDATE sessions SET last_active=?", (time.time() - 400,))
    assert c.get("/api/tasks").status_code == 401                                   # no passkey registered: session ended, log in again
    c.cookies.clear()
    c.headers.update({"X-CSRF": login(c, secret, code=fresh_totp(secret)).json()["csrf"]})
    reg(c, secret)
    app.state.db.execute("UPDATE sessions SET last_active=?", (time.time() - 400,))
    assert c.get("/api/tasks").status_code == 423                                   # with a passkey: locked instead
    app.state.settings.apply({"security.autolock_min": 0}, totp_ok=True)


def test_require_unlock_on_open_locks_after_seconds(env):
    app, c, secret = start(env)
    reg(c, secret)
    app.state.settings.apply({"security.require_unlock_on_open": True}, totp_ok=True)
    assert c.get("/api/tasks").status_code == 200
    app.state.db.execute("UPDATE sessions SET last_active=?", (time.time() - 60,))
    assert c.get("/api/tasks").status_code == 423


def test_delete_passkey_needs_totp(env):
    app, c, secret = start(env)
    reg(c, secret)
    pid = c.get("/api/auth/passkeys").json()[0]["id"]
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    assert c.request("DELETE", f"/api/auth/passkeys/{pid}", json={}).status_code == 403
    assert c.request("DELETE", f"/api/auth/passkeys/{pid}", json={"totp": fresh_totp(secret)}).status_code == 200
    assert c.get("/api/auth/passkeys").json() == []


def test_sign_counter_must_increase(env):
    app, c, secret = start(env)
    a, _, _ = reg(c, secret)
    for n in (1, 2):
        c.post("/api/auth/lock")
        assert c.post("/api/auth/unlock", json=a.get(c.get("/api/auth/unlock/options").json()["challenge"], count=n)).status_code == 200
    c.post("/api/auth/lock")
    assert c.post("/api/auth/unlock", json=a.get(c.get("/api/auth/unlock/options").json()["challenge"], count=2)).status_code == 400   # not increased: cloned credential
    assert c.post("/api/auth/unlock", json=a.get(c.get("/api/auth/unlock/options").json()["challenge"], count=1)).status_code == 400   # went backwards
    assert c.get("/api/tasks").status_code == 423
