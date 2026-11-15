"""Minimal WebAuthn (passkey / Face ID) verification: ES256 platform credentials, attestation "none".
Used for QUICK UNLOCK of an existing session (and later for Manager step-up). Only what is needed, written against the spec:
CBOR decoding of attestationObject/COSE key, rpIdHash/origin/challenge/flags checks, ES256 signature over authData || SHA-256(clientDataJSON)."""
import base64
import hashlib
import json
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec


class WebAuthnError(Exception):
    pass


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------------------------------------------------------------- CBOR (decoder for the subset used by WebAuthn)
def cbor_decode(data: bytes, off: int = 0, depth: int = 0):
    if depth > 8 or off >= len(data):
        raise WebAuthnError("cbor")
    ib = data[off]
    major, ai = ib >> 5, ib & 31
    off += 1
    if major == 7:
        if ai in (20, 21, 22):
            return {20: False, 21: True, 22: None}[ai], off
        raise WebAuthnError("cbor unsupported")
    if ai < 24:
        val = ai
    elif ai in (24, 25, 26, 27):
        n = {24: 1, 25: 2, 26: 4, 27: 8}[ai]
        if off + n > len(data):
            raise WebAuthnError("cbor")
        val = int.from_bytes(data[off:off + n], "big")
        off += n
    else:
        if major == 7 and ai in (20, 21, 22):
            return {20: False, 21: True, 22: None}[ai], off
        raise WebAuthnError("cbor unsupported")
    if major == 0:
        return val, off
    if major == 1:
        return -1 - val, off
    if major in (2, 3):
        if off + val > len(data):
            raise WebAuthnError("cbor")
        raw = data[off:off + val]
        return (raw if major == 2 else raw.decode()), off + val
    if major == 4:
        out = []
        for _ in range(val):
            v, off = cbor_decode(data, off, depth + 1)
            out.append(v)
        return out, off
    if major == 5:
        out = {}
        for _ in range(val):
            k, off = cbor_decode(data, off, depth + 1)
            v, off = cbor_decode(data, off, depth + 1)
            out[k] = v
        return out, off
    raise WebAuthnError("cbor unsupported")


# ---------------------------------------------------------------- verification
def _client_data(raw: bytes, typ: str, challenge_b64u: str, origin: str) -> bytes:
    try:
        cd = json.loads(raw)
    except ValueError:
        raise WebAuthnError("clientDataJSON")
    if cd.get("type") != typ or cd.get("challenge") != challenge_b64u or cd.get("origin") != origin or cd.get("crossOrigin"):
        raise WebAuthnError("client data mismatch")
    return hashlib.sha256(raw).digest()


def _check_auth_data(ad: bytes, rp_id: str, need_uv: bool):
    if len(ad) < 37 or ad[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise WebAuthnError("rpIdHash")
    flags = ad[32]
    if not flags & 0x01 or (need_uv and not flags & 0x04):
        raise WebAuthnError("user presence/verification")
    return flags, struct.unpack(">I", ad[33:37])[0]


def verify_registration(attestation_object: bytes, client_data_json: bytes, challenge: str, origin: str, rp_id: str):
    _client_data(client_data_json, "webauthn.create", challenge, origin)
    att, _ = cbor_decode(attestation_object)
    if not isinstance(att, dict) or not isinstance(att.get("authData"), bytes):
        raise WebAuthnError("attestationObject")
    ad = att["authData"]
    flags, count = _check_auth_data(ad, rp_id, need_uv=True)
    if not flags & 0x40 or len(ad) < 55:
        raise WebAuthnError("no attested credential data")
    cl = struct.unpack(">H", ad[53:55])[0]
    cred_id = ad[55:55 + cl]
    key, _ = cbor_decode(ad, 55 + cl)
    if key.get(1) != 2 or key.get(3) != -7 or key.get(-1) != 1 or not isinstance(key.get(-2), bytes) or not isinstance(key.get(-3), bytes):
        raise WebAuthnError("unsupported key (need ES256 / P-256)")
    x, y = key[-2], key[-3]
    try:
        ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
    except ValueError:
        raise WebAuthnError("bad public key")
    return cred_id, x, y, count


def verify_assertion(auth_data: bytes, client_data_json: bytes, signature: bytes, challenge: str, origin: str, rp_id: str, x: bytes, y: bytes, stored_count: int):
    h = _client_data(client_data_json, "webauthn.get", challenge, origin)
    _, count = _check_auth_data(auth_data, rp_id, need_uv=True)
    pub = ec.EllipticCurvePublicNumbers(int.from_bytes(x, "big"), int.from_bytes(y, "big"), ec.SECP256R1()).public_key()
    try:
        pub.verify(signature, auth_data + h, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise WebAuthnError("signature")
    if (count or stored_count) and count <= stored_count:
        raise WebAuthnError("sign counter did not increase (cloned authenticator?)")
    return count
