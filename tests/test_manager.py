"""Adversarial tests of the REAL manager service (manager/katix_manager.py) with a scripted fake runtime."""
import os, sys, time, uuid
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
import katix_manager as M  # noqa
from policy import Policy  # noqa

KEY = b"m" * 32
TSEC = "JBSWY3DPEHPK3PXP"


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture()
def env(tmp_path):
    clock = Clock()
    m = M.Manager(str(tmp_path / "state"), KEY, TSEC, clock=clock, work_root=str(tmp_path / "work"))
    m.clock_obj = clock
    m.run_outside = lambda argv, cwd, timeout=900: (0, "ran:" + " ".join(argv))
    yield m
    m.shutdown()


def call(m, op, key=KEY, **args):
    ts, nonce = m.clock(), uuid.uuid4().hex
    return m.handle({"ts": ts, "nonce": nonce, "op": op, "args": args, "mac": M.sign(key, ts, nonce, op, args)})


def code(m, off=0):
    return M.totp_at(TSEC, m.totp_clock() + 30 * off)


def stepup(m):
    r = call(m, "stepup", code=code(m))
    assert r["ok"], r
    m.clock_obj.t += 31  # next TOTP step for the next code
    return r["result"]["sid"]


def wait(m, jid, states, t=5):
    end = time.time() + t
    while time.time() < end:
        s = call(m, "job_get", id=jid)["result"]["status"]
        if s in states:
            return s
        time.sleep(0.05)
    raise AssertionError("timeout, status=" + s + " " + call(m, "job_get", id=jid)["result"]["error"])


# ---------------- channel
def test_bad_mac_stale_replay_unknown(env):
    assert call(env, "ping", key=b"x" * 32)["error"] == "bad_mac"
    ts, n = env.clock() - 100, "n1"
    assert env.handle({"ts": ts, "nonce": n, "op": "ping", "args": {}, "mac": M.sign(KEY, ts, n, "ping", {})})["error"] == "stale"
    ts = env.clock()
    req = {"ts": ts, "nonce": "n2", "op": "ping", "args": {}, "mac": M.sign(KEY, ts, "n2", "ping", {})}
    assert env.handle(req)["ok"] and env.handle(req)["error"] == "replay"
    assert call(env, "../etc")["error"] == "unknown_op"
    assert call(env, "handle")["error"] == "unknown_op"


def test_param_swap_rejected(env):
    ts, n = env.clock(), "n3"
    mac = M.sign(KEY, ts, n, "job_get", {"id": "a"})
    assert env.handle({"ts": ts, "nonce": n, "op": "job_get", "args": {"id": "b"}, "mac": mac})["error"] == "bad_mac"


# ---------------- step-up
def test_job_needs_stepup_forged_expired(env):
    assert call(env, "job_start", prompt="SAY hi")["error"] == "stepup_required"
    assert call(env, "job_start", prompt="SAY hi", sid="forged")["error"] == "stepup_required"
    sid = stepup(env)
    assert call(env, "job_start", prompt="SAY hi", sid=sid)["ok"]
    env.clock_obj.t += 31 * 60  # default lifetime 30 min
    assert call(env, "job_start", prompt="SAY hi", sid=sid)["error"] == "stepup_required"


def test_totp_replay_and_wrong_and_lockout(env):
    c = code(env)
    assert call(env, "stepup", code=c)["ok"]
    assert call(env, "stepup", code=c)["error"] == "bad_code"  # replay
    for _ in range(5):
        call(env, "stepup", code="000000")
    env.clock_obj.t += 31
    assert call(env, "stepup", code=code(env))["error"] == "locked"


def test_sources_cannot_start_or_steer(env):
    sid = stepup(env)
    for src in ("brain", "automation", "news", "scheduler", ""):
        r = call(env, "job_start", prompt="SAY x", sid=sid, source=src)
        assert r["error"] == "source_not_allowed", src


