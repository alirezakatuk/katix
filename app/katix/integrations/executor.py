"""Client for the host-side executor (unix socket, HMAC-authenticated requests, blocking: local and fast)."""
from katix.i18n import tr
import hashlib
import hmac
import json
import os
import socket
import time
import uuid


class ExecError(Exception):
    def __init__(self, code, message=""):
        super().__init__(code)
        self.code, self.message = code, message


def _canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign(key, ts, nonce, op, args):
    return hmac.new(key, f"{ts}|{nonce}|{op}|{_canon(args)}".encode(), hashlib.sha256).hexdigest()


def attest(key, approval_id, params_hash):
    return hmac.new(key, f"approve|{approval_id}|{params_hash}".encode(), hashlib.sha256).hexdigest()


class ExecutorClient:
    def __init__(self, sock_path, key_path, timeout=700):
        self.sock_path, self.key_path, self.timeout = sock_path, key_path, timeout

    def _key(self):
        import base64
        try:
            return base64.b64decode(open(self.key_path, "rb").read().strip())
        except OSError:
            raise ExecError("unavailable", tr("اجراکننده سرور در دسترس نیست."))

    def call(self, op, **args):
        key = self._key()
        ts, nonce = time.time(), uuid.uuid4().hex
        req = {"op": op, "args": args, "ts": ts, "nonce": nonce, "mac": sign(key, ts, nonce, op, args)}
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(self.timeout)
        try:
            s.connect(self.sock_path)
            s.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode())
            line = s.makefile("rb").readline(4_000_000)
        except (OSError, socket.timeout):
            raise ExecError("unavailable", tr("اجراکننده سرور در دسترس نیست."))
        finally:
            s.close()
        try:
            res = json.loads(line)
        except ValueError:
            raise ExecError("unavailable", tr("پاسخ نامعتبر از اجراکننده."))
        if not res.get("ok"):
            raise ExecError(res.get("error", "error"), tr(res.get("message", "")))
        return res["data"]

    def attestation(self, approval_id, params_hash):
        return attest(self._key(), approval_id, params_hash)
