#!/usr/bin/env python3
"""Katix executor: the ONLY component that can change anything on the host.

Standard library only (runs on the host's plain Python 3.10). The web app talks to it over a unix socket.
Safety model (docs/DESIGN.md section 5):
  * fixed allow-list of actions; params validated by regex; argv lists only (never a shell);
  * risk level (read / low / risky) is decided HERE, never by the caller;
  * read actions run directly; low/risky are *proposed*, stored here, and run only after approval:
      low   -> app-attested approval (HMAC with the link key), allow-list limits it to Katix's own containers
      risky -> a TOTP code verified by THIS process against a secret the web container never sees
  * approvals are single-use, hash-bound to the params stored here (the caller cannot swap params), and expire;
  * policy (expiry, disabled actions, deploy recipes, own containers) is changed only with the executor TOTP;
  * everything is written to a hash-chained append-only audit log that only this process can write.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import socketserver
import ssl
import struct
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shared"))
try:
    from hostpasskey import HostPasskeys, PasskeyError, bind_hash      # passkeys need the host's `cryptography`; without it only TOTP works
except Exception:                                                    # pragma: no cover
    HostPasskeys = None

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
UNIT_RE = re.compile(r"^[A-Za-z0-9@_.:-]{1,80}\.(service|timer)$")
HOST_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
MAX_OUT = 20000
SECRET_RE = re.compile(r"(?i)((?:token|secret|password|passwd|api[_-]?key|authorization)[\"']?\s*[:=]\s*)[^\s\"',;]+")
RISK_ORDER = {"read": 0, "low": 1, "risky": 2}
DEFAULT_POLICY = {"approval_expiry_s": 600, "disabled_actions": [], "own_containers": ["katix-app-1"],
                  "deploy_recipes": {}, "risk_overrides": {}}


# ---------------------------------------------------------------- TOTP (RFC 6238, stdlib)
_DIG = {**{0x06F0 + i: 48 + i for i in range(10)}, **{0x0660 + i: 48 + i for i in range(10)}}


def norm_code(code):
    """Persian/Arabic-Indic digits -> ASCII, spaces/dashes dropped; never raises (str.isdigit() is True for ۱۲۳ and compare_digest would raise TypeError on non-ASCII)."""
    try:
        return str(code or "").translate(_DIG).translate(dict.fromkeys(map(ord, " \t-_.\u200c\u200e\u200f\u00a0"), None))
    except Exception:
        return ""


def totp_at(secret_b32, t, digits=6, step=30):
    key = base64.b32decode(secret_b32.upper() + "=" * (-len(secret_b32) % 8))
    h = hmac.new(key, struct.pack(">Q", int(t // step)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%0*d" % (digits, (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits)


# ---------------------------------------------------------------- allow-list
def _vname(v):
    if not isinstance(v, str) or not NAME_RE.match(v):
        raise ValueError("bad name")
    return v


def _vunit(v):
    if not isinstance(v, str) or not UNIT_RE.match(v):
        raise ValueError("bad unit")
    return v


def _vhost(v):
    if not isinstance(v, str) or not HOST_RE.match(v):
        raise ValueError("bad host")
    return v


def _vint(lo, hi):
    def f(v):
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise ValueError("bad number")
        return v
    return f


def _argv(*parts):
    return lambda p: [x(p) if callable(x) else x for x in parts]


# name -> spec. `fn` marks python-implemented actions (no subprocess).
ACTIONS = {
    "docker_ps": dict(risk="read", fa="فهرست کانتینرها", params={}, argv=_argv("docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Image}}")),
    "docker_stats": dict(risk="read", fa="مصرف منابع کانتینرها", params={}, argv=_argv("docker", "stats", "--no-stream", "--format", "{{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}")),
    "docker_health": dict(risk="read", fa="سلامت یک کانتینر", params={"container": _vname},
                          argv=_argv("docker", "inspect", "-f", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}", lambda p: p["container"])),
    "docker_logs": dict(risk="read", fa="آخرین خط‌های لاگ کانتینر", params={"container": _vname, "lines": _vint(1, 500)},
                        argv=_argv("docker", "logs", "--tail", lambda p: str(p["lines"]), lambda p: p["container"])),
    "disk_usage": dict(risk="read", fa="فضای دیسک", params={}, argv=_argv("df", "-h", "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay")),
    "mem_usage": dict(risk="read", fa="حافظه", params={}, argv=_argv("free", "-m")),
    "load_average": dict(risk="read", fa="بار سیستم", params={}, argv=_argv("cat", "/proc/loadavg")),
    "uptime": dict(risk="read", fa="زمان روشن بودن", params={}, argv=_argv("uptime", "-p")),
    "systemd_status": dict(risk="read", fa="وضعیت یک سرویس", params={"unit": _vunit}, argv=_argv("systemctl", "is-active", lambda p: p["unit"])),
    "journal_tail": dict(risk="read", fa="لاگ یک سرویس", params={"unit": _vunit, "lines": _vint(1, 300)},
                         argv=_argv("journalctl", "-u", lambda p: p["unit"], "-n", lambda p: str(p["lines"]), "--no-pager")),
    "cert_expiry": dict(risk="read", fa="انقضای گواهی TLS", params={"host": _vhost, "port": _vint(1, 65535)}, fn="cert_expiry"),
    # low: reversible, only Katix's own containers (policy.own_containers)
    "restart_own_container": dict(risk="low", fa="راه‌اندازی مجدد کانتینر خود Katix", params={"container": _vname},
                                  argv=_argv("docker", "restart", lambda p: p["container"]), own_only=True),
    # risky: affects other services
    "docker_restart": dict(risk="risky", fa="راه‌اندازی مجدد کانتینر", params={"container": _vname}, argv=_argv("docker", "restart", lambda p: p["container"])),
    "docker_stop": dict(risk="risky", fa="توقف کانتینر", params={"container": _vname}, argv=_argv("docker", "stop", lambda p: p["container"])),
    "docker_start": dict(risk="risky", fa="شروع کانتینر", params={"container": _vname}, argv=_argv("docker", "start", lambda p: p["container"])),
    "systemd_restart": dict(risk="risky", fa="راه‌اندازی مجدد سرویس سیستم", params={"unit": _vunit}, argv=_argv("systemctl", "restart", lambda p: p["unit"])),
    "deploy": dict(risk="risky", fa="استقرار پروژه (دستور از پیش‌تعریف‌شده)", params={"project": _vname}, fn="deploy"),
}


class Refused(Exception):
    def __init__(self, code, msg=""):
        super().__init__(code)
        self.code, self.msg = code, msg


def redact(s):
    return SECRET_RE.sub(r"\1[REDACTED]", s)


def _canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign(key, ts, nonce, op, args):
    return hmac.new(key, f"{ts}|{nonce}|{op}|{_canon(args)}".encode(), hashlib.sha256).hexdigest()


def attest(key, approval_id, params_hash):
    """The app's attestation that the owner approved a LOW action (see module docstring for why this is acceptable)."""
    return hmac.new(key, f"approve|{approval_id}|{params_hash}".encode(), hashlib.sha256).hexdigest()


