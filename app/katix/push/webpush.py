"""Web Push primitives: VAPID (RFC 8292) JWTs and message encryption (RFC 8291, aes128gcm / RFC 8188).
Only the `cryptography` library is used. Hosts are allow-listed: a forged subscription cannot make the server call arbitrary URLs."""
import base64
import json
import os
import struct
import time
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# FCM (Chrome/Android/Edge), Mozilla autopush, Apple (Safari/iOS PWA), Windows WNS
ALLOWED_SUFFIXES = ("fcm.googleapis.com", "push.services.mozilla.com", "web.push.apple.com", "push.apple.com", "notify.windows.com")
MAX_PLAINTEXT = 3993  # 4096-byte record minus header (86) and padding delimiter, RFC 8291 §4


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class PushError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(code)
        self.code, self.msg = code, msg


def endpoint_allowed(endpoint: str) -> bool:
    p = urlparse(endpoint)
    host = (p.hostname or "").lower()
    return p.scheme == "https" and bool(host) and p.port in (None, 443) and any(host == s or host.endswith("." + s) for s in ALLOWED_SUFFIXES)


# ---------------------------------------------------------------- keys
def generate_vapid_private() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return b64u(key.private_numbers().private_value.to_bytes(32, "big"))


def _load_private(priv_b64u: str):
    return ec.derive_private_key(int.from_bytes(unb64u(priv_b64u), "big"), ec.SECP256R1())


def public_key_b64u(priv_b64u: str) -> str:
    pub = _load_private(priv_b64u).public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64u(pub)  # 65 bytes: the applicationServerKey for pushManager.subscribe()


# ---------------------------------------------------------------- VAPID (RFC 8292)
def vapid_headers(endpoint: str, priv_b64u: str, subject: str, ttl_s: int = 12 * 3600, now=None) -> str:
    p = urlparse(endpoint)
    claims = {"aud": f"{p.scheme}://{p.netloc}", "exp": int(now or time.time()) + ttl_s, "sub": subject}
    head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    der = _load_private(priv_b64u).sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    sig = b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
    return f"vapid t={head}.{body}.{sig},k={public_key_b64u(priv_b64u)}"


def verify_vapid(auth_header: str, now=None) -> dict:
    """Verify a `vapid t=...,k=...` header (used by tests / a fake push service). Returns the claims."""
    parts = dict(p.split("=", 1) for p in auth_header.split(" ", 1)[1].split(","))
    t, k = parts["t"], parts["k"]
    head, body, sig = t.split(".")
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64u(k))
    raw = unb64u(sig)
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))
    claims = json.loads(unb64u(body))
    if claims["exp"] < (now or time.time()):
        raise PushError("expired")
    if json.loads(unb64u(head)) != {"typ": "JWT", "alg": "ES256"}:
        raise PushError("bad_header")
    return claims


# ---------------------------------------------------------------- message encryption (RFC 8291, aes128gcm)
def encrypt(plaintext: bytes, ua_public_b64u: str, auth_secret_b64u: str, *, as_private=None, salt: bytes | None = None, record_size: int = 4096) -> bytes:
    if len(plaintext) > MAX_PLAINTEXT:
        raise PushError("too_large", "payload exceeds one 4096-byte record")
    try:
        ua_public = unb64u(ua_public_b64u)
        auth_secret = unb64u(auth_secret_b64u)
    except Exception:
        raise PushError("bad_subscription")
    if len(ua_public) != 65 or ua_public[0] != 4 or len(auth_secret) != 16:
        raise PushError("bad_subscription")
    as_key = as_private or ec.generate_private_key(ec.SECP256R1())
    as_public = as_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = as_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public))
    ikm = HKDF(hashes.SHA256(), 32, auth_secret, b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    salt = salt or os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)      # 0x02 = last-record padding delimiter
    return salt + struct.pack(">I", record_size) + bytes([len(as_public)]) + as_public + ciphertext


def decrypt(body: bytes, ua_private_b64u: str, auth_secret_b64u: str) -> bytes:
    """Receiver side (user agent): used by tests and by the fake push service."""
    salt, rs, idlen = body[:16], struct.unpack(">I", body[16:20])[0], body[20]
    as_public, ct = body[21:21 + idlen], body[21 + idlen:]
    ua_key = _load_private(ua_private_b64u)
    ua_public = ua_key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = ua_key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = HKDF(hashes.SHA256(), 32, unb64u(auth_secret_b64u), b"WebPush: info\x00" + ua_public + as_public).derive(shared)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    pt = AESGCM(cek).decrypt(nonce, ct, None)
    return pt.rstrip(b"\x00")[:-1] if pt.endswith(b"\x02") or b"\x02" in pt else pt


def build_request(endpoint: str, plaintext: bytes, sub_p256dh: str, sub_auth: str, vapid_priv: str, subject: str, *, ttl: int, urgency: str = "normal", topic: str | None = None):
    """Returns (headers, body) for the POST to the push service."""
    if not endpoint_allowed(endpoint):
        raise PushError("host_not_allowed", "push endpoint host is not on the allow-list")
    headers = {"Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(max(0, int(ttl))), "Urgency": urgency,
               "Authorization": vapid_headers(endpoint, vapid_priv, subject)}
    if topic:
        headers["Topic"] = "".join(c for c in topic if c.isalnum() or c in "-_")[:32] or "k"
    return headers, encrypt(plaintext, sub_p256dh, sub_auth)
