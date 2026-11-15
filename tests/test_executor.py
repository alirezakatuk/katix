"""Adversarial tests of the REAL executor code (executor/katix_executor.py) with an injected fake runner and clock."""
import json, os, socket, sys, threading, time, uuid
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "executor"))
import katix_executor as X  # noqa

KEY = b"k" * 32
TSEC = "JBSWY3DPEHPK3PXP"


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture()
def ex(tmp_path):
    calls = []

    def runner(argv, timeout=60):
        calls.append(argv)
        return 0, "ok output password=hunter2 end"

    clock = Clock()
    e = X.Executor(str(tmp_path), KEY, TSEC, runner=runner, clock=clock)
    e.calls, e.clock_obj = calls, clock
    return e


def call(e, op, args=None, key=KEY, ts=None, nonce=None):
    args = args or {}
    ts = e.clock() if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    return e.handle({"op": op, "args": args, "ts": ts, "nonce": nonce, "mac": X.sign(key, ts, nonce, op, args)})


def code(e, bump=0):
    """A TOTP code for the executor's current clock; bump moves to another 30 s step."""
    e.clock_obj.t += 30 * bump
    return X.totp_at(TSEC, e.clock())


def approve_low(e, pid):
    h = e.state["pending"][pid]["hash"]
    return call(e, "approve", {"id": pid, "proof": {"attest": X.attest(KEY, pid, h)}})


# ---- request authentication
def test_bad_mac_stale_and_replay_rejected(ex):
    assert call(ex, "ping")["ok"]
    assert call(ex, "ping", key=b"x" * 32)["error"] == "bad_mac"
    assert call(ex, "ping", ts=ex.clock() - 100)["error"] == "stale"
    n = "n" * 12
    assert call(ex, "ping", nonce=n)["ok"] and call(ex, "ping", nonce=n)["error"] == "replay"
    req = {"op": "run_read", "args": {"action": "docker_ps", "params": {}}, "ts": ex.clock(), "nonce": "z" * 12}
    req["mac"] = X.sign(KEY, req["ts"], req["nonce"], "run_read", {"action": "uptime", "params": {}})   # MAC for different args
    assert ex.handle(req)["error"] == "bad_mac"


# ---- allow-list and injection
@pytest.mark.parametrize("bad", ["a;rm -rf /", "$(id)", "x y", "a\nb", "../etc", "-rf", "", "a" * 80, "`id`", "a|b", "a&&b"])
def test_shell_metacharacters_and_odd_names_refused(ex, bad):
    r = call(ex, "run_read", {"action": "docker_health", "params": {"container": bad}})
    assert r["ok"] is False and r["error"] == "bad_params" and ex.calls == []


def test_unknown_action_extra_and_missing_params_refused(ex):
    assert call(ex, "run_read", {"action": "rm_rf", "params": {}})["error"] == "unknown_or_disabled_action"
    assert call(ex, "run_read", {"action": "docker_ps", "params": {"x": 1}})["error"] == "bad_params"
    assert call(ex, "run_read", {"action": "docker_logs", "params": {"container": "a"}})["error"] == "bad_params"
    assert call(ex, "run_read", {"action": "docker_logs", "params": {"container": "a", "lines": 99999}})["error"] == "bad_params"
    assert call(ex, "run_read", {"action": "docker_logs", "params": {"container": "a", "lines": True}})["error"] == "bad_params"
    assert call(ex, "nonexistent_op")["error"] == "unknown_op" and call(ex, "_exec")["error"] == "unknown_op"


def test_read_runs_without_approval_uses_argv_and_redacts(ex):
    r = call(ex, "run_read", {"action": "docker_logs", "params": {"container": "web-1", "lines": 5}})
    assert r["ok"] and ex.calls == [["docker", "logs", "--tail", "5", "web-1"]]
    assert "hunter2" not in r["data"]["output"] and "[REDACTED]" in r["data"]["output"]


def test_caller_cannot_run_mutating_action_as_read(ex):
    for a, p in (("docker_restart", {"container": "web-1"}), ("restart_own_container", {"container": "katix-app-1"}), ("deploy", {"project": "p"})):
        assert call(ex, "run_read", {"action": a, "params": p})["error"] in ("not_read", "unknown_recipe")
    assert ex.calls == []


def test_read_actions_cannot_be_proposed_and_risk_is_decided_by_executor(ex):
    assert call(ex, "propose", {"action": "docker_ps", "params": {}})["error"] == "is_read"
    r = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}, "risk": "read"})  # caller-supplied risk ignored
    assert r["data"]["risk"] == "risky"


