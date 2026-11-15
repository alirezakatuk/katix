"""Client for the host-side Manager service (REQ-004). Same channel style as the executor; its own key. The web app holds NO authority of its
own: every mutating call carries a step-up session id that only the manager service can issue (after verifying a TOTP with its own secret)."""
from katix.i18n import tr
import base64
import json
import socket
import time
import uuid

from .executor import sign


class ManagerError(Exception):
    def __init__(self, code, message=""):
        super().__init__(code)
        self.code, self.message = code, message


class ManagerClient:
    def __init__(self, sock_path, key_path, timeout=30):
        self.sock_path, self.key_path, self.timeout = sock_path, key_path, timeout

    def available(self):
        import os
        return os.path.exists(self.key_path) and os.path.exists(self.sock_path)

    def call(self, op, **args):
        try:
            key = base64.b64decode(open(self.key_path, "rb").read().strip())
        except OSError:
            raise ManagerError("unavailable", tr("سرویس مدیر در دسترس نیست."))
        ts, nonce = time.time(), uuid.uuid4().hex
        req = {"op": op, "args": args, "ts": ts, "nonce": nonce, "mac": sign(key, ts, nonce, op, args)}
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(self.timeout)
        try:
            s.connect(self.sock_path)
            s.sendall((json.dumps(req, ensure_ascii=False) + "\n").encode())
            line = s.makefile("rb").readline(8_000_000)
        except (OSError, socket.timeout):
            raise ManagerError("unavailable", tr("سرویس مدیر در دسترس نیست."))
        finally:
            s.close()
        try:
            res = json.loads(line)
        except ValueError:
            raise ManagerError("unavailable", tr("پاسخ نامعتبر از سرویس مدیر."))
        if not res.get("ok"):
            raise ManagerError(res.get("error", "error"), tr(res.get("message", "")))
        return res["result"]
