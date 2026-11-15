"""Shared fresh-TOTP helper for e2e files: waits for an unused 30 s step per secret (app login / executor)."""
import os, time
import pyotp

_last = {"a": int(time.time()) // 30, "x": 0, "m": 0}
_sec = {"a": os.environ.get("E2E_TOTP"), "x": os.environ.get("E2E_EXEC_TOTP"), "m": os.environ.get("E2E_MGR_TOTP")}


def code(which="a"):
    step = int(time.time()) // 30
    while step <= _last[which] + 1:
        time.sleep(1)
        step = int(time.time()) // 30
    _last[which] = step
    return pyotp.TOTP(_sec[which]).now()