# ---- low risk
def test_low_only_for_own_containers_and_needs_attestation(ex):
    assert call(ex, "propose", {"action": "restart_own_container", "params": {"container": "other-1"}})["error"] == "not_own_container"
    p = call(ex, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    assert p["risk"] == "low" and p["preview"] == "docker restart katix-app-1"
    assert call(ex, "approve", {"id": p["id"]})["error"] == "bad_attest"
    assert call(ex, "approve", {"id": p["id"], "proof": {"attest": "00" * 32}})["error"] == "bad_attest"
    assert ex.calls == []
    r = approve_low(ex, p["id"])
    assert r["ok"] and r["data"]["status"] == "executed" and ex.calls == [["docker", "restart", "katix-app-1"]]
    assert approve_low(ex, p["id"])["error"] == "not_pending"      # single use
    assert len(ex.calls) == 1


def test_attestation_is_bound_to_the_approval_id(ex):
    a = call(ex, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    b = call(ex, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    h = ex.state["pending"][a["id"]]["hash"]
    r = call(ex, "approve", {"id": b["id"], "proof": {"attest": X.attest(KEY, a["id"], h)}})
    assert r["error"] == "bad_attest" and ex.calls == []


# ---- risky
def test_risky_requires_executor_totp_and_totp_is_single_use(ex):
    p1 = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    assert call(ex, "approve", {"id": p1["id"]})["error"] == "bad_totp"
    assert call(ex, "approve", {"id": p1["id"], "proof": {"totp": "123456"}})["error"] == "bad_totp"
    assert call(ex, "approve", {"id": p1["id"], "proof": {"attest": X.attest(KEY, p1["id"], p1["hash"])}})["error"] == "bad_totp"  # app attestation is not enough
    assert ex.calls == []
    c = code(ex)
    assert call(ex, "approve", {"id": p1["id"], "proof": {"totp": c}})["data"]["status"] == "executed"
    assert ex.calls == [["docker", "restart", "web-1"]]
    p2 = call(ex, "propose", {"action": "docker_stop", "params": {"container": "web-1"}})["data"]
    assert call(ex, "approve", {"id": p2["id"], "proof": {"totp": c}})["error"] == "bad_totp"      # same code replayed for another approval
    assert call(ex, "approve", {"id": p2["id"], "proof": {"totp": code(ex, 2)}})["ok"]


def test_totp_of_the_web_app_would_not_work_executor_secret_is_separate(ex):
    other = X.totp_at("MFRGGZDFMZTWQ2LK", ex.clock())     # any other secret
    p = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": other}})["error"] == "bad_totp"


def test_params_cannot_be_swapped_at_approval(ex):
    p = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    r = call(ex, "approve", {"id": p["id"], "action": "docker_stop", "params": {"container": "db-1"}, "proof": {"totp": code(ex)}})
    assert r["ok"] and ex.calls == [["docker", "restart", "web-1"]]          # the stored proposal ran, not the swapped one


def test_pending_state_tampered_on_disk_is_caught_by_hash(ex):
    p = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    ex.state["pending"][p["id"]]["params"] = {"container": "db-1"}           # attacker edits stored params
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex)}})["error"] == "hash_mismatch"
    assert ex.calls == []


def test_expiry(ex):
    p = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    ex.clock_obj.t += 601
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex)}})["error"] == "not_pending"
    assert ex.state["pending"][p["id"]]["status"] == "expired" and ex.calls == []


def test_deny_and_unknown_ids(ex):
    p = call(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]
    assert call(ex, "deny", {"id": p["id"]})["data"]["status"] == "denied"
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex)}})["error"] == "not_pending"
    assert call(ex, "approve", {"id": "ffffffff"})["error"] == "unknown_approval"


