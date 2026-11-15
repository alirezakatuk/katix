"""Self-update pipeline against a fake host (scripted runner): happy path, failing tests/build/smoke -> rollback, migration ran, backup bad, security gate."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
import release as RL  # noqa


class Host:
    def __init__(self, **kw):
        self.cmds, self.tag, self.schema, self.fail = [], "old", 5, set(kw.get("fail", []))
        self.diff_files, self.migrate_on_switch, self.backup_ok, self.healthy_for = kw.get("files", ["app/x.py"]), kw.get("migrate", False), kw.get("backup_ok", True), kw.get("healthy_for", {"old", "new"})
        self.images = kw.get("images", ["dev", "old", "a1", "a2", "a3", "a4", "a5", "a6"])

    def __call__(self, argv, cwd=None, env=None, timeout=0):
        self.cmds.append((argv, (env or {}).get("KATIX_TAG")))
        a = " ".join(argv)
        if "diff" in argv and "--name-only" in argv:
            return 0, "\n".join(self.diff_files)
        if "diff" in argv:
            return 0, " 1 file changed"
        if "fetch" in argv:
            return 0, ""
        if argv[0] == "./run-tests.sh":
            return (1, "FAILED") if "tests" in self.fail else (0, "ok")
        if argv[0] == "./e2e.sh":
            return (1, "FAILED") if "e2e" in self.fail else (0, "ok")
        if "build" in argv and argv[0] == "docker":
            return (1, "boom") if "build" in self.fail else (0, "built")
        if argv[:2] == ["docker", "inspect"] and "{{.Config.Image}}" in a:
            return 0, "katix-app:" + self.tag
        if argv[:2] == ["docker", "inspect"]:
            return 0, "healthy" if self.tag in self.healthy_for else "unhealthy"
        if "katix.admin schema" in a:
            return 0, str(self.schema)
        if "katix.admin backup" in a:
            return 0, "noise\n" + json.dumps({"name": "b1.db.gz", "restorable": self.backup_ok, "schema": self.schema})
        if "katix.admin smoke" in a:
            return (1, "{}") if "smoke" in self.fail else (0, "{}")
        if argv[:3] == ["docker", "compose", "-p"] and "up" in argv:
            self.tag = env["KATIX_TAG"]
            if self.migrate_on_switch and self.tag == "new":
                self.schema += 1
            return 0, "up"
        if argv[:2] == ["docker", "images"]:
            return 0, "\n".join(self.images)
        return 0, ""


def rel(host, **kw):
    return RL.Release("/opt/katix", host, sleep=lambda s: None, **kw)


def test_happy_path_order_and_prune():
    h = Host()
    r = rel(h).release("/wt", "new", run_e2e=True, branch="job-1")
    assert r["status"] == "deployed" and r["previous"] == "old" and r["merged"]
    flat = [" ".join(c[0]) for c in h.cmds]
    i = lambda s, nth=0: [n for n, x in enumerate(flat) if s in x][nth]
    assert i("run-tests") < i("e2e") < i("-p katix-build build") < i("katix.admin backup") < i("-p katix up") < i("katix.admin smoke") < i("FETCH_HEAD")
    assert h.tag == "new"
    removed = [c[0][2] for c in h.cmds if c[0][:2] == ["docker", "rmi"]]
    assert removed and all(t.startswith("katix-app:") for t in removed) and "katix-app:dev" not in removed and "katix-app:old" not in removed


def test_tests_fail_nothing_deployed():
    h = Host(fail=["tests"])
    r = rel(h).release("/wt", "new")
    assert r["status"] == "failed" and h.tag == "old" and not any(c[0][:3] == ["docker", "compose", "-p"] and "up" in c[0] for c in h.cmds)


def test_build_fail_and_e2e_fail_and_bad_backup():
    for kw in ({"fail": ["build"]}, {"fail": ["e2e"]}, {"backup_ok": False}):
        h = Host(**kw)
        r = rel(h).release("/wt", "new")
        assert r["status"] == "failed" and h.tag == "old", kw


def test_smoke_fails_rolls_back_automatically():
    h = Host(fail=["smoke"])
    r = rel(h).release("/wt", "new", branch="b")
    assert r["status"] == "rolled_back" and h.tag == "old" and r["backup"] == "b1.db.gz"
    assert not any("merge" in c[0] for c in h.cmds)      # nothing merged


def test_unhealthy_after_switch_rolls_back():
    h = Host(healthy_for={"old"})
    r = rel(h).release("/wt", "new")
    assert r["status"] == "rolled_back" and h.tag == "old"


def test_migration_ran_then_stop_and_ask():
    h = Host(fail=["smoke"], migrate=True)
    r = rel(h).release("/wt", "new")
    assert r["status"] == "needs_owner" and "migration" in r["note"] and h.tag == "old"


def test_rollback_that_does_not_heal_asks_owner():
    h = Host(healthy_for=set())
    assert rel(h).release("/wt", "new")["status"] == "needs_owner"


def test_security_critical_diff_needs_approval_first():
    h = Host(files=["app/katix/core/security.py", "README.md"])
    r = rel(h).release("/wt", "new")
    assert r["status"] == "needs_approval" and r["critical"] == ["app/katix/core/security.py"] and not any(c[0][0] == "./run-tests.sh" for c in h.cmds)
    assert rel(Host(files=["manager/policy.py"])).release("/wt", "new")["status"] == "needs_approval"
    assert rel(Host(files=["executor/katix_executor.py"])).release("/wt", "new")["status"] == "needs_approval"
    assert rel(Host(files=["app/katix/core/security.py"])).release("/wt", "new", security_approved=True)["status"] == "deployed"


def test_disk_guard_and_bad_tag():
    assert rel(Host(), free_gb=lambda: 3).release("/wt", "new")["status"] == "failed"
    for bad in ("../x", "a b", "-rf", "", "a;b"):
        assert rel(Host()).release("/wt", bad)["status"] == "failed"


def test_prune_never_touches_foreign_images():
    h = Host(images=["dev", "old", "new", "x1", "x2", "x3", "x4", "x5", "x6", "x7"])
    rel(h, keep=2).release("/wt", "new")
    for c in h.cmds:
        if c[0][:2] == ["docker", "rmi"]:
            assert c[0][2].startswith("katix-app:")


def test_scripts_the_pipeline_executes_are_critical_and_git_is_hardened():
    for f in ("run-tests.sh", "e2e.sh", "build.sh", "tests/e2e/guard.py", "Dockerfile", "docker-compose.yml"):
        assert rel(Host(files=[f])).release("/wt", "new")["status"] == "needs_approval", f
    h = Host()
    rel(h).release("/wt", "new")
    diffs = [c[0] for c in h.cmds if "diff" in c[0]]
    assert diffs and all("--no-ext-diff" in d and "core.hooksPath=/dev/null" in d.__str__() and "core.fsmonitor=false" in " ".join(d) for d in diffs)
