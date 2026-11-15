import json, os, time
import http_ece
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from katix.push import webpush as W


def ua_keypair():
    priv = W.generate_vapid_private()
    return priv, W.public_key_b64u(priv), W.b64u(os.urandom(16))


def test_encryption_is_decryptable_by_an_independent_implementation():
    """http_ece is an independent aes128gcm (RFC 8188/8291) implementation: it must decrypt what we encrypt."""
    priv, pub, auth = ua_keypair()
    msg = json.dumps({"title": "سلام", "body": "یک پیام آزمایشی ✓", "tag": "t"}, ensure_ascii=False).encode()
    body = W.encrypt(msg, pub, auth)
    ua_key = W._load_private(priv)
    out = http_ece.decrypt(body, private_key=ua_key, auth_secret=W.unb64u(auth), version="aes128gcm")
    assert out == msg


def test_we_can_decrypt_what_the_independent_implementation_encrypts():
    priv, pub, auth = ua_keypair()
    as_key = ec.generate_private_key(ec.SECP256R1())
    body = http_ece.encrypt(b"hello from http_ece", private_key=as_key, dh=W.unb64u(pub), auth_secret=W.unb64u(auth), version="aes128gcm")
    assert W.decrypt(body, priv, auth) == b"hello from http_ece"


def test_record_header_layout_and_random_salt():
    priv, pub, auth = ua_keypair()
    a, b = W.encrypt(b"x", pub, auth), W.encrypt(b"x", pub, auth)
    assert a[:16] != b[:16] and a != b                                    # fresh salt + ephemeral key each message
    assert int.from_bytes(a[16:20], "big") == 4096 and a[20] == 65 and a[21] == 4


def test_payload_size_limit_and_bad_subscription():
    priv, pub, auth = ua_keypair()
    W.encrypt(b"a" * W.MAX_PLAINTEXT, pub, auth)
    with pytest.raises(W.PushError):
        W.encrypt(b"a" * (W.MAX_PLAINTEXT + 1), pub, auth)
    with pytest.raises(W.PushError):
        W.encrypt(b"x", "AAAA", auth)
    with pytest.raises(W.PushError):
        W.encrypt(b"x", pub, "short")


def test_vapid_jwt_structure_signature_and_expiry():
    priv = W.generate_vapid_private()
    h = W.vapid_headers("https://fcm.googleapis.com/fcm/send/abc", priv, "https://katix.example.com", ttl_s=3600)
    claims = W.verify_vapid(h)
    assert claims["aud"] == "https://fcm.googleapis.com" and claims["sub"] == "https://katix.example.com" and claims["exp"] > time.time()
    assert h.split("k=")[1] == W.public_key_b64u(priv)
    with pytest.raises(Exception):
        W.verify_vapid(h.replace("t=", "t=x"))                            # tampered
    old = W.vapid_headers("https://fcm.googleapis.com/x", priv, "https://a.example", ttl_s=-10)
    with pytest.raises(W.PushError):
        W.verify_vapid(old)
    other = W.vapid_headers("https://fcm.googleapis.com/x", W.generate_vapid_private(), "https://a.example")
    forged = h.split("t=")[0] + "t=" + other.split("t=")[1].split(",")[0] + ",k=" + h.split("k=")[1]
    with pytest.raises(Exception):
        W.verify_vapid(forged)                                            # signature by a different key


@pytest.mark.parametrize("url,ok", [
    ("https://fcm.googleapis.com/fcm/send/xyz", True), ("https://updates.push.services.mozilla.com/wpush/v2/abc", True), ("https://web.push.apple.com/Qx", True),
    ("https://wns2-par02p.notify.windows.com/w/?token=1", True), ("http://fcm.googleapis.com/x", False), ("https://evil.example.com/fcm.googleapis.com", False),
    ("https://fcm.googleapis.com.evil.com/x", False), ("https://169.254.169.254/", False), ("https://fcm.googleapis.com:8443/x", False), ("ftp://fcm.googleapis.com/x", False), ("", False)])
def test_endpoint_allow_list(url, ok):
    assert W.endpoint_allowed(url) is ok


def test_build_request_headers_and_refusal():
    priv, pub, auth = ua_keypair()
    vp = W.generate_vapid_private()
    h, body = W.build_request("https://fcm.googleapis.com/fcm/send/z", b"hi", pub, auth, vp, "https://a.example", ttl=600, urgency="high", topic="alert:disk/1")
    assert h["TTL"] == "600" and h["Urgency"] == "high" and h["Content-Encoding"] == "aes128gcm" and h["Topic"] == "alertdisk1" and len(h["Topic"]) <= 32
    assert W.decrypt(body, priv, auth) == b"hi"
    with pytest.raises(W.PushError) as e:
        W.build_request("https://evil.example.com/x", b"hi", pub, auth, vp, "https://a.example", ttl=1)
    assert e.value.code == "host_not_allowed"
