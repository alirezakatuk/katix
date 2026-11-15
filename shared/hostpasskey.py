"""Passkey (Face ID) verification INSIDE the host services (executor, manager). The web app only relays: each service keeps the public key(s) itself, issues its own random
challenge bound to the exact thing being approved (approval id + params hash / job request / policy change hash) and verifies the WebAuthn assertion itself
(origin, rpId hash, user verification, ES256 signature, challenge, sign counter). Uses the host's `cryptography` (3.4.8 is enough) via app/katix/core/webauthn.py."""
import hashlib
import json
import os
import secrets
import sys
import time
from urllib.parse import urlparse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app", "katix", "core"))
import webauthn as WA  # noqa: E402  (pure functions: CBOR, registration/assertion verification)

CHALLENGE_TTL = 120


class PasskeyError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(code)
        self.code, self.msg = code, msg


def bind_hash(*parts):
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()


class HostPasskeys:
    def __init__(self, state_dir, public_url=None, clock=time.time):
        self.path = os.path.join(state_dir, "passkeys.json")
        self.clock = clock
        url = public_url or os.environ.get("KATIX_PUBLIC_URL", "")
        u = urlparse(url)
        self.rp_id = u.hostname if u.scheme == "https" else None            # passkeys only work on the real https origin
        self.origin = f"{u.scheme}://{u.netloc}" if self.rp_id else None
        self.challenges = {}
        try:
            self.keys = json.load(open(self.path))
        except (OSError, ValueError):
            self.keys = []

    def _save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.keys, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def status(self):
        return {"count": len(self.keys), "rp_id": self.rp_id, "keys": [{"id": k["id"], "name": k["name"], "created": k["created"], "last_used": k.get("last_used")} for k in self.keys]}

    def _sweep(self):
        now = self.clock()
        self.challenges = {c: v for c, v in self.challenges.items() if v["exp"] > now}

    def challenge(self, purpose, bind):
        """Random single-use challenge bound to `purpose` and `bind` (what the owner is approving)."""
        if not self.rp_id:
            raise PasskeyError("no_origin", "service has no https public origin configured (KATIX_PUBLIC_URL)")
        self._sweep()
        ch = WA.b64u(secrets.token_bytes(32))
        self.challenges[ch] = {"purpose": purpose, "bind": bind, "exp": self.clock() + CHALLENGE_TTL}
        return {"challenge": ch, "rpId": self.rp_id, "timeout": 60000, "userVerification": "required",
                "allowCredentials": [{"type": "public-key", "id": k["id"]} for k in self.keys]}

    def _take(self, ch, purpose, bind):
        self._sweep()
        row = self.challenges.pop(ch, None)                           # single use, even on failure
        if not row or row["purpose"] != purpose or row["bind"] != bind:
            raise PasskeyError("bad_challenge", "challenge unknown, expired or issued for a different action")

    def verify(self, assertion, purpose, bind):
        """Returns the credential id. Raises PasskeyError on ANY problem."""
        if not self.keys:
            raise PasskeyError("no_passkey")
        try:
            cd = WA.unb64u(assertion["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            self._take(ch, purpose, bind)
            k = next((k for k in self.keys if k["id"] == assertion.get("id")), None)
            if k is None:
                raise PasskeyError("unknown_credential")
            count = WA.verify_assertion(WA.unb64u(assertion["authenticatorData"]), cd, WA.unb64u(assertion["signature"]), ch, self.origin, self.rp_id,
                                        WA.unb64u(k["x"]), WA.unb64u(k["y"]), k.get("count", 0))
        except PasskeyError:
            raise
        except (WA.WebAuthnError, KeyError, ValueError, TypeError):
            raise PasskeyError("bad_assertion")
        k["count"], k["last_used"] = count, self.clock()
        self._save()
        return k["id"]

    def import_key(self, cred_id, x_b64u, y_b64u, name, assertion, bind):
        """Enrol an EXISTING credential's public key. Proof of possession: an assertion by that very key over a fresh challenge bound to `bind`.
        The caller (service) has already verified its own TOTP code."""
        if not self.rp_id:
            raise PasskeyError("no_origin")
        try:
            x, y = WA.unb64u(x_b64u), WA.unb64u(y_b64u)
            cd = WA.unb64u(assertion["clientDataJSON"])
            ch = json.loads(cd).get("challenge", "")
            self._take(ch, "import", bind)
            if assertion.get("id") != cred_id:
                raise PasskeyError("unknown_credential")
            count = WA.verify_assertion(WA.unb64u(assertion["authenticatorData"]), cd, WA.unb64u(assertion["signature"]), ch, self.origin, self.rp_id, x, y, 0)
        except PasskeyError:
            raise
        except (WA.WebAuthnError, KeyError, ValueError, TypeError):
            raise PasskeyError("bad_assertion")
        if any(k["id"] == cred_id for k in self.keys):
            raise PasskeyError("exists")
        self.keys.append({"id": cred_id, "x": x_b64u, "y": y_b64u, "count": count, "name": str(name or "Face ID")[:60], "created": self.clock()})
        self._save()

    def remove(self, cred_id):
        n = len(self.keys)
        self.keys = [k for k in self.keys if k["id"] != cred_id]
        self._save()
        return len(self.keys) < n