def default_runner(argv, timeout=60):
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                           env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"})
        return p.returncode, (p.stdout + p.stderr)
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except FileNotFoundError:
        return 127, "command not found"


class Executor:
    def __init__(self, state_dir, link_key: bytes, totp_secret: str, runner=default_runner, clock=time.time, totp_clock=None):
        self.dir, self.link_key, self.totp_secret, self.runner, self.clock = state_dir, link_key, totp_secret, runner, clock
        self.totp_clock = totp_clock or clock  # separate so tests can step TOTP windows without breaking request freshness
        os.makedirs(state_dir, exist_ok=True)
        self.lock = threading.RLock()
        self.nonces = {}
        self.pk = HostPasskeys(state_dir, clock=clock) if HostPasskeys else None
        self.state = {"pending": {}, "used_steps": [], "policy": dict(DEFAULT_POLICY), "panic": False}
        self._load()

    # ---- persistence & audit
    def _p(self, name):
        return os.path.join(self.dir, name)

    def _load(self):
        try:
            with open(self._p("state.json")) as f:
                st = json.load(f)
            self.state.update(st)
            self.state["policy"] = {**DEFAULT_POLICY, **self.state.get("policy", {})}
        except (OSError, ValueError):
            pass

    def _save(self):
        tmp = self._p("state.json.tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self._p("state.json"))

    def audit(self, event, **detail):
        with self.lock:
            prev = "0" * 64
            try:
                with open(self._p("audit.log"), "rb") as f:
                    last = f.read().splitlines()[-1:]
                if last:
                    prev = json.loads(last[0])["hash"]
            except (OSError, ValueError, IndexError):
                pass
            rec = {"ts": int(self.clock()), "event": event, "detail": detail, "prev": prev}
            rec["hash"] = hashlib.sha256((prev + _canon({k: rec[k] for k in ("ts", "event", "detail")})).encode()).hexdigest()
            fd = os.open(self._p("audit.log"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def audit_tail(self, n=50):
        prev, ok, rows = "0" * 64, True, []
        try:
            lines = open(self._p("audit.log")).read().splitlines()
        except OSError:
            lines = []
        for ln in lines:
            r = json.loads(ln)
            h = hashlib.sha256((prev + _canon({k: r[k] for k in ("ts", "event", "detail")})).encode()).hexdigest()
            if r["prev"] != prev or r["hash"] != h:
                ok = False
            prev = r["hash"]
            rows.append(r)
        return {"chain_ok": ok, "entries": rows[-n:]}

    # ---- helpers
    def policy(self):
        return self.state["policy"]

    def risk_of(self, action):
        """Built-in level, optionally RAISED by policy. A policy can never lower it (a mutating action can never become read/low)."""
        base = ACTIONS[action]["risk"]
        ov = self.policy()["risk_overrides"].get(action)
        return ov if ov in RISK_ORDER and RISK_ORDER[ov] > RISK_ORDER[base] else base

    def validate(self, action, params):
        spec = ACTIONS.get(action)
        if not spec or action in self.policy()["disabled_actions"]:
            raise Refused("unknown_or_disabled_action")
        if not isinstance(params, dict) or set(params) != set(spec["params"]):
            raise Refused("bad_params", "parameters do not match the action")
        clean = {}
        for k, v in spec["params"].items():
            try:
                clean[k] = v(params[k])
            except (ValueError, KeyError):
                raise Refused("bad_params", f"invalid {k}")
        if spec.get("own_only") and clean["container"] not in self.policy()["own_containers"]:
            raise Refused("not_own_container", "this action is only for Katix's own containers; use docker_restart (risky)")
        if action == "deploy" and clean["project"] not in self.policy()["deploy_recipes"]:
            raise Refused("unknown_recipe")
        return clean

    def preview(self, action, params):
        spec = ACTIONS[action]
        if spec.get("fn") == "deploy":
            r = self.policy()["deploy_recipes"][params["project"]]
            return " ; ".join(" ".join(s) for s in r.get("steps", []))
        if spec.get("fn"):
            return f"{action} {json.dumps(params, sort_keys=True)}"
        return " ".join(spec["argv"](params)).replace("\t", " ")

    @staticmethod
    def params_hash(action, params):
        return hashlib.sha256(_canon({"a": action, "p": params}).encode()).hexdigest()

    def _sweep(self):
        now = self.clock()
        for pid, p in self.state["pending"].items():
            if p["status"] == "pending" and p["expires"] < now:
                p["status"] = "expired"
                self.audit("expired", id=pid)
        # keep history bounded
        done = sorted((k for k, v in self.state["pending"].items() if v["status"] != "pending"), key=lambda k: self.state["pending"][k]["created"])
        for k in done[:-100]:
            del self.state["pending"][k]

    def _check_totp(self, code):
        code = norm_code(code)
        if not (code.isascii() and code.isdigit()) or len(code) != 6:
            return False
        now = int(self.totp_clock())
        for off in (0, -1, 1):
            step = now // 30 + off
            if hmac.compare_digest(totp_at(self.totp_secret, step * 30), code):
                if step in self.state["used_steps"]:
                    return False  # single use
                self.state["used_steps"] = [s for s in self.state["used_steps"] if s > step - 10] + [step]
                return True
        return False

    def _check_proof(self, proof, purpose, bind):
        """Owner proof for a sensitive operation: a passkey assertion over a challenge THIS service issued for exactly this action (bind), or the service's own TOTP.
        Returns the factor used ('passkey'|'totp') or None. The web container cannot produce either."""
        proof = proof if isinstance(proof, dict) else {}
        if proof.get("passkey") and self.pk:
            try:
                self.pk.verify(proof["passkey"], purpose, bind)
            except PasskeyError:
                return None
            self.audit("proof_ok", purpose=purpose, factor="passkey")
            return "passkey"
        if self._check_totp(proof.get("totp")):
            self.audit("proof_ok", purpose=purpose, factor="totp")
            return "totp"
        return None

    # ---- execution
    def _exec(self, action, params):
        spec = ACTIONS[action]
        if spec.get("fn") == "cert_expiry":
            return self._cert(params["host"], params["port"])
        if spec.get("fn") == "deploy":
            r = self.policy()["deploy_recipes"][params["project"]]
            out = []
            for step in ([r["precheck"]] if r.get("precheck") else []) + r.get("steps", []):
                rc, o = self.runner(step, int(r.get("timeout", 600)))
                out.append(f"$ {' '.join(step)}\n{redact(o)[-3000:]}")
                if rc != 0:
                    return {"ok": False, "rc": rc, "output": "\n".join(out)[-MAX_OUT:]}
            return {"ok": True, "rc": 0, "output": "\n".join(out)[-MAX_OUT:]}
        rc, out = self.runner(spec["argv"](params), 60)
        return {"ok": rc == 0, "rc": rc, "output": redact(out)[:MAX_OUT]}

    @staticmethod
    def _cert(host, port):
        try:
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=8) as s, ctx.wrap_socket(s, server_hostname=host) as t:
                exp = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
            return {"ok": True, "rc": 0, "output": json.dumps({"days_left": int((exp - time.time()) // 86400)})}
        except Exception as e:
            return {"ok": False, "rc": 1, "output": type(e).__name__}

    # ---- operations
    def op_ping(self, a):
        return {"pong": True, "panic": self.state["panic"]}

    def op_actions(self, a):
        return {"actions": [{"name": n, "risk": self.risk_of(n), "fa": s["fa"], "params": list(s["params"]),
                             "disabled": n in self.policy()["disabled_actions"]} for n, s in ACTIONS.items()]}

    def op_run_read(self, a):
        action = a.get("action")
        params = self.validate(action, a.get("params"))
        if self.risk_of(action) != "read":
            raise Refused("not_read", "this action needs an approval")
        res = self._exec(action, params)
        self.audit("read", action=action, params=params, ok=res["ok"])
        return res

    def op_propose(self, a):
        if self.state["panic"]:
            raise Refused("panic", "panic mode is on")
        action = a.get("action")
        params = self.validate(action, a.get("params"))
        risk = self.risk_of(action)
        if risk == "read":
            raise Refused("is_read", "read actions run directly")
        pid = secrets.token_hex(4)
        now = self.clock()
        self.state["pending"][pid] = {"id": pid, "action": action, "params": params, "risk": risk, "status": "pending",
                                      "hash": self.params_hash(action, params), "created": now,
                                      "expires": now + int(self.policy()["approval_expiry_s"]), "preview": self.preview(action, params),
                                      "reason": str(a.get("reason", ""))[:300], "requested_by": str(a.get("requested_by", "app"))[:30]}
        self.audit("proposed", id=pid, action=action, params=params, risk=risk, by=self.state["pending"][pid]["requested_by"])
        self._sweep()
        self._save()
        return self._public(self.state["pending"][pid])

    def _public(self, p):
        return {k: p[k] for k in ("id", "action", "params", "risk", "status", "hash", "created", "expires", "preview", "reason", "requested_by")} | \
               ({"result": p["result"]} if "result" in p else {})

    def op_approve(self, a):
        self._sweep()
        p = self.state["pending"].get(str(a.get("id")))
        if not p:
            raise Refused("unknown_approval")
        if p["status"] != "pending":
            raise Refused("not_pending", p["status"])
        if self.state["panic"]:
            raise Refused("panic", "panic mode is on")
        action, params = p["action"], p["params"]
        # re-validate against CURRENT policy and re-derive risk (policy may have changed since the proposal)
        try:
            self.validate(action, params)
        except Refused as e:
            p["status"] = "refused"
            self.audit("refused_at_approval", id=p["id"], why=e.code)
            self._save()
            raise
        risk = self.risk_of(action)
        if self.params_hash(action, params) != p["hash"]:
            raise Refused("hash_mismatch")
        if RISK_ORDER[risk] > RISK_ORDER[p["risk"]]:
            p["risk"] = risk  # risk was raised since proposal: the stronger proof is required
        proof = a.get("proof") or {}
        if p["risk"] == "risky":
            if not self._check_proof(proof, "approve", bind_hash("approve", p["id"], p["hash"]) if self.pk else ""):
                self.audit("approval_rejected", id=p["id"], why="bad_proof")
                self._save()
                raise Refused("bad_totp", "کد دو مرحله‌ای اجراکننده نادرست یا استفاده‌شده است")
        else:
            if not hmac.compare_digest(str(proof.get("attest", "")), attest(self.link_key, p["id"], p["hash"])):
                self.audit("approval_rejected", id=p["id"], why="bad_attest")
                raise Refused("bad_attest")
        p["status"] = "approved"  # single use: consumed before running, so a crash can never re-run it
        self._save()
        self.audit("approved", id=p["id"], action=action, risk=p["risk"])
        res = self._exec(action, params)
        p["status"] = "executed" if res["ok"] else "failed"
        p["result"] = {"ok": res["ok"], "rc": res["rc"], "output": res["output"][-4000:]}
        self.audit("executed", id=p["id"], ok=res["ok"], rc=res["rc"])
        self._save()
        return self._public(p)

    def op_deny(self, a):
        p = self.state["pending"].get(str(a.get("id")))
        if not p or p["status"] != "pending":
            raise Refused("not_pending")
        p["status"] = "denied"
        self.audit("denied", id=p["id"])
        self._save()
        return self._public(p)

    def op_list(self, a):
        self._sweep()
        items = sorted(self.state["pending"].values(), key=lambda x: -x["created"])
        return {"items": [self._public(p) for p in items[:int(a.get("limit", 50))]]}

    def op_policy_get(self, a):
        return {"policy": self.policy()}

    POLICY_VALIDATORS = {
        "approval_expiry_s": lambda v: isinstance(v, int) and not isinstance(v, bool) and 60 <= v <= 3600,
        "disabled_actions": lambda v: isinstance(v, list) and all(x in ACTIONS for x in v),
        "own_containers": lambda v: isinstance(v, list) and all(isinstance(x, str) and NAME_RE.match(x) for x in v),
        "risk_overrides": lambda v: isinstance(v, dict) and all(k in ACTIONS and x in RISK_ORDER and RISK_ORDER[x] > RISK_ORDER[ACTIONS[k]["risk"]]
                                                                 for k, x in v.items()),   # raise-only: refuse anything not strictly higher
        "deploy_recipes": lambda v: isinstance(v, dict) and all(
            NAME_RE.match(k) and isinstance(r, dict) and isinstance(r.get("steps"), list) and r["steps"]
            and all(isinstance(s, list) and s and all(isinstance(t, str) for t in s) for s in r["steps"])
            and (r.get("precheck") is None or (isinstance(r["precheck"], list) and all(isinstance(t, str) for t in r["precheck"])))
            for k, r in v.items()),
    }

    def op_policy_set(self, a):
        """Security-critical: needs the executor's own TOTP. The web container cannot widen its own powers."""
        changes = a.get("changes")
        if not isinstance(changes, dict) or not changes:
            raise Refused("bad_params")
        for k, v in changes.items():
            if k not in self.POLICY_VALIDATORS or not self.POLICY_VALIDATORS[k](v):
                raise Refused("bad_policy", f"invalid policy value for {k}")
        if not self._check_proof(a.get("proof"), "policy", bind_hash("policy", _canon(changes)) if self.pk else ""):
            self.audit("policy_rejected", keys=sorted(changes), why="bad_proof")
            self._save()
            raise Refused("bad_totp", "کد دو مرحله‌ای اجراکننده نادرست یا استفاده‌شده است")
        old = {k: self.policy().get(k) for k in changes}
        self.state["policy"].update(changes)
        self.audit("policy_changed", old=old, new=changes)
        self._save()
        return {"policy": self.policy()}

    def op_panic(self, a):
        on = bool(a.get("on"))
        if not on and not self._check_proof(a.get("proof"), "panic_off", bind_hash("panic_off") if self.pk else ""):
            self.audit("panic_off_rejected")
            self._save()
            raise Refused("bad_totp", "برای خاموش کردن حالت اضطراری کد اجراکننده لازم است")
        self.state["panic"] = on
        self.audit("panic", on=on)
        self._save()
        return {"panic": on}

    def op_audit(self, a):
        return self.audit_tail(int(a.get("limit", 50)))

    # ---- request entry (authenticated)
    # ---- one-time enrolment of this service's authenticator secret (shown to the owner ONCE; re-issue only by a host command)
    def _enroll_flag(self):
        return self._p("enroll.shown")

    def op_enroll_status(self, a):
        return {"shown": os.path.exists(self._enroll_flag())}

    def op_enroll_reveal(self, a):
        try:
            fd = os.open(self._enroll_flag(), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # atomic: only the first caller ever gets the secret
        except FileExistsError:
            raise Refused("already_shown", "the secret was already shown; ask the server admin to re-issue (enroll-reset)")
        os.close(fd)
        self.audit("enroll_revealed")
        return {"secret": self.totp_secret, "uri": f"otpauth://totp/Katix%20executor?secret={self.totp_secret}&issuer=Katix"}

    def op_totp_probe(self, a):
        """Does this code belong to the EXECUTOR's authenticator entry? Lets the web UI say "that is the executor's code, not your login code" instead of "wrong".
        Does NOT consume the code, and is strictly rate-limited (5 per 10 minutes) so it is useless as a guessing oracle."""
        now = self.clock()
        self._probes = [t for t in getattr(self, "_probes", []) if now - t < 600]
        if len(self._probes) >= 5:
            return {"match": False, "limited": True}
        self._probes.append(now)
        code = norm_code(a.get("code"))
        if not (code.isascii() and code.isdigit() and len(code) == 6):
            return {"match": False}
        t = int(self.totp_clock())
        return {"match": any(hmac.compare_digest(totp_at(self.totp_secret, (t // 30 + off) * 30).encode(), code.encode()) for off in (-1, 0, 1))}

    # ---- passkeys (Face ID) held by this service
    def _need_pk(self):
        if not self.pk:
            raise Refused("no_passkey_support", "passkeys are not available on this host")

    def op_pk_status(self, a):
        return self.pk.status() if self.pk else {"count": 0, "rp_id": None, "keys": []}

    def op_pk_challenge(self, a):
        """The service computes WHAT is being approved from its own state, so the challenge cannot be reused for anything else."""
        self._need_pk()
        kind = a.get("kind")
        try:
            if kind == "approve":
                p = self.state["pending"].get(str(a.get("id")))
                if not p or p["status"] != "pending":
                    raise Refused("not_found")
                return self.pk.challenge("approve", bind_hash("approve", p["id"], p["hash"]))
            if kind == "policy":
                if not isinstance(a.get("changes"), dict):
                    raise Refused("bad_params")
                return self.pk.challenge("policy", bind_hash("policy", _canon(a["changes"])))
            if kind == "panic_off":
                return self.pk.challenge("panic_off", bind_hash("panic_off"))
            if kind == "remove":
                return self.pk.challenge("remove", bind_hash("remove", str(a.get("id"))))
        except PasskeyError as e:
            raise Refused(e.code, e.msg)
        raise Refused("bad_params")

    def op_pk_import_challenge(self, a):
        self._need_pk()
        try:
            return self.pk.challenge("import", bind_hash("import", str(a.get("id"))))
        except PasskeyError as e:
            raise Refused(e.code, e.msg)

    def op_pk_import(self, a):
        """Register an existing passkey with the executor: needs the executor's own TOTP code AND proof of possession of the key (a signature over a fresh challenge)."""
        self._need_pk()
        if not self._check_totp(a.get("code")):
            self.audit("pk_import_rejected", why="bad_totp")
            self._save()
            raise Refused("bad_totp", "کد دو مرحله‌ای اجراکننده نادرست یا استفاده‌شده است")
        try:
            self.pk.import_key(str(a.get("id")), str(a.get("x")), str(a.get("y")), a.get("name"), a.get("assertion") or {}, bind_hash("import", str(a.get("id"))))
        except PasskeyError as e:
            self.audit("pk_import_rejected", why=e.code)
            self._save()
            raise Refused(e.code, e.msg)
        self.audit("pk_imported", id=str(a.get("id"))[:12])
        self._save()
        return self.pk.status()

    def op_pk_remove(self, a):
        self._need_pk()
        if not self._check_proof(a.get("proof"), "remove", bind_hash("remove", str(a.get("id")))):
            raise Refused("bad_proof", "تأیید لازم است")
        ok = self.pk.remove(str(a.get("id")))
        self.audit("pk_removed", id=str(a.get("id"))[:12], ok=ok)
        self._save()
        return self.pk.status()

    def handle(self, req):
        try:
            op, args = req.get("op"), req.get("args") or {}
            ts, nonce = req.get("ts"), str(req.get("nonce", ""))
            if not isinstance(ts, (int, float)) or abs(self.clock() - ts) > 30 or len(nonce) < 8:
                raise Refused("stale")
            if not hmac.compare_digest(str(req.get("mac", "")), sign(self.link_key, ts, nonce, op, args)):
                raise Refused("bad_mac")
            with self.lock:
                self.nonces = {n: t for n, t in self.nonces.items() if t > self.clock() - 60}
                if nonce in self.nonces:
                    raise Refused("replay")
                self.nonces[nonce] = self.clock()
                fn = getattr(self, "op_" + str(op), None)
                if not fn or op.startswith("_"):
                    raise Refused("unknown_op")
                return {"ok": True, "data": fn(args)}
        except Refused as e:
            return {"ok": False, "error": e.code, "message": e.msg}
        except Exception:
            return {"ok": False, "error": "internal"}


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        line = self.rfile.readline(65536)
        try:
            req = json.loads(line)
        except ValueError:
            self.wfile.write(b'{"ok":false,"error":"bad_json"}\n')
            return
        self.wfile.write((json.dumps(self.server.executor.handle(req), ensure_ascii=False) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def make_server(executor, sock_path, mode=0o666):
    if os.path.exists(sock_path):
        os.unlink(sock_path)
    srv = Server(sock_path, Handler)
    os.chmod(sock_path, mode)
    srv.executor = executor
    return srv


def load_or_create(secret_dir, run_dir):
    os.makedirs(secret_dir, mode=0o700, exist_ok=True)
    os.makedirs(run_dir, mode=0o755, exist_ok=True)
    tpath, kpath = os.path.join(secret_dir, "totp.secret"), os.path.join(run_dir, "link.key")
    new = False
    if not os.path.exists(tpath):
        fd = os.open(tpath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(base64.b32encode(os.urandom(20)).decode())
        new = True
    if not os.path.exists(kpath):
        fd = os.open(kpath, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o640)
        with os.fdopen(fd, "wb") as f:
            f.write(base64.b64encode(os.urandom(32)))
    uid = os.environ.get("KATIX_APP_UID")
    if uid and uid.isdigit():  # let the (non-root) app container read the link key; nobody else but root can
        os.chown(kpath, int(uid), -1)
    secret = open(tpath).read().strip()
    key = base64.b64decode(open(kpath, "rb").read().strip())
    return secret, key, new


def main(argv):
    secret_dir = os.environ.get("KATIX_EXEC_DIR", "/srv/katix-secrets/executor")
    run_dir = os.environ.get("KATIX_RUN_DIR", "/srv/katix-secrets/run")
    cmd = argv[1] if len(argv) > 1 else "serve"
    secret, key, new = load_or_create(secret_dir, run_dir)
    if cmd == "init":
        print("Executor TOTP secret (add as a SECOND entry 'Katix executor' in your authenticator app):")
        print(secret)
        print(f"otpauth://totp/Katix%20executor?secret={secret}&issuer=Katix")
        return 0
    if cmd == "serve":
        ex = Executor(secret_dir, key, secret)
        srv = make_server(ex, os.path.join(run_dir, "executor.sock"))
        ex.audit("started")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if cmd == "enroll-reset":           # host-side only: allows the secret to be shown once more
        try:
            os.unlink(os.path.join(secret_dir, "enroll.shown"))
        except FileNotFoundError:
            pass
        print("enrolment re-issued: the owner can show the executor secret once more in Settings -> Account")
        return 0
    print("usage: katix_executor.py init|serve|enroll-reset")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