def test_failed_command_is_reported_and_not_retried(tmp_path):
    e = X.Executor(str(tmp_path), KEY, TSEC, runner=lambda a, t=60: (1, "boom"), clock=Clock())
    e.clock_obj = e.clock
    p = call(e, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    r = approve_low(e, p["id"])
    assert r["data"]["status"] == "failed" and approve_low(e, p["id"])["error"] == "not_pending"


# ---- policy (security-critical)
def test_policy_cannot_be_changed_without_executor_totp(ex):
    for ch in ({"disabled_actions": []}, {"own_containers": ["web-1"]}, {"approval_expiry_s": 3600},
               {"deploy_recipes": {"x": {"steps": [["rm", "-rf", "/"]]}}}):
        assert call(ex, "policy_set", {"changes": ch})["error"] == "bad_totp"
        assert call(ex, "policy_set", {"changes": ch, "proof": {"attest": X.attest(KEY, "x", "y")}})["error"] == "bad_totp"
    assert ex.policy() == X.DEFAULT_POLICY
    assert call(ex, "propose", {"action": "restart_own_container", "params": {"container": "web-1"}})["error"] == "not_own_container"


def test_policy_set_with_totp_validates_and_is_audited(ex):
    assert call(ex, "policy_set", {"changes": {"approval_expiry_s": 5}, "proof": {"totp": code(ex)}})["error"] == "bad_policy"
    assert call(ex, "policy_set", {"changes": {"bogus": 1}, "proof": {"totp": code(ex, 2)}})["error"] == "bad_policy"
    r = call(ex, "policy_set", {"changes": {"approval_expiry_s": 120, "deploy_recipes": {"site": {"steps": [["git", "pull"], ["docker", "compose", "up", "-d"]]}}},
                                "proof": {"totp": code(ex, 2)}})
    assert r["ok"] and ex.policy()["approval_expiry_s"] == 120
    p = call(ex, "propose", {"action": "deploy", "params": {"project": "site"}})["data"]
    assert p["risk"] == "risky" and "git pull ; docker compose up -d" == p["preview"]
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex, 2)}})["data"]["status"] == "executed"
    assert ex.calls == [["git", "pull"], ["docker", "compose", "up", "-d"]]
    assert any(e["event"] == "policy_changed" for e in call(ex, "audit")["data"]["entries"])


def test_deploy_unknown_recipe_and_disabled_actions(ex):
    assert call(ex, "propose", {"action": "deploy", "params": {"project": "nope"}})["error"] == "unknown_recipe"
    call(ex, "policy_set", {"changes": {"disabled_actions": ["docker_stop"]}, "proof": {"totp": code(ex)}})
    assert call(ex, "propose", {"action": "docker_stop", "params": {"container": "a"}})["error"] == "unknown_or_disabled_action"


def test_risk_raised_after_proposal_demands_stronger_proof(ex):
    p = call(ex, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    call(ex, "policy_set", {"changes": {"risk_overrides": {"restart_own_container": "risky"}}, "proof": {"totp": code(ex)}})
    assert approve_low(ex, p["id"])["error"] == "bad_totp"          # attestation no longer enough
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex, 2)}})["ok"]


def test_policy_change_revalidates_pending(ex):
    p = call(ex, "propose", {"action": "docker_stop", "params": {"container": "a"}})["data"]
    call(ex, "policy_set", {"changes": {"disabled_actions": ["docker_stop"]}, "proof": {"totp": code(ex)}})
    assert call(ex, "approve", {"id": p["id"], "proof": {"totp": code(ex, 2)}})["error"] == "unknown_or_disabled_action"
    assert ex.calls == []


# ---- panic
def test_panic_blocks_mutations_and_off_needs_totp(ex):
    assert call(ex, "panic", {"on": True})["data"]["panic"] is True
    assert call(ex, "propose", {"action": "docker_restart", "params": {"container": "a"}})["error"] == "panic"
    assert call(ex, "run_read", {"action": "uptime", "params": {}})["ok"]                      # reads still work
    assert call(ex, "panic", {"on": False})["error"] == "bad_totp"
    assert call(ex, "panic", {"on": False, "proof": {"totp": code(ex)}})["data"]["panic"] is False


