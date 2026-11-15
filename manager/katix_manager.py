#!/usr/bin/env python3
"""katix-manager: host-side service that runs the owner's powerful project agent ("Manager", REQ-004). stdlib only.

Trust model (see docs/DESIGN.md section 12):
  * The web app is NOT trusted to start or steer jobs. Every mutating op needs a *step-up session* that THIS service issued after
    verifying a TOTP code with its own secret (separate from the web login and from the executor).
  * The channel is a unix socket with HMAC(link key, ts|nonce|op|args), 30 s freshness, nonce replay cache.
  * Sources 'brain', 'automation', 'news' ... are refused for every mutating op; 'telegram' may only stop jobs unless the owner
    enabled telegram_control (then each command carries a fresh TOTP code).
  * What the agent may do is decided here (policy.py), from policy.json that only a TOTP-verified policy_set can change.
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import socketserver
import struct
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shared"))
try:
    from hostpasskey import HostPasskeys, PasskeyError, bind_hash   # needs the host's `cryptography`; without it only TOTP works
except Exception:                                                   # pragma: no cover
    HostPasskeys = None
from policy import DEFAULT_POLICY, IMMUTABLE, POLICY_VALIDATORS, Broker, Policy  # noqa: E402
import subprocess  # noqa: E402
from store import Store  # noqa: E402

FRESH_S = 30
MUTATING = {"job_start", "steer", "pause", "resume", "approve", "reject", "policy_set", "project_set", "project_delete", "release"}
OWNER_SOURCES = {"web", "telegram"}
FINAL = ("done", "failed", "stopped")


_DIG = {**{0x06F0 + i: 48 + i for i in range(10)}, **{0x0660 + i: 48 + i for i in range(10)}}


def norm_code(code):
    try:
        return str(code or "").translate(_DIG).translate(dict.fromkeys(map(ord, " \t-_.\u200c\u200e\u200f\u00a0"), None))
    except Exception:
        return ""


def totp_at(secret_b32, t, digits=6, step=30):
    key = base64.b32decode(secret_b32.upper() + "=" * (-len(secret_b32) % 8))
    h = hmac.new(key, struct.pack(">Q", int(t // step)), hashlib.sha1).digest()
    o = h[-1] & 15
    return "%0*d" % (digits, (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % 10 ** digits)


def _canon(o):
    return json.dumps(o, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sign(key, ts, nonce, op, args):
    return hmac.new(key, f"{ts}|{nonce}|{op}|{_canon(args)}".encode(), hashlib.sha256).hexdigest()


class Refused(Exception):
    def __init__(self, code, msg=""):
        super().__init__(code)
        self.code, self.msg = code, msg


class JobApi:
    """What a runtime may do. The runtime never touches the store or policy directly."""

    def __init__(self, mgr, job_id, workspace):
        self.m, self.job_id, self.workspace = mgr, job_id, workspace
        self._steer = []

    def emit(self, kind, **data):
        self.m.store.event(self.job_id, kind, **data)

    def should_stop(self):
        return self.m.job_stop_requested(self.job_id)

    def pop_steer(self):
        return self.m.pop_steer(self.job_id)

    def broker(self, kind, argv):
        return self.m.broker_call(self.job_id, self.workspace, kind, argv)

    def release(self, worktree, tag, branch=None):
        return self.m.release_job(self.job_id, self.workspace, worktree, tag, branch)

    def authorize(self, tool, inp):
        """Return (allowed, message). 'ask' decisions block here until the owner decides (or the job is stopped)."""
        return self.m.authorize(self.job_id, tool, inp, self.workspace)


class FakeRuntime:
    """Scripted runtime for tests. Prompt lines: SAY text | BASH cmd | WRITE path | READ path | SLEEP s | FAIL msg | REPORT text."""

    def run(self, job, api):
        report = "ok"
        for line in job["prompt"].splitlines():
            if api.should_stop():
                return {"status": "stopped", "report": "stopped"}
            for s in api.pop_steer():
                api.emit("steer_applied", text=s)
            verb, _, rest = line.partition(" ")
            if verb == "SAY":
                api.emit("text", text=rest)
            elif verb in ("BASH", "WRITE", "READ"):
                tool, inp = {"BASH": ("Bash", {"command": rest}), "WRITE": ("Write", {"file_path": rest, "content": "x"}), "READ": ("Read", {"file_path": rest})}[verb]
                ok, msg = api.authorize(tool, inp)
                api.emit("tool", tool=tool, input=inp, allowed=ok, message=msg)
            elif verb == "SLEEP":
                end = time.time() + float(rest)
                while time.time() < end and not api.should_stop():
                    time.sleep(0.02)
            elif verb == "FAIL":
                return {"status": "failed", "error": rest}
            elif verb == "REPORT":
                report = rest
        return {"status": "done", "report": report, "usage": {"turns": 1}}


class Manager:
    def __init__(self, state_dir, link_key, totp_secret, runtime=None, clock=time.time, totp_clock=None, work_root=None, start_workers=True):
        os.makedirs(state_dir, mode=0o700, exist_ok=True)
        self.dir, self.key, self.totp_secret, self.clock = state_dir, link_key, totp_secret, clock
        self.totp_clock = totp_clock or clock
        self.store = Store(os.path.join(state_dir, "manager.db"), clock)
        self.pk = HostPasskeys(state_dir, clock=clock) if HostPasskeys else None
        self.runtime = runtime or FakeRuntime()
        self.policy_path = os.path.join(state_dir, "policy.json")
        self._load_policy()
        if work_root:
            self.policy.p["work_root"] = work_root
        self.nonces = {}
        self.releaser = None
        self.mem_available_mb = self._read_mem_available_mb       # injectable for tests
        self._tl = threading.local()
        self.sandbox_check = None      # set by main() for the real runtime: callable that raises if the kernel sandbox cannot be set up
        self.run_outside = self._run_outside
        self.cv = threading.Condition()
        self.stops, self.steers, self.threads = set(), {}, {}
        self.fail_counts = []
        self.running = True
        # resume: anything that was running when we died goes back to the queue (session id kept)
        self.store.q("UPDATE jobs SET status='queued' WHERE status IN ('working','planning')")
        self.store.q("UPDATE approvals SET status='expired' WHERE status='pending' AND 0")  # pending cards stay pending across restarts
        self.store.audit("started")
        self.workers = []
        if start_workers:
            t = threading.Thread(target=self._worker_loop, daemon=True)
            t.start()
            self.workers.append(t)

    # ---------------------------------------------------------------- policy
    def _load_policy(self):
        data = {}
        if os.path.exists(self.policy_path):
            data = json.load(open(self.policy_path))
        self.policy = Policy({**{k: v for k, v in data.items() if k not in IMMUTABLE}})

    def _save_policy(self):
        tmp = self.policy_path + ".tmp"
        user = {k: v for k, v in self.policy.p.items() if k not in IMMUTABLE and k != "work_root"}
        with open(tmp, "w") as f:
            json.dump(user, f, indent=1, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.policy_path)

    # ---------------------------------------------------------------- TOTP + step-up
    def verify_totp(self, code):
        """Single-use per 30 s step, +-1 window; replay across the whole service lifetime of that step is refused."""
        code = norm_code(code)
        if not (code.isascii() and code.isdigit() and len(code) == 6):
            return False
        now = self.totp_clock()
        for off in (-1, 0, 1):
            step = int(now // 30) + off
            if hmac.compare_digest(totp_at(self.totp_secret, step * 30), code):
                if self.store.one("SELECT 1 FROM used_steps WHERE step=?", (step,)):
                    self.store.audit("totp_replay")
                    return False
                self.store.q("INSERT INTO used_steps(step) VALUES (?)", (step,))
                self.store.q("DELETE FROM used_steps WHERE step < ?", (step - 5,))
                return True
        return False

    def _fresh(self, a, purpose, bind):
        """A FRESH owner proof for scope/policy/release changes: a passkey assertion over a challenge this service issued for exactly this change, or a fresh TOTP."""
        asr = a.get("assertion")
        if asr and self.pk:
            try:
                self.pk.verify(asr, purpose, bind)
            except PasskeyError:
                self.store.audit("proof_failed", purpose=purpose, factor="passkey")
                return False
            self.store.audit("proof_ok", purpose=purpose, factor="passkey")
            return True
        if self.verify_totp(a.get("code")):
            self.store.audit("proof_ok", purpose=purpose, factor="totp")
            return True
        return False

    def _throttle(self):
        now = self.clock()
        self.fail_counts = [t for t in self.fail_counts if now - t < 300]
        if len(self.fail_counts) >= 5:
            raise Refused("locked", "too many wrong codes; wait a few minutes")

    def stepup(self, code, method="totp", assertion=None):
        if method not in ("totp", "passkey"):
            raise Refused("unsupported_method", "only totp and passkey are verified by the manager service")
        self._throttle()
        if method == "passkey":
            ok = bool(assertion and self.pk and self._fresh({"assertion": assertion}, "stepup", bind_hash("stepup")))
        else:
            ok = self.verify_totp(code)
        if not ok:
            self.fail_counts.append(self.clock())
            self.store.audit("stepup_failed")
            raise Refused("bad_code")
        sid = secrets.token_urlsafe(24)
        life = self.policy.p["stepup_minutes"] * 60
        now = self.clock()
        self.store.q("DELETE FROM stepups WHERE expires < ?", (now,))
        self.store.q("INSERT INTO stepups(sid,method,ts,expires) VALUES (?,?,?,?)", (hashlib.sha256(sid.encode()).hexdigest(), method, now, now + life))
        self.store.audit("stepup_ok", method=method, minutes=life // 60)
        return {"sid": sid, "expires_in": life}

    def _need_stepup(self, sid):
        r = self.store.one("SELECT * FROM stepups WHERE sid=?", (hashlib.sha256(str(sid or "").encode()).hexdigest(),))
        if not r or r["expires"] < self.clock():
            raise Refused("stepup_required", "step-up missing or expired")
        return r["method"]

    # ---------------------------------------------------------------- request dispatch
    def handle(self, req):
        try:
            ts, nonce, op, args, mac = req["ts"], req["nonce"], req["op"], req.get("args") or {}, req["mac"]
            if not isinstance(args, dict) or not isinstance(nonce, str) or not isinstance(ts, (int, float)):
                raise Refused("bad_request")
            if abs(self.clock() - ts) > FRESH_S:
                raise Refused("stale")
            if not hmac.compare_digest(sign(self.key, ts, nonce, op, args), str(mac)):
                raise Refused("bad_mac")
            now = self.clock()
            self.nonces = {n: t for n, t in self.nonces.items() if now - t < FRESH_S * 2}
            if nonce in self.nonces:
                raise Refused("replay")
            self.nonces[nonce] = now
            fn = getattr(self, "op_" + op, None) if isinstance(op, str) and op.replace("_", "").isalnum() else None
            if fn is None:
                raise Refused("unknown_op")
            src = args.get("source", "web")
            if op in MUTATING and src not in OWNER_SOURCES:
                self.store.audit("refused_source", op=op, source=str(src)[:20])
                raise Refused("source_not_allowed", "this source can never run that operation")
            if op in MUTATING and src == "telegram":
                if not self.policy.p["telegram_control"]:
                    raise Refused("telegram_control_off")
                self._throttle()
                if not self.verify_totp(args.get("code")):
                    self.fail_counts.append(self.clock())
                    raise Refused("bad_code")
            elif op in MUTATING and op != "release":
                self._need_stepup(args.get("sid"))
            return {"ok": True, "result": fn(args)}
        except Refused as e:
            return {"ok": False, "error": e.code, "message": e.msg}
        except Exception as e:  # never leak internals
            self.store.audit("internal_error", err=type(e).__name__)
            return {"ok": False, "error": "internal"}

    # ---------------------------------------------------------------- read ops
    def op_ping(self, a):
        return {"pong": True, "panic": bool(self.store.kv_get("panic", False))}

    def op_status(self, a):
        rows = self.store.q("SELECT status, COUNT(*) c FROM jobs GROUP BY status")
        return {"jobs": {r["status"]: r["c"] for r in rows}, "panic": bool(self.store.kv_get("panic", False)), "policy": self._public_policy(),
                "pending_approvals": self.store.one("SELECT COUNT(*) FROM approvals WHERE status='pending'")[0]}

    def _public_policy(self):
        return {k: v for k, v in self.policy.p.items()}

    def op_job_list(self, a):
        st = a.get("status")
        sql, p = "SELECT id,title,project,kind,role,status,created_at,started_at,finished_at,usage,paused FROM jobs", ()
        if st:
            sql += " WHERE status=?"; p = (st,)
        return [dict(r) for r in self.store.q(sql + " ORDER BY created_at DESC LIMIT 200", p)]

    def op_job_get(self, a):
        r = self.store.one("SELECT * FROM jobs WHERE id=?", (a.get("id"),))
        if not r:
            raise Refused("not_found")
        return dict(r)

    def op_job_events(self, a):
        return self.store.events(str(a.get("id")), int(a.get("after", 0)), min(int(a.get("limit", 200)), 500))

    def op_approval_list(self, a):
        st = a.get("status", "pending")
        return [dict(r) for r in self.store.q("SELECT * FROM approvals WHERE status=? ORDER BY created DESC LIMIT 100", (st,))]

    def op_project_list(self, a):
        return [dict(r) for r in self.store.q("SELECT * FROM projects ORDER BY created")]

    def op_audit(self, a):
        return self.store.audit_tail(min(int(a.get("n", 100)), 1000))

    # one-time enrolment of this service's authenticator secret (shown ONCE; re-issue only by a host command)
    def op_enroll_status(self, a):
        return {"shown": os.path.exists(os.path.join(self.dir, "enroll.shown"))}

    def op_enroll_reveal(self, a):
        try:
            fd = os.open(os.path.join(self.dir, "enroll.shown"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            raise Refused("already_shown", "the secret was already shown; ask the server admin to re-issue (enroll-reset)")
        os.close(fd)
        self.store.audit("enroll_revealed")
        return {"secret": self.totp_secret, "uri": f"otpauth://totp/Katix%20manager?secret={self.totp_secret}&issuer=Katix"}

    def op_totp_probe(self, a):
        """Does this code belong to the MANAGER's authenticator entry? (non-consuming, 5 per 10 minutes: not a guessing oracle)"""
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

    # passkeys (Face ID) held by this service
    def _need_pk(self):
        if not self.pk:
            raise Refused("no_passkey_support", "passkeys are not available on this host")

    def op_pk_status(self, a):
        return self.pk.status() if self.pk else {"count": 0, "rp_id": None, "keys": []}

    def op_pk_challenge(self, a):
        self._need_pk()
        kind = a.get("kind")
        try:
            if kind == "stepup":
                return self.pk.challenge("stepup", bind_hash("stepup"))
            if kind == "policy" and isinstance(a.get("changes"), dict):
                return self.pk.challenge("policy", bind_hash("policy", _canon(a["changes"])))
            if kind == "project_full":
                return self.pk.challenge("project_full", bind_hash("project_full", str(a.get("id") or ""), str(a.get("name") or "")))
            if kind == "release":
                return self.pk.challenge("release", bind_hash("release"))
            if kind == "remove":
                return self.pk.challenge("remove", bind_hash("remove", str(a.get("id"))))
        except PasskeyError as e:
            raise Refused(e.code, e.msg)
        raise Refused("bad_request")

    def op_pk_import_challenge(self, a):
        self._need_pk()
        try:
            return self.pk.challenge("import", bind_hash("import", str(a.get("id"))))
        except PasskeyError as e:
            raise Refused(e.code, e.msg)

    def op_pk_import(self, a):
        self._need_pk()
        self._throttle()
        if not self.verify_totp(a.get("code")):
            self.fail_counts.append(self.clock())
            self.store.audit("pk_import_rejected", why="bad_code")
            raise Refused("bad_code")
        try:
            self.pk.import_key(str(a.get("id")), str(a.get("x")), str(a.get("y")), a.get("name"), a.get("assertion") or {}, bind_hash("import", str(a.get("id"))))
        except PasskeyError as e:
            self.store.audit("pk_import_rejected", why=e.code)
            raise Refused(e.code, e.msg)
        self.store.audit("pk_imported", id=str(a.get("id"))[:12])
        return self.pk.status()

    def op_pk_remove(self, a):
        self._need_pk()
        if not self._fresh(a, "remove", bind_hash("remove", str(a.get("id")))):
            raise Refused("bad_code")
        ok = self.pk.remove(str(a.get("id")))
        self.store.audit("pk_removed", id=str(a.get("id"))[:12], ok=ok)
        return self.pk.status()

    def op_stepup(self, a):
        return self.stepup(a.get("code"), "passkey" if a.get("assertion") else a.get("method", "totp"), a.get("assertion"))

    # ---------------------------------------------------------------- mutating ops (step-up already checked in handle)
    def op_job_start(self, a):
        if self.store.kv_get("panic", False):
            raise Refused("panic", "panic lock is active; release it with the manager code")
        return self._enqueue(str(a.get("prompt", "")).strip(), str(a.get("title") or ""), str(a.get("project", "")), a.get("source", "web"), a.get("kind", "task"))

    @staticmethod
    def _read_mem_available_mb():
        try:
            for line in open("/proc/meminfo"):
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
        except (OSError, ValueError):
            pass
        return 10 ** 6            # unknown platform: do not block

    def _memory_ok(self):
        return self.mem_available_mb() >= self.policy.p["min_free_mb"]

    def _enqueue(self, prompt, title, project, source, kind="task"):
        if not self._memory_ok():          # the shop shares this machine: never start a job when the host is short of memory
            self.store.audit("job_refused_low_memory", free_mb=self.mem_available_mb(), need_mb=self.policy.p["min_free_mb"], source=source)
            raise Refused("low_memory", "not enough free memory on the server right now")
        if self.store.kv_get("panic", False):
            raise Refused("panic", "panic lock is active")
        if not prompt or len(prompt) > 20000:
            raise Refused("bad_prompt")
        if self.sandbox_check is not None:
            try:
                self.sandbox_check()
            except Exception as e:
                self.store.audit("sandbox_unavailable", err=str(e)[:200])
                raise Refused("sandbox_unavailable", "the kernel sandbox cannot be set up; jobs are refused rather than run unsandboxed")
        today = self.clock() - 86400
        if self.store.one("SELECT COUNT(*) FROM jobs WHERE created_at>?", (today,))[0] >= self.policy.p["day_budget_jobs"]:
            raise Refused("day_budget", "daily job budget reached")
        jid = uuid.uuid4().hex[:12]
        ws = os.path.join(self.policy.p["work_root"], jid)
        os.makedirs(ws, exist_ok=True)
        self.store.q("INSERT INTO jobs(id,title,prompt,project,kind,role,status,created_at,workspace,requested_by,stepup) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (jid, title or prompt[:60], prompt, project, kind, "manager", "queued", self.clock(), ws, source, "totp" if source != "schedule" else "schedule"))
        self.store.audit("job_start", job=jid, source=source, scope_katix=self.policy.p["scope_katix"], project=project)
        with self.cv:
            self.cv.notify_all()
        return {"id": jid}

    def op_steer(self, a):
        j = self.op_job_get(a)
        if j["status"] in FINAL:
            raise Refused("job_finished")
        self.steers.setdefault(j["id"], []).append(str(a.get("text", ""))[:5000])
        self.store.event(j["id"], "steer", text=str(a.get("text", ""))[:5000])
        self.store.audit("steer", job=j["id"])
        return {"queued": True}

    def pop_steer(self, jid):
        return self.steers.pop(jid, [])

    def op_stop(self, a):
        """Stop is always safe: allowed from the web with a session (no step-up) and from Telegram."""
        j = self.op_job_get(a)
        if j["status"] in FINAL:
            return {"already": True}
        self.stops.add(j["id"])
        if j["status"] == "queued":
            self.store.q("UPDATE jobs SET status='stopped', finished_at=? WHERE id=?", (self.clock(), j["id"]))
        self.store.audit("stop", job=j["id"], source=a.get("source", "web"))
        with self.cv:
            self.cv.notify_all()
        return {"stopping": True}

    def op_pause(self, a):
        j = self.op_job_get(a)
        self.store.q("UPDATE jobs SET paused=1 WHERE id=?", (j["id"],))
        return {"paused": True}

    def op_resume(self, a):
        j = self.op_job_get(a)
        self.store.q("UPDATE jobs SET paused=0 WHERE id=?", (j["id"],))
        with self.cv:
            self.cv.notify_all()
        return {"paused": False}

    def job_stop_requested(self, jid):
        return jid in self.stops or bool(self.store.kv_get("panic", False))

    def op_approve(self, a):
        return self._decide(a, True)

    def op_reject(self, a):
        return self._decide(a, False)

    def _decide(self, a, yes):
        r = self.store.one("SELECT * FROM approvals WHERE id=?", (a.get("id"),))
        if not r:
            raise Refused("not_found")
        if r["status"] != "pending":
            raise Refused("already_decided")
        if yes and r["kind"] in ("guard_edit",) and not a.get("confirm_critical"):
            raise Refused("confirm_critical", "security-critical change: confirm explicitly")
        self.store.q("UPDATE approvals SET status=?, decided=?, decided_by=? WHERE id=?", ("approved" if yes else "rejected", self.clock(), a.get("source", "web"), r["id"]))
        self.store.audit("approval_" + ("granted" if yes else "rejected"), approval=r["id"], job=r["job_id"], kind=r["kind"], target=r["target"][:200])
        with self.cv:
            self.cv.notify_all()
        return {"status": "approved" if yes else "rejected"}

    def op_policy_set(self, a):
        """Scope/budget changes need a FRESH manager TOTP code on top of the step-up (so a stolen step-up session is not enough)."""
        self._throttle()
        changes = a.get("changes")
        if not isinstance(changes, dict) or not changes:
            raise Refused("bad_request")
        if not self._fresh(a, "policy", bind_hash("policy", _canon(changes)) if self.pk else ""):
            self.fail_counts.append(self.clock())
            raise Refused("bad_code")
        for k, v in changes.items():
            if k in IMMUTABLE or k not in POLICY_VALIDATORS or not POLICY_VALIDATORS[k](v):
                raise Refused("invalid_setting", k)
        before = {k: self.policy.p.get(k) for k in changes}
        self.policy.p.update(changes)
        self._save_policy()
        self.store.audit("policy_set", before=before, after=changes)
        return {"ok": True}

    def op_project_set(self, a):
        pid = str(a.get("id") or uuid.uuid4().hex[:8])
        f = {k: str(a.get(k, "")) for k in ("name", "goal", "status", "next_step", "schedule", "standing_prompt")}
        scope = a.get("scope", "propose")
        if scope not in ("propose", "full") or not f["name"]:
            raise Refused("bad_request")
        if scope == "full" and not self._fresh(a, "project_full", bind_hash("project_full", pid, f["name"]) if self.pk else ""):
            raise Refused("bad_code", "raising a project to full autonomy needs a fresh code or Face ID")
        self.store.q("""INSERT INTO projects(id,name,goal,status,next_step,schedule,standing_prompt,scope,created) VALUES (?,?,?,?,?,?,?,?,?)
                        ON CONFLICT(id) DO UPDATE SET name=excluded.name,goal=excluded.goal,status=excluded.status,next_step=excluded.next_step,schedule=excluded.schedule,
                        standing_prompt=excluded.standing_prompt,scope=excluded.scope""",
                     (pid, f["name"], f["goal"], f["status"] or "active", f["next_step"], f["schedule"], f["standing_prompt"], scope, self.clock()))
        self.store.audit("project_set", project=pid, scope=scope)
        return {"id": pid}

    def op_project_delete(self, a):
        self.store.q("DELETE FROM projects WHERE id=?", (a.get("id"),))
        self.store.audit("project_delete", project=a.get("id"))
        return {"ok": True}

    def op_panic(self, a):
        """Anyone holding the channel key may PULL the brake (no step-up): stopping is always safe."""
        self.store.kv_set("panic", True)
        for r in self.store.q("SELECT id FROM jobs WHERE status NOT IN ('done','failed','stopped')"):
            self.stops.add(r["id"])
        self.store.q("UPDATE jobs SET status='stopped', finished_at=? WHERE status='queued'", (self.clock(),))
        self.store.q("UPDATE approvals SET status='rejected', decided=? WHERE status='pending'", (self.clock(),))
        self.store.audit("panic", source=a.get("source", "web"))
        with self.cv:
            self.cv.notify_all()
        return {"panic": True}

    def op_release(self, a):
        self._throttle()
        if not self._fresh(a, "release", bind_hash("release") if self.pk else ""):
            self.fail_counts.append(self.clock())
            raise Refused("bad_code")
        self.store.kv_set("panic", False)
        self.stops.clear()
        self.store.audit("panic_released")
        return {"panic": False}

    # ---------------------------------------------------------------- authorisation of agent tool calls
    def authorize(self, jid, tool, inp, workspace):
        d = self.policy.decide(tool, inp, workspace)
        if d.behavior == "allow":
            return True, ""
        if d.behavior == "deny":
            self.store.audit("tool_denied", job=jid, tool=tool, reason=d.reason[:200], what=json.dumps(inp, ensure_ascii=False)[:300])
            return False, "DENIED by policy: " + d.reason
        plan, diff = self._describe(tool, inp)
        ok, msg = self._card(jid, d.kind, tool, d.target, d.plan if tool.split("__")[-1] not in ("Bash",) else plan, d.risk, d.rollback, diff=diff,
                             exact=json.dumps([tool, inp], sort_keys=True, ensure_ascii=False))
        if not ok:
            return False, msg
        if len(json.dumps(inp)) > 200000:
            return False, "action too large to execute on approval"
        res = self._execute_approved(jid, self._tl.last, tool, inp, workspace)
        return False, "The owner APPROVED this and the manager EXECUTED it for you outside your sandbox (do not repeat it). Result: " + res

    def _card(self, jid, kind, tool, target, plan, risk, rollback, diff="", exact=""):
        class d:  # noqa
            pass
        d.kind, d.target, d.plan, d.risk, d.rollback = kind, target, plan, risk, rollback
        aid = uuid.uuid4().hex[:12]
        self.store.q("INSERT INTO approvals(id,job_id,kind,tool,target,plan,diff,risk,rollback,created,plan_hash) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (aid, jid, d.kind, tool, d.target[:500], d.plan[:4000], diff[:12000], d.risk, d.rollback, self.clock(), hashlib.sha256(exact.encode()).hexdigest() if exact else ""))
        self._tl.last = aid
        self.store.q("UPDATE jobs SET status='waiting' WHERE id=?", (jid,))
        self.store.event(jid, "approval_needed", id=aid, card_kind=d.kind, plan=d.plan[:1000], risk=d.risk)
        self.store.audit("approval_requested", approval=aid, job=jid, kind=d.kind, target=d.target[:200])
        with self.cv:
            while True:
                r = self.store.one("SELECT status FROM approvals WHERE id=?", (aid,))
                if r["status"] != "pending":
                    break
                if self.job_stop_requested(jid) or not self.running:
                    self.store.q("UPDATE approvals SET status='expired' WHERE id=?", (aid,))
                    return False, "job stopped while waiting for approval"
                self.cv.wait(0.25)
        self.store.q("UPDATE jobs SET status='working' WHERE id=?", (jid,))
        if r["status"] == "approved":
            return True, "approved by owner"
        return False, "REJECTED by owner"

    # ---------------------------------------------------------------- things that need real power run HERE, outside the sandbox
    def _roots(self, workspace):
        p = self.policy.p
        return [workspace, p["projects_root"]] + [x for c in p["projects"].values() if c.get("scope") == "full" for x in c.get("paths", [])]

    def _run_outside(self, argv, cwd, timeout=900):
        try:
            r = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                               env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": "/root"})
            return r.returncode, (r.stdout + r.stderr)[-20000:]
        except subprocess.TimeoutExpired:
            return 124, "timeout"
        except OSError as e:
            return 127, str(e)

    def broker_call(self, jid, workspace, kind, argv):
        """`docker` / `systemctl` front commands inside the sandbox land here. Decided on structured arguments; executed outside the sandbox."""
        if self.store.kv_get("panic", False):
            return {"rc": 1, "out": "panic lock is active"}
        if not isinstance(argv, list) or not all(isinstance(x, str) for x in argv) or len(argv) > 200:
            return {"rc": 2, "out": "bad request"}
        br = Broker(self.policy)
        if kind == "docker":
            beh, val = br.docker(argv, self._roots(workspace), jid)
            binary = "docker"
        elif kind == "systemctl":
            beh, val = br.systemctl(argv)
            binary = "systemctl"
        else:
            return {"rc": 2, "out": "unknown front command"}
        if beh == "deny":
            self.store.audit("broker_denied", job=jid, kind=kind, argv=" ".join(argv)[:300], reason=str(val)[:200])
            return {"rc": 126, "out": "DENIED by policy: " + str(val)}
        if beh == "ask":
            ok, msg = self._card(jid, "broker_" + kind, kind, " ".join(argv)[:500], f"{binary} " + " ".join(argv), "Runs outside the sandbox with real privileges: " + str(val), "depends on the command; backups are the agent's duty",
                                 exact=json.dumps([binary] + argv))
            if not ok:
                return {"rc": 126, "out": msg}
            val = argv
        argv_final = [binary] + val
        self.store.audit("broker_exec", job=jid, kind=kind, argv=" ".join(argv_final)[:300])
        rc, out = self.run_outside(argv_final, workspace)
        return {"rc": rc, "out": out}

    def _execute_approved(self, jid, aid, tool, inp, workspace):
        """The owner approved an action on something outside the agent's roots. It is executed HERE, from exactly the approved input, never by the sandboxed agent."""
        t = tool.split("__")[-1]
        bdir = os.path.join(self.dir, "backups", aid)
        if t == "Bash":
            self.store.audit("approved_exec", job=jid, approval=aid, kind="bash", cmd=inp.get("command", "")[:300])
            rc, out = self.run_outside(["bash", "-c", inp.get("command", "")], workspace)
            return f"exit code {rc}\n{out}"
        if t in ("Write", "Edit"):
            path = inp.get("file_path", "")
            kind, rp = self.policy.classify_path(path, workspace)
            if kind == "secret" or kind == "katix_tree" or not os.path.isabs(rp):
                return "refused: path not allowed"
            os.makedirs(bdir, mode=0o700, exist_ok=True)
            existed = os.path.exists(rp)
            if existed:
                import shutil
                shutil.copy2(rp, os.path.join(bdir, "orig"))
                open(os.path.join(bdir, "path"), "w").write(rp)
            if t == "Write":
                new = inp.get("content", "")
            else:
                cur = open(rp, encoding="utf-8").read()
                old, rep = inp.get("old_string", ""), inp.get("new_string", "")
                n = cur.count(old)
                if not old or n == 0 or (n > 1 and not inp.get("replace_all")):
                    return "refused: old_string not found exactly once"
                new = cur.replace(old, rep) if inp.get("replace_all") else cur.replace(old, rep, 1)
            os.makedirs(os.path.dirname(rp), exist_ok=True)
            tmp = rp + ".katix-tmp"
            open(tmp, "w", encoding="utf-8").write(new)
            os.replace(tmp, rp)
            self.store.q("UPDATE approvals SET backup=? WHERE id=?", (bdir if existed else "", aid))
            self.store.audit("approved_exec", job=jid, approval=aid, kind=t.lower(), path=rp, backup=bdir if existed else "")
            return f"written {rp} ({'backup kept' if existed else 'new file'})"
        if t == "Read":
            kind, rp = self.policy.classify_path(inp.get("file_path", ""), workspace)
            try:
                self.store.audit("approved_exec", job=jid, approval=aid, kind="read", path=rp)
                return open(rp, errors="replace").read(20000)
            except OSError as e:
                return f"cannot read: {e}"
        return "refused: this tool cannot be executed on approval"

    @staticmethod
    def _describe(tool, inp):
        t = tool.split("__")[-1]
        if t == "Write":
            c = str(inp.get("content", ""))
            return f"Write {inp.get('file_path')} ({len(c)} chars)", c[:6000]
        if t == "Edit":
            return f"Edit {inp.get('file_path')}", f"--- old\n{str(inp.get('old_string', ''))[:3000]}\n+++ new\n{str(inp.get('new_string', ''))[:3000]}"
        if t == "Bash":
            return str(inp.get("command", "")), ""
        return tool, json.dumps(inp, ensure_ascii=False)[:2000]

    # ---------------------------------------------------------------- self-update (agent tool `release`)
    def release_job(self, jid, workspace, worktree, tag, branch=None):
        from release import Release
        wt = os.path.realpath(worktree)
        if not (wt == os.path.realpath(workspace) or wt.startswith(os.path.realpath(workspace) + os.sep)):
            return {"status": "failed", "error": "worktree must be inside the job workspace"}
        rel = self.releaser or Release(self.policy.p["katix_root"], emit=lambda kind, **d: self.store.event(jid, kind, **d))
        res = rel.release(wt, tag, security_approved=False, run_e2e=True, branch=branch)
        if res["status"] == "needs_approval":
            ok, msg = self._card(jid, "guard_edit", "release", tag, "Deploy a version that changes security-critical code:\n" + "\n".join(res["critical"]) + "\n\n" + res["summary"]["stat"],
                                 "Changes auth / executor / manager / permission rules", "The previous image tag stays available; automatic rollback if the smoke test fails")
            if not ok:
                return {"status": "failed", "error": msg}
            res = rel.release(wt, tag, security_approved=True, run_e2e=True, branch=branch)
        self.store.audit("release", job=jid, tag=tag, status=res["status"])
        self.store.event(jid, "release_result", status=res["status"], tag=tag, note=str(res.get("error") or res.get("note") or ""))
        return res

    # ---------------------------------------------------------------- standing prompts ("look after X every day")
    @staticmethod
    def schedule_due(schedule, last_run, now):
        """'daily@HH:MM' (Tehran, UTC+3:30, no DST) or 'every:Nh'. last_run is the epoch of the previous start or ''."""
        last = float(last_run or 0)
        if schedule.startswith("every:") and schedule.endswith("h") and schedule[6:-1].isdigit():
            return now - last >= int(schedule[6:-1]) * 3600
        if schedule.startswith("daily@") and len(schedule) == 11:
            try:
                hh, mm = int(schedule[6:8]), int(schedule[9:11])
            except ValueError:
                return False
            tnow = now + 3.5 * 3600
            day0 = tnow - (tnow % 86400)
            slot = day0 + hh * 3600 + mm * 60 - 3.5 * 3600
            return now >= slot and last < slot
        return False

    def tick_projects(self):
        """Starts scheduled standing-prompt jobs. They run inside the project's configured scope (existing projects: propose only) and under the same
        panic/budget rules; no step-up is needed because the owner set the schedule up with one, but they can never exceed the scope."""
        if self.store.kv_get("panic", False):
            return
        for p in self.store.q("SELECT * FROM projects WHERE enabled=1 AND schedule!='' AND standing_prompt!=''"):
            if self.schedule_due(p["schedule"], p["last_run"], self.clock()):
                if self.store.one("SELECT 1 FROM jobs WHERE project=? AND status NOT IN ('done','failed','stopped')", (p["id"],)):
                    continue
                self.store.q("UPDATE projects SET last_run=? WHERE id=?", (str(self.clock()), p["id"]))
                try:
                    self._enqueue(p["standing_prompt"], p["name"] + " (زمان‌بندی)", p["id"], "schedule")
                except Refused:
                    pass

    # ---------------------------------------------------------------- workers
    def _worker_loop(self):
        while self.running:
            with self.cv:
                self.cv.wait(0.3)
            if self.store.kv_get("panic", False):
                continue
            self.tick_projects()
            active = sum(1 for t in self.threads.values() if t.is_alive())
            if active >= self.policy.p["max_concurrent_jobs"]:
                continue
            if not self._memory_ok():
                continue
            r = self.store.one("SELECT * FROM jobs WHERE status='queued' AND paused=0 ORDER BY created_at LIMIT 1")
            if r:
                self.store.q("UPDATE jobs SET status='working', started_at=COALESCE(started_at,?) WHERE id=?", (self.clock(), r["id"]))
                t = threading.Thread(target=self._run_job, args=(dict(r),), daemon=True)
                self.threads[r["id"]] = t
                t.start()

    def _run_job(self, job):
        api = JobApi(self, job["id"], job["workspace"])
        try:
            res = self.runtime.run(job, api)
        except Exception as e:
            res = {"status": "failed", "error": f"runtime error: {type(e).__name__}: {str(e)[:200]}"}
        st = res.get("status", "done")
        if job["id"] in self.stops and st == "done":
            st = "stopped"
        if not self.running and st != "done":
            return  # shutting down: stay resumable
        self.store.q("UPDATE jobs SET status=?, finished_at=?, report=?, error=?, usage=? WHERE id=?",
                     (st, self.clock(), str(res.get("report", ""))[:100000], str(res.get("error", ""))[:2000], json.dumps(res.get("usage", {})), job["id"]))
        self.store.event(job["id"], "finished", status=st)
        self.store.audit("job_end", job=job["id"], status=st)
        self.stops.discard(job["id"])

    def shutdown(self):
        self.running = False
        with self.cv:
            self.cv.notify_all()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            req = json.loads(self.rfile.readline(262144))
        except ValueError:
            self.wfile.write(b'{"ok":false,"error":"bad_json"}\n')
            return
        self.wfile.write((json.dumps(self.server.manager.handle(req), ensure_ascii=False, default=str) + "\n").encode())


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def make_server(mgr, sock_path, mode=0o666):
    if os.path.exists(sock_path):
        os.unlink(sock_path)
    srv = Server(sock_path, Handler)
    os.chmod(sock_path, mode)
    srv.manager = mgr
    return srv


def load_or_create(secret_dir, run_dir):
    os.makedirs(secret_dir, mode=0o700, exist_ok=True)
    os.makedirs(run_dir, mode=0o755, exist_ok=True)
    tpath, kpath = os.path.join(secret_dir, "totp.secret"), os.path.join(run_dir, "manager.key")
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
    if uid and uid.isdigit():
        os.chown(kpath, int(uid), -1)
    return open(tpath).read().strip(), base64.b64decode(open(kpath, "rb").read().strip()), new


def main(argv):
    secret_dir = os.environ.get("KATIX_MGR_DIR", "/srv/katix-secrets/manager")
    run_dir = os.environ.get("KATIX_RUN_DIR", "/srv/katix-secrets/run")
    cmd = argv[1] if len(argv) > 1 else "serve"
    secret, key, new = load_or_create(secret_dir, run_dir)
    if cmd == "init":
        print("Manager TOTP secret (add as a THIRD entry 'Katix manager' in your authenticator app):")
        print(secret)
        print(f"otpauth://totp/Katix%20manager?secret={secret}&issuer=Katix")
        return 0
    if cmd == "serve":
        if os.environ.get("KATIX_MGR_RUNTIME", "claude") == "fake":      # tests only (e2e)
            rt = None
        else:
            from runtime import RealRuntime
            extra = {k: os.environ[k] for k in ("CLAUDE_CODE_OAUTH_TOKEN",) if os.environ.get(k)}   # subscription token from the unit's EnvironmentFile
            holder = {}
            rt = RealRuntime(claude_bin=os.environ.get("KATIX_CLAUDE_BIN", "claude"), env_extra=extra,
                             model_for=lambda role: holder["m"].policy.p["model_" + role] if "m" in holder else "")
        mgr = Manager(secret_dir, key, secret, runtime=rt, work_root=os.environ.get("KATIX_WORK_ROOT"))
        if rt is not None:
            holder["m"] = mgr
            import sandbox as SB
            wr = mgr.policy.p["work_root"]
            os.makedirs(wr, exist_ok=True)
            mgr.sandbox_check = lambda: SB.selfcheck(wr)      # every job start re-proves the sandbox works (cheap); refuses otherwise
        srv = make_server(mgr, os.path.join(run_dir, "manager.sock"))
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            mgr.shutdown()
        return 0
    if cmd == "enroll-reset":
        try:
            os.unlink(os.path.join(secret_dir, "enroll.shown"))
        except FileNotFoundError:
            pass
        print("enrolment re-issued: the owner can show the manager secret once more in Settings -> Account")
        return 0
    print("usage: katix_manager.py init|serve|enroll-reset")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
