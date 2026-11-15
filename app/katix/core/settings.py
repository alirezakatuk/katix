"""Settings service: DB value wins, else bootstrap env, else registry default. Typed, validated, audited, reversible."""
from katix.i18n import tr
from ..i18n import LETTER
import base64
import json
import os
import threading

from . import registry as R
from .crypto import Box, load_key, passphrase_box
from .db import audit, utcnow


class Forbidden(Exception):
    """Change needs a fresh TOTP (or is not allowed here)."""


class Settings:
    def __init__(self, con, data_dir):
        self.con = con
        self.box = Box(load_key(data_dir))
        self.listeners = []   # (prefix, fn(keys))
        self.policy_source = None   # callable -> executor policy dict (or None when the executor is unreachable)
        self._lock = threading.Lock()

    # ---- reading
    def _raw(self, key):
        r = self.con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return r[0] if r else None

    def source(self, key):
        d = R.BY_KEY[key]
        if R.BY_KEY[key].store == "executor":
            return "executor"
        if self._raw(key) is not None:
            return "db"
        if d.env and os.environ.get(d.env):
            return "env"
        return "default"

    def get(self, key):
        """Unregistered keys raise KeyError on purpose: every knob must be in the registry."""
        d = R.BY_KEY[key]
        if d.store == "executor":
            pol = self.policy_source() if self.policy_source else None
            if pol is None:
                return self.default_of(d)
            pk, _, back = R.EXEC_MAP[key]
            return back(pol.get(pk))
        raw = self._raw(key)
        if raw is not None:
            if d.type == "secret":
                return self.box.dec(raw) or ""
            try:
                return json.loads(raw)
            except ValueError:
                return self.default_of(d)
        if d.env and os.environ.get(d.env):
            try:
                return R.validate(d, os.environ[d.env] if d.type != "int" else int(os.environ[d.env]))
            except (R.Invalid, ValueError):
                return self.default_of(d)
        return self.default_of(d)

    @staticmethod
    def default_of(d):
        """The registry default; a Persian text default (message templates, questions) follows the UI language."""
        v = d.default
        return tr(v) if isinstance(v, str) and LETTER.search(v) else json.loads(json.dumps(v))

    def is_set(self, key):
        return bool(self.get(key))

    def secret_status(self, key):
        v = self.get(key)
        return {"set": bool(v), "last4": v[-4:] if len(v) >= 8 else ("•" * 4 if v else ""), "source": self.source(key)}

    def public_value(self, d):
        if d.type == "secret":
            return self.secret_status(d.key)
        return self.get(d.key)

    def schema(self):
        out = []
        for d in R.SETTINGS:
            out.append({"key": d.key, "type": d.type, "group": d.group, "label": tr(d.label), "help": tr(d.help, **{k: tr(v) for k, v in d.args.items()}) if d.help else "", "sens": d.sens,
                        "choices": d.choices, "min": d.min, "max": d.max, "default": None if d.type == "secret" else self.default_of(d),
                        "value": self.public_value(d), "source": self.source(d.key), "wizard": d.wizard,
                        "changed": (self.get(d.key) != self.default_of(d)) if d.store == "executor" else (self._raw(d.key) is not None and (d.type == "secret" or self.get(d.key) != self.default_of(d))),
                        "store": d.store,
                        "live": d.live})
        return {"groups": [{"id": g, "title": tr(t)} for g, t in R.GROUPS], "settings": out}

    # ---- writing
    def max_sens(self, keys):
        order = {R.NORMAL: 0, R.SENSITIVE: 1, R.CRITICAL: 2}
        return max((R.BY_KEY[k].sens for k in keys), key=lambda s: order[s], default=R.NORMAL)

    def _write(self, key, val, actor):
        d = R.BY_KEY[key]
        old_raw = self._raw(key)
        if d.type == "secret":
            new_raw, old_h, new_h = (self.box.enc(val) if val else None), "(secret)", "(secret)" if val else None
        else:
            new_raw = json.dumps(val, ensure_ascii=False)
            old_h, new_h = old_raw, new_raw
        if new_raw is None:
            self.con.execute("DELETE FROM settings WHERE key=?", (key,))
        else:
            self.con.execute("INSERT INTO settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, new_raw))
        self.con.execute("INSERT INTO settings_history(ts,key,old_value,new_value,actor) VALUES (?,?,?,?,?)",
                         (utcnow(), key, old_h, new_h, actor))
        audit(self.con, actor, "setting_changed", {"key": key, **({} if d.type == "secret" else {"new": new_raw[:200]})})

    def validate_changes(self, changes: dict):
        out = {}
        for k, v in changes.items():
            if k not in R.BY_KEY:
                raise R.Invalid(tr("تنظیم ناشناخته: {k}", k=k))
            d = R.BY_KEY[k]
            if d.store != "db":
                raise Forbidden(tr("این تنظیم فقط از مسیر اجراکننده سرور تغییر می‌کند."))
            out[k] = R.validate(d, v)
        return out

    def apply(self, changes: dict, actor="owner", totp_ok=False):
        """Validate all, check gating, write atomically, notify listeners. `totp_ok` = caller verified a fresh TOTP."""
        clean = self.validate_changes(changes)
        if self.max_sens(clean) != R.NORMAL and not totp_ok:
            raise Forbidden(tr("برای این تغییر کد دو مرحله‌ای لازم است."))
        with self._lock, self.con.lock:   # one transaction, no other thread's statements interleaved
            self.con.execute("BEGIN")
            try:
                for k, v in clean.items():
                    self._write(k, v, actor)
                self.con.execute("COMMIT")
            except Exception:
                self.con.execute("ROLLBACK")
                raise
        self._notify(list(clean))
        return clean

    def reset(self, key, actor="owner", totp_ok=False):
        d = R.BY_KEY[key]
        if d.sens != R.NORMAL and not totp_ok:
            raise Forbidden(tr("برای این تغییر کد دو مرحله‌ای لازم است."))
        if self._raw(key) is not None:
            if d.type == "secret":
                self._write(key, "", actor)
            else:
                self._reset_plain(key, actor)
            self._notify([key])

    def _reset_plain(self, key, actor):
        old = self._raw(key)
        self.con.execute("DELETE FROM settings WHERE key=?", (key,))
        self.con.execute("INSERT INTO settings_history(ts,key,old_value,new_value,actor) VALUES (?,?,?,NULL,?)", (utcnow(), key, old, actor))
        audit(self.con, actor, "setting_reset", {"key": key})

    def history(self, key=None, limit=100):
        q, p = "SELECT * FROM settings_history", ()
        if key:
            q, p = q + " WHERE key=?", (key,)
        return [dict(r) for r in self.con.execute(q + " ORDER BY id DESC LIMIT ?", (*p, limit))]

    def revert(self, hid, totp_ok=False):
        h = self.con.execute("SELECT * FROM settings_history WHERE id=?", (hid,)).fetchone()
        if not h:
            raise KeyError("history")
        d = R.BY_KEY.get(h["key"])
        if not d or d.type == "secret":
            raise R.Invalid(tr("بازگردانی این تنظیم ممکن نیست."))
        if d.sens != R.NORMAL and not totp_ok:
            raise Forbidden(tr("برای این تغییر کد دو مرحله‌ای لازم است."))
        with self._lock:
            if h["old_value"] is None:
                self._reset_plain(h["key"], "revert")
            else:
                self._write(h["key"], R.validate(d, json.loads(h["old_value"])), "revert")
        self.con.execute("UPDATE settings_history SET reverted=1 WHERE id=?", (hid,))
        self._notify([h["key"]])

    # ---- export / import
    def export(self, include_secrets=False, passphrase=None):
        data = {}
        for d in R.SETTINGS:
            if self._raw(d.key) is None:
                continue
            if d.type == "secret":
                if include_secrets:
                    data[d.key] = self.get(d.key)
                continue
            data[d.key] = self.get(d.key)
        doc = {"katix_config": 1, "settings": data}
        if include_secrets:
            if not passphrase or len(passphrase) < 8:
                raise R.Invalid(tr("برای خروجی همراه با رمزها، یک گذرواژه حداقل ۸ نویسه لازم است."))
            salt = os.urandom(16)
            blob = passphrase_box(passphrase, salt).enc(json.dumps(doc))
            return {"katix_config": 1, "encrypted": True, "salt": base64.b64encode(salt).decode(), "blob": blob}
        return doc

    def import_(self, doc, passphrase=None, totp_ok=False):
        if doc.get("encrypted"):
            if not passphrase:
                raise R.Invalid(tr("گذرواژه فایل لازم است."))
            txt = passphrase_box(passphrase, base64.b64decode(doc["salt"])).dec(doc["blob"])
            if txt is None:
                raise R.Invalid(tr("گذرواژه یا فایل نادرست است."))
            doc = json.loads(txt)
        if doc.get("katix_config") != 1 or not isinstance(doc.get("settings"), dict):
            raise R.Invalid(tr("فایل پیکربندی معتبر نیست."))
        return self.apply(doc["settings"], actor="import", totp_ok=totp_ok)

    # ---- change listeners (live apply)
    def subscribe(self, prefixes, fn):
        self.listeners.append((tuple(prefixes), fn))

    def _notify(self, keys):
        for prefixes, fn in self.listeners:
            hit = [k for k in keys if k.startswith(prefixes)]
            if hit:
                try:
                    fn(hit)
                except Exception:
                    pass


CURRENT = None  # the process-wide Settings instance (one app per process; tests replace it per app)


def current() -> "Settings":
    return CURRENT


def set_current(s):
    global CURRENT
    CURRENT = s