def test_panic_blocks_already_pending_approval(ex):
    p = call(ex, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    call(ex, "panic", {"on": True})
    assert approve_low(ex, p["id"])["error"] == "panic" and ex.calls == []


# ---- audit, persistence
def test_audit_chain_and_tamper_detection(ex, tmp_path):
    call(ex, "propose", {"action": "docker_restart", "params": {"container": "a"}})
    call(ex, "run_read", {"action": "uptime", "params": {}})
    assert call(ex, "audit")["data"]["chain_ok"] is True
    path = os.path.join(str(tmp_path), "audit.log")
    txt = open(path).read().replace('"uptime"', '"uptimf"', 1)
    open(path, "w").write(txt)
    assert call(ex, "audit")["data"]["chain_ok"] is False


def test_state_survives_restart(tmp_path):
    e1 = X.Executor(str(tmp_path), KEY, TSEC, runner=lambda a, t=60: (0, "x"), clock=Clock())
    e1.clock_obj = e1.clock
    p = call(e1, "propose", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["data"]
    e2 = X.Executor(str(tmp_path), KEY, TSEC, runner=lambda a, t=60: (0, "x"), clock=e1.clock)
    assert [i["id"] for i in call(e2, "list")["data"]["items"]] == [p["id"]]
    assert approve_low(e2, p["id"])["data"]["status"] == "executed"
    e3 = X.Executor(str(tmp_path), KEY, TSEC, runner=lambda a, t=60: (0, "x"), clock=e1.clock)
    assert approve_low(e3, p["id"])["error"] == "not_pending"           # consumed state persisted


def test_used_totp_step_persists_across_restart(tmp_path):
    clock = Clock()
    mk = lambda: X.Executor(str(tmp_path), KEY, TSEC, runner=lambda a, t=60: (0, "x"), clock=clock)
    e1 = mk(); e1.clock_obj = clock
    p = call(e1, "propose", {"action": "docker_restart", "params": {"container": "a"}})["data"]
    c = X.totp_at(TSEC, clock())
    assert call(e1, "approve", {"id": p["id"], "proof": {"totp": c}})["ok"]
    e2 = mk(); e2.clock_obj = clock
    p2 = call(e2, "propose", {"action": "docker_restart", "params": {"container": "a"}})["data"]
    assert call(e2, "approve", {"id": p2["id"], "proof": {"totp": c}})["error"] == "bad_totp"


# ---- real unix socket round trip
def test_unix_socket_server_roundtrip(tmp_path):
    e = X.Executor(str(tmp_path / "st"), KEY, TSEC, runner=lambda a, t=60: (0, "up 3 days"))
    sock = str(tmp_path / "e.sock")
    srv = X.make_server(e, sock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        def rpc(op, args):
            ts, n = time.time(), uuid.uuid4().hex
            s = socket.socket(socket.AF_UNIX); s.connect(sock)
            s.sendall((json.dumps({"op": op, "args": args, "ts": ts, "nonce": n, "mac": X.sign(KEY, ts, n, op, args)}) + "\n").encode())
            data = s.makefile().readline(); s.close()
            return json.loads(data)
        assert rpc("run_read", {"action": "uptime", "params": {}})["data"]["output"] == "up 3 days"
        assert oct(os.stat(sock).st_mode & 0o777) == "0o666"
        s = socket.socket(socket.AF_UNIX); s.connect(sock); s.sendall(b"not json\n")
        assert json.loads(s.makefile().readline())["error"] == "bad_json"
    finally:
        srv.shutdown(); srv.server_close()


def test_key_and_totp_files_created_with_private_modes(tmp_path):
    secret, key, new = X.load_or_create(str(tmp_path / "s"), str(tmp_path / "r"))
    assert new and len(key) == 32
    assert oct(os.stat(tmp_path / "s" / "totp.secret").st_mode & 0o777) == "0o600"
    assert oct(os.stat(tmp_path / "r" / "link.key").st_mode & 0o777) == "0o640"
    assert X.load_or_create(str(tmp_path / "s"), str(tmp_path / "r"))[:2] == (secret, key)


def test_python_310_compatible_syntax():
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..", "executor", "katix_executor.py")).read()
    ast.parse(src, feature_version=(3, 10))


def test_risk_overrides_can_only_raise_never_lower(ex):
    # lowering attempts, each with a VALID executor TOTP, are refused at policy_set
    for ov in ({"docker_restart": "low"}, {"docker_restart": "read"}, {"deploy": "low"}, {"restart_own_container": "read"},
               {"docker_stop": "read"}, {"systemd_restart": "low"}, {"docker_ps": "read"}, {"docker_ps": "bogus"}):
        r = call(ex, "policy_set", {"changes": {"risk_overrides": ov}, "proof": {"totp": code(ex, 2)}})
        assert r["error"] == "bad_policy", ov
    assert ex.policy()["risk_overrides"] == {}
    # even if a lowering override is injected into the state file directly, risk_of ignores it (defence in depth)
    ex.state["policy"]["risk_overrides"] = {"docker_restart": "read", "restart_own_container": "read", "deploy": "low"}
    assert ex.risk_of("docker_restart") == "risky" and ex.risk_of("restart_own_container") == "low" and ex.risk_of("deploy") == "risky"
    assert call(ex, "run_read", {"action": "docker_restart", "params": {"container": "web-1"}})["error"] == "not_read"
    assert call(ex, "run_read", {"action": "restart_own_container", "params": {"container": "katix-app-1"}})["error"] == "not_read"
    ex.state["policy"]["risk_overrides"] = {}
    # raising is allowed (read -> low, low -> risky) and takes effect
    assert call(ex, "policy_set", {"changes": {"risk_overrides": {"restart_own_container": "risky", "docker_ps": "low"}}, "proof": {"totp": code(ex, 2)}})["ok"]
    assert ex.risk_of("restart_own_container") == "risky" and ex.risk_of("docker_ps") == "low"
    assert call(ex, "run_read", {"action": "docker_ps", "params": {}})["error"] == "not_read"          # now needs an approval