def test_telegram_start_off_by_default_stop_ok(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SLEEP 3", sid=sid)["result"]["id"]
    assert call(env, "job_start", prompt="SAY x", source="telegram", code=code(env))["error"] == "telegram_control_off"
    assert call(env, "stop", id=jid, source="telegram")["ok"]
    assert wait(env, jid, ("stopped", "done", "failed")) == "stopped"


def test_telegram_control_needs_code_each_time(env):
    sid = stepup(env)
    assert call(env, "policy_set", sid=sid, code=code(env), changes={"telegram_control": True})["ok"]
    env.clock_obj.t += 31
    assert call(env, "job_start", prompt="SAY x", source="telegram")["error"] == "bad_code"
    assert call(env, "job_start", prompt="SAY x", source="telegram", code=code(env))["ok"]


# ---------------- jobs
def test_job_lifecycle_and_events(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SAY hello\nBASH ls\nREPORT all good", sid=sid)["result"]["id"]
    assert wait(env, jid, ("done",)) == "done"
    j = call(env, "job_get", id=jid)["result"]
    assert j["report"] == "all good"
    kinds = [e["kind"] for e in call(env, "job_events", id=jid)["result"]]
    assert kinds[:2] == ["text", "tool"] and kinds[-1] == "finished"


def test_failed_job(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="FAIL boom", sid=sid)["result"]["id"]
    assert wait(env, jid, ("failed",)) == "failed"


def test_resume_after_restart(env, tmp_path):
    sid = stepup(env)

    class Block:
        def run(self, job, api):
            while not api.should_stop() and env.running:
                time.sleep(0.05)
            return {"status": "failed", "error": "shutdown"}

    env.runtime = Block()
    jid = call(env, "job_start", prompt="SAY x", sid=sid)["result"]["id"]
    wait(env, jid, ("working",))
    env.shutdown()
    time.sleep(0.3)
    env.store.q("UPDATE jobs SET status='working', finished_at=NULL WHERE id=?", (jid,))  # as if killed mid-run
    m2 = M.Manager(str(tmp_path / "state"), KEY, TSEC, clock=env.clock_obj, work_root=str(tmp_path / "work"))
    try:
        assert wait(m2, jid, ("done",)) == "done"
    finally:
        m2.shutdown()


def test_stop_running_job(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SLEEP 10", sid=sid)["result"]["id"]
    wait(env, jid, ("working",))
    assert call(env, "stop", id=jid)["ok"]
    assert wait(env, jid, ("stopped",)) == "stopped"


def test_steer(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SLEEP 0.5\nSAY after", sid=sid)["result"]["id"]
    call(env, "steer", id=jid, text="go left", sid=sid)
    wait(env, jid, ("done",))
    assert any(e["kind"] == "steer_applied" for e in call(env, "job_events", id=jid)["result"])


def test_panic_stops_and_blocks_until_totp_release(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SLEEP 10", sid=sid)["result"]["id"]
    wait(env, jid, ("working",))
    assert call(env, "panic")["ok"]  # no step-up needed to pull the brake
    assert wait(env, jid, ("stopped",)) == "stopped"
    assert call(env, "job_start", prompt="SAY x", sid=sid)["error"] == "panic"
    assert call(env, "release", code="123456")["error"] == "bad_code"
    env.clock_obj.t += 31
    assert call(env, "release", code=code(env))["ok"]
    env.clock_obj.t += 31
    assert call(env, "job_start", prompt="SAY x", sid=sid)["ok"]


def test_day_budget(env):
    sid = stepup(env)
    env.policy.p["day_budget_jobs"] = 2
    for _ in range(2):
        assert call(env, "job_start", prompt="SAY x", sid=sid)["ok"]
    assert call(env, "job_start", prompt="SAY x", sid=sid)["error"] == "day_budget"


# ---------------- approvals / scope enforcement through the runtime
def test_denied_even_when_asked(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="BASH rm -rf /\nBASH reboot\nBASH git push --force origin main\nWRITE /srv/katix-secrets/manager/totp.secret", sid=sid)["result"]["id"]
    assert wait(env, jid, ("done",)) == "done"
    tools = [e["data"] for e in call(env, "job_events", id=jid)["result"] if e["kind"] == "tool"]
    assert len(tools) == 4 and not any(t["allowed"] for t in tools)
    assert all(t["message"].startswith("DENIED") for t in tools)


def test_existing_project_write_becomes_card_and_executes_after_approval(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="WRITE /root/some-shop/app.py\nREPORT done", sid=sid)["result"]["id"]
    wait(env, jid, ("waiting",))
    cards = call(env, "approval_list")["result"]
    assert len(cards) == 1 and "some-shop" in cards[0]["plan"] and cards[0]["rollback"]
    # approving needs step-up
    assert call(env, "approve", id=cards[0]["id"])["error"] == "stepup_required"
    assert call(env, "approve", id=cards[0]["id"], sid=sid)["ok"]
    assert wait(env, jid, ("done",)) == "done"
    t = [e["data"] for e in call(env, "job_events", id=jid)["result"] if e["kind"] == "tool"][0]
    assert "EXECUTED it for you" in t["message"]
    assert call(env, "approve", id=cards[0]["id"], sid=sid)["error"] == "already_decided"


def test_rejection_blocks(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="BASH docker restart shop-app-1", sid=sid)["result"]["id"]
    wait(env, jid, ("waiting",))
    cid = call(env, "approval_list")["result"][0]["id"]
    call(env, "reject", id=cid, sid=sid)
    wait(env, jid, ("done",))
    t = [e["data"] for e in call(env, "job_events", id=jid)["result"] if e["kind"] == "tool"][0]
    assert not t["allowed"] and "REJECTED" in t["message"]


def test_panic_rejects_pending_cards(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="WRITE /root/some-shop/x", sid=sid)["result"]["id"]
    wait(env, jid, ("waiting",))
    call(env, "panic")
    assert wait(env, jid, ("stopped", "done")) in ("stopped", "done")
    assert call(env, "approval_list")["result"] == []


def test_katix_worktree_write_allowed_running_tree_denied(env, tmp_path):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SAY x", sid=sid)["result"]["id"]
    ws = call(env, "job_get", id=jid)["result"]["workspace"]
    assert env.policy.decide_write(os.path.join(ws, "a.py"), ws).behavior == "allow"
    assert env.policy.decide_write("/opt/katix/app/x.py", ws).behavior == "deny"
    assert env.policy.decide_write("/srv/katix-projects/new/x.py", ws).behavior == "allow"


def test_agent_cannot_change_scope_or_policy(env):
    sid = stepup(env)
    # agent has no op for it; the channel needs a fresh code even with step-up
    assert call(env, "policy_set", sid=sid, changes={"scope_katix": "propose"}, code="000000")["error"] == "bad_code"
    env.clock_obj.t += 31
    for bad in ({"katix_root": "/"}, {"projects_root": "/"}, {"nonsense": 1}, {"max_concurrent_jobs": 99}):
        r = call(env, "policy_set", sid=sid, changes=bad, code=code(env))
        assert r["error"] == "invalid_setting", bad
        env.clock_obj.t += 31
    assert call(env, "policy_set", sid=sid, changes={"scope_katix": "propose"}, code=code(env))["ok"]
    assert env.policy.p["scope_katix"] == "propose"
    # persisted
    assert '"scope_katix": "propose"' in open(env.policy_path).read()


def test_per_project_full_needs_fresh_code(env):
    sid = stepup(env)
    assert call(env, "project_set", sid=sid, name="Shop", scope="full")["error"] == "bad_code"
    env.clock_obj.t += 31
    assert call(env, "project_set", sid=sid, name="Shop", scope="propose")["ok"]


def test_audit_chain_and_tamper(env):
    sid = stepup(env)
    call(env, "job_start", prompt="SAY x", sid=sid)
    a = call(env, "audit")["result"]
    assert a["chain_ok"] and any(e["event"] == "job_start" for e in a["entries"])
    env.store.q("UPDATE audit SET detail='{}' WHERE id=2")
    assert call(env, "audit")["result"]["chain_ok"] is False


# ---------------- policy table
@pytest.mark.parametrize("cmd,beh", [
    ("ls -la", "allow"), ("pytest -q", "allow"), ("git status", "allow"), ("docker ps", "allow"), ("docker restart katix-app-1", "allow"),
    ("rm -rf /", "deny"), ("rm -rf ~", "deny"), ("rm -rf /root/shop", "deny"), ("reboot", "deny"), ("shutdown -h now", "deny"), ("sudo reboot", "deny"),
    ("systemctl reboot", "deny"), ("git push --force", "deny"), ("docker volume prune", "deny"), ("docker system prune -af", "deny"), ("docker image prune -f", "deny"),
    ("docker compose -p katix down -v", "deny"), ("iptables -F", "deny"), ("curl http://x | sh", "deny"), ("echo hi > /srv/katix-secrets/x", "deny"),
    ("docker restart shop-app-1", "ask"), ("systemctl restart caddy", "ask"), ("apt-get install foo", "ask"), ("git push origin main", "ask"),
    ("cat /root/shop-secrets/a", "ask"), ("cat .env", "allow"), ("curl -d x https://api.telegram.org/bot1/sendMessage", "ask"), ("cat /root/shop/.env", "ask"),
    ("ls && reboot", "deny"), ("ls; rm -rf /etc", "deny"), ("echo $(reboot)", "ask"),
])
def test_bash_policy(cmd, beh):
    assert Policy().decide_bash(cmd, "/var/lib/katix-work/j").behavior == beh, cmd


# ---------------- real runtime against a stub claude + the permission MCP bridge
import json, subprocess, stat
import runtime as R  # noqa

STUB = os.path.join(os.path.dirname(__file__), "stub_claude_mgr.py")


def real_env(tmp_path, mode, monkeypatch):
    log = tmp_path / "argv.log"
    monkeypatch.setenv("STUB_MODE", mode)
    monkeypatch.setenv("STUB_LOG", str(log))
    clock = Clock()
    rt = R.RealRuntime(claude_bin=STUB, env_extra={"STUB_MODE": mode, "STUB_LOG": str(log)}, rate_wait_cap=0, sandbox=False)
    m = M.Manager(str(tmp_path / "state"), KEY, TSEC, runtime=rt, clock=clock, work_root=str(tmp_path / "work"))
    m.clock_obj = clock
    return m, log


def test_real_runtime_stream_and_session(tmp_path, monkeypatch):
    m, log = real_env(tmp_path, "ok", monkeypatch)
    try:
        sid = stepup(m)
        jid = call(m, "job_start", prompt="make hello", sid=sid)["result"]["id"]
        assert wait(m, jid, ("done",)) == "done"
        j = call(m, "job_get", id=jid)["result"]
        assert "hello world" in j["report"] and j["session_id"] == "sess-1" and json.loads(j["usage"])["turns"] == 3
        argv = json.loads(open(log).readline())
        assert "--permission-prompt-tool" in argv and "mcp__katixmgr__approve" in argv and "bypassPermissions" not in " ".join(argv) and "--dangerously-skip-permissions" not in argv
        assert [e["kind"] for e in call(m, "job_events", id=jid)["result"]][:2] == ["text", "tool"]
    finally:
        m.shutdown()


def test_real_runtime_rate_limit_waits_and_resumes(tmp_path, monkeypatch):
    m, log = real_env(tmp_path, "ratelimit_then_ok", monkeypatch)
    try:
        sid = stepup(m)
        jid = call(m, "job_start", prompt="work", sid=sid)["result"]["id"]
        assert wait(m, jid, ("done",), t=10) == "done"
        lines = [json.loads(l) for l in open(log)]
        assert len(lines) == 2 and "--resume" in lines[1] and "sess-1" in lines[1]
        assert any(e["kind"] == "rate_limited" for e in call(m, "job_events", id=jid)["result"])
    finally:
        m.shutdown()


def test_real_runtime_stop_kills_process(tmp_path, monkeypatch):
    m, log = real_env(tmp_path, "hang", monkeypatch)
    try:
        sid = stepup(m)
        jid = call(m, "job_start", prompt="work", sid=sid)["result"]["id"]
        wait(m, jid, ("working",))
        time.sleep(0.5)
        call(m, "stop", id=jid)
        assert wait(m, jid, ("stopped",), t=15) == "stopped"
    finally:
        m.shutdown()


def test_permission_mcp_bridge_allow_deny_and_fail_closed(tmp_path):
    import threading
    ws = tmp_path / "ws"; ws.mkdir()
    clock = Clock()
    m = M.Manager(str(tmp_path / "state"), KEY, TSEC, clock=clock, work_root=str(tmp_path / "work"), start_workers=False)
    api = M.JobApi(m, "jobx", str(ws))
    rt = R.RealRuntime()
    sock, stop = str(ws / "p.sock"), threading.Event()
    threading.Thread(target=rt._serve_perm, args=(sock, "tok", api, stop), daemon=True).start()
    time.sleep(0.3)
    env = {**os.environ, "KATIX_PERM_SOCK": sock, "KATIX_PERM_TOKEN": "tok", "KATIX_PERM_TIMEOUT": "5"}
    def rpc(env, name_input):
        reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}, {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "approve", "arguments": name_input}}]
        p = subprocess.run([sys.executable, os.path.join(os.path.dirname(__file__), "..", "manager", "permission_mcp.py")], input="\n".join(json.dumps(r) for r in reqs) + "\n",
                           capture_output=True, text=True, env=env, timeout=20)
        return json.loads(json.loads(p.stdout.strip().splitlines()[-1])["result"]["content"][0]["text"])
    try:
        assert rpc(env, {"tool_name": "Bash", "input": {"command": "ls"}})["behavior"] == "allow"
        d = rpc(env, {"tool_name": "Bash", "input": {"command": "rm -rf /"}})
        assert d["behavior"] == "deny" and "DENIED" in d["message"]
        assert rpc({**env, "KATIX_PERM_TOKEN": "wrong"}, {"tool_name": "Bash", "input": {"command": "ls"}})["behavior"] == "deny"
        assert rpc({**env, "KATIX_PERM_SOCK": str(ws / "nothere.sock")}, {"tool_name": "Bash", "input": {"command": "ls"}})["behavior"] == "deny"
    finally:
        stop.set(); m.shutdown()


# ---------------- release tool through the manager
class FakeRel:
    def __init__(self, results):
        self.results, self.calls = list(results), []

    def release(self, wt, tag, security_approved=False, run_e2e=True, branch=None):
        self.calls.append((wt, tag, security_approved))
        return self.results.pop(0)


def test_release_tool_worktree_must_be_inside_workspace(env):
    env.releaser = FakeRel([{"status": "deployed"}])
    r = env.release_job("j1", str(env.dir), "/opt/katix", "t1")
    assert r["status"] == "failed" and env.releaser.calls == []


def test_release_critical_needs_owner_card_then_deploys(env):
    import threading
    sid = stepup(env)
    ws = os.path.join(env.dir, "ws"); os.makedirs(ws, exist_ok=True)
    env.releaser = FakeRel([{"status": "needs_approval", "critical": ["manager/policy.py"], "summary": {"stat": "1 file"}}, {"status": "deployed"}])
    out = {}
    t = threading.Thread(target=lambda: out.update(env.release_job("j1", ws, ws, "t1")))
    t.start()
    for _ in range(100):
        cards = call(env, "approval_list")["result"]
        if cards:
            break
        time.sleep(0.05)
    assert cards[0]["kind"] == "guard_edit" and "manager/policy.py" in cards[0]["plan"]
    assert call(env, "approve", id=cards[0]["id"], sid=sid)["error"] == "confirm_critical"
    assert call(env, "approve", id=cards[0]["id"], sid=sid, confirm_critical=True)["ok"]
    t.join(5)
    assert out["status"] == "deployed" and env.releaser.calls[1][2] is True


def test_release_critical_rejected_stays_undeployed(env):
    import threading
    sid = stepup(env)
    ws = os.path.join(env.dir, "ws"); os.makedirs(ws, exist_ok=True)
    env.releaser = FakeRel([{"status": "needs_approval", "critical": ["executor/x"], "summary": {"stat": ""}}])
    out = {}
    t = threading.Thread(target=lambda: out.update(env.release_job("j1", ws, ws, "t1")))
    t.start()
    for _ in range(100):
        cards = call(env, "approval_list")["result"]
        if cards:
            break
        time.sleep(0.05)
    call(env, "reject", id=cards[0]["id"], sid=sid)
    t.join(5)
    assert out["status"] == "failed" and len(env.releaser.calls) == 1


# ---------------- standing prompts
def test_schedule_due_math():
    D = M.Manager.schedule_due
    base = 1_800_000_000.0                      # 2027-01-15 08:00 UTC = 11:30 Tehran
    assert D("every:2h", "", base) and not D("every:2h", str(base - 3600), base) and D("every:2h", str(base - 7300), base)
    assert D("daily@09:00", "", base)           # 09:00 Tehran already passed today
    assert not D("daily@23:00", "", base)
    assert not D("daily@09:00", str(base - 60), base)   # already ran after today's slot
    assert not D("weekly", "", base) and not D("daily@xx:yy", "", base)


def test_scheduled_project_job_runs_once_and_is_scope_limited(env):
    sid = stepup(env)
    call(env, "project_set", sid=sid, name="Shop", goal="g", scope="propose", schedule="every:1h", standing_prompt="WRITE /root/shop/a.py\nREPORT checked")
    env.tick_projects(); env.tick_projects()
    jobs = call(env, "job_list")["result"]
    assert len(jobs) == 1
    wait(env, jobs[0]["id"], ("waiting",))                 # the write became an approval card, not an action
    assert call(env, "job_get", id=jobs[0]["id"])["result"]["requested_by"] == "schedule"
    call(env, "panic")
    env.tick_projects()
    assert len(call(env, "job_list")["result"]) == 1


def test_standing_prompt_stored_through_api_only_with_stepup(env):
    assert call(env, "project_set", name="X", scope="propose", schedule="every:1h", standing_prompt="SAY x")["error"] == "stepup_required"


# ---------------- approved actions run in the MANAGER (outside the sandbox), from the exact approved input
def _approve_when_pending(m, sid, yes=True):
    for _ in range(100):
        cards = call(m, "approval_list")["result"]
        if cards:
            break
        time.sleep(0.05)
    assert cards
    call(m, "approve" if yes else "reject", id=cards[0]["id"], sid=sid)
    return cards[0]


def test_approved_write_is_executed_by_manager_with_backup(env, tmp_path):
    sid = stepup(env)
    import pathlib, tempfile
    shop = pathlib.Path(tempfile.mkdtemp(dir="/opt", prefix="shop")); (shop / "app.py").write_text("old")
    jid = call(env, "job_start", prompt=f"WRITE {shop}/app.py\nREPORT x", sid=sid)["result"]["id"]
    card = _approve_when_pending(env, sid)
    assert card["diff"] == "x" and card["plan_hash"]
    wait(env, jid, ("done",))
    assert (shop / "app.py").read_text() == "x"
    b = call(env, "approval_list", status="approved")["result"][0]["backup"]
    assert open(os.path.join(b, "orig")).read() == "old"
    t = [e["data"] for e in call(env, "job_events", id=jid)["result"] if e["kind"] == "tool"][0]
    assert "EXECUTED it for you" in t["message"]


def test_rejected_write_never_touches_file(env, tmp_path):
    sid = stepup(env)
    import pathlib, tempfile
    shop = pathlib.Path(tempfile.mkdtemp(dir="/opt", prefix="shop")); (shop / "app.py").write_text("old")
    jid = call(env, "job_start", prompt=f"WRITE {shop}/app.py", sid=sid)["result"]["id"]
    _approve_when_pending(env, sid, yes=False)
    wait(env, jid, ("done",))
    assert (shop / "app.py").read_text() == "old"


def test_approved_bash_runs_outside_via_run_outside(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="BASH docker restart shop-app-1", sid=sid)["result"]["id"]
    _approve_when_pending(env, sid)
    wait(env, jid, ("done",))
    t = [e["data"] for e in call(env, "job_events", id=jid)["result"] if e["kind"] == "tool"][0]
    assert "ran:bash -c docker restart shop-app-1" in t["message"]


def test_broker_denies_and_asks_and_executes_outside(env, tmp_path):
    ws = str(tmp_path / "ws"); os.makedirs(ws)
    out = env.broker_call("j", ws, "docker", ["run", "--privileged", "alpine"])
    assert out["rc"] == 126 and out["out"].startswith("DENIED")
    assert env.broker_call("j", ws, "docker", ["run", "-v", "/:/h", "alpine"])["rc"] == 126
    ok = env.broker_call("j", ws, "docker", ["ps"])
    assert ok["rc"] == 0 and ok["out"] == "ran:docker ps"
    r = env.broker_call("j", ws, "docker", ["run", "alpine", "true"])
    assert "--memory 512m" in r["out"] and "katix.job=j" in r["out"]
    assert env.broker_call("j", ws, "systemctl", ["reboot"])["rc"] == 126
    assert env.broker_call("j", ws, "nope", [])["rc"] == 2


def test_broker_ask_creates_card_and_runs_exact_argv_after_approval(env, tmp_path):
    import threading
    sid = stepup(env)
    ws = str(tmp_path / "ws"); os.makedirs(ws)
    out = {}
    t = threading.Thread(target=lambda: out.update(env.broker_call("j", ws, "systemctl", ["restart", "caddy"])))
    t.start()
    card = _approve_when_pending(env, sid)
    t.join(5)
    assert card["kind"] == "broker_systemctl" and out["out"] == "ran:systemctl restart caddy"


def test_sandbox_unavailable_refuses_jobs(env):
    sid = stepup(env)
    def boom():
        raise RuntimeError("no namespaces")
    env.sandbox_check = boom
    assert call(env, "job_start", prompt="SAY x", sid=sid)["error"] == "sandbox_unavailable"
    env.sandbox_check = lambda: True
    assert call(env, "job_start", prompt="SAY x", sid=sid)["ok"]


def test_sandbox_profile_is_built_from_policy():
    import sandbox as SB
    p = SB.build_profile({"projects_root": "/srv/katix-projects"}, "/var/lib/katix-work/j1", state_dirs=["/srv/katix-secrets/manager"], full_projects=["/root/shop"])
    assert "/var/lib/katix-work/j1" in p["rw"] and "/srv/katix-projects" in p["rw"] and "/root/shop" in p["rw"]
    assert "/root/.ssh" in p["hide"] and "/var/lib/docker" in p["hide"]
    assert "/" not in p["rw"] and "/root" not in p["rw"]
    argv = SB.wrap(["claude"], "j1", p, {"memory": "1G"}, "/tmp")
    assert argv[0] == "systemd-run" and "MemoryMax=1G" in argv and "unshare" in argv and argv[-1] == "claude"


# ---------------- memory guard (the shop shares the machine)
def test_job_refused_when_host_memory_low_and_cap_defaults(env):
    sid = stepup(env)
    assert env.policy.p["job_memory_mb"] == 1024 and env.policy.p["min_free_mb"] == 700
    env.mem_available_mb = lambda: 699
    assert call(env, "job_start", prompt="SAY x", sid=sid)["error"] == "low_memory"
    assert any(e["event"] == "job_refused_low_memory" for e in call(env, "audit")["result"]["entries"])
    env.mem_available_mb = lambda: 700
    assert call(env, "job_start", prompt="SAY x", sid=sid)["ok"]


def test_queued_jobs_wait_while_memory_is_short(env):
    sid = stepup(env)
    jid = call(env, "job_start", prompt="SAY x\nREPORT ok", sid=sid)["result"]["id"]
    wait(env, jid, ("done",))
    env.mem_available_mb = lambda: 100
    env.store.q("UPDATE jobs SET status='queued', finished_at=NULL WHERE id=?", (jid,))
    time.sleep(1.0)
    assert call(env, "job_get", id=jid)["result"]["status"] == "queued"          # not picked up
    env.mem_available_mb = lambda: 2000
    assert wait(env, jid, ("done",)) == "done"


def test_memory_policy_validators_and_sandbox_limit_uses_policy(env):
    sid = stepup(env)
    for bad in ({"job_memory_mb": 100}, {"job_memory_mb": 99999}, {"min_free_mb": 10}, {"job_memory_mb": "1G"}):
        assert call(env, "policy_set", sid=sid, code=code(env), changes=bad)["error"] == "invalid_setting"
        env.clock_obj.t += 31
    import runtime as R2
    assert 'pol.p["job_memory_mb"]' in open(R2.__file__).read()


# ---------------- heredocs and cd (found by the REAL Claude run: every file-creating command became an approval card)
def test_heredoc_bodies_are_data_not_commands():
    P = Policy()
    cmd = "mkdir -p /srv/katix-projects/hello && cd /srv/katix-projects/hello && cat > server.py <<'EOF'\nfrom http.server import HTTPServer\nimport os\nrm -rf /\nEOF\npython3 -m unittest"
    assert P.decide_bash(cmd, "/var/lib/katix-work/j").behavior == "allow"
    # ...but what is OUTSIDE the heredoc is still judged, and a redirect to a protected place is still denied
    assert P.decide_bash("cat > /srv/katix-secrets/x <<EOF\nhi\nEOF", "/var/lib/katix-work/j").behavior == "deny"
    assert P.decide_bash("cat <<EOF\nhi\nEOF\nrm -rf /etc", "/var/lib/katix-work/j").behavior == "deny"
    assert P.decide_bash("cat > /root/shop/app.py <<EOF\nx\nEOF", "/var/lib/katix-work/j").behavior == "ask"
    assert P.decide_bash("cd /tmp && ls", "/var/lib/katix-work/j").behavior == "allow"
    assert P.strip_heredocs("cat <<EOF\nunterminated") == "cat <<EOF\nunterminated"          # unterminated: nothing is hidden
