"""Self-update pipeline (REQ-004 section 4): worktree -> tests -> (e2e) -> image tag -> verified backup -> switch -> smoke -> auto-rollback.
Everything goes through an injected `runner(argv, cwd, env, timeout) -> (rc, output)` so the whole pipeline is testable with a fake host.
Never touches anything but the Katix compose project, its images (katix-app:*) and its data backup."""
import json
import os
import re
import subprocess
import time

# Anything the pipeline itself EXECUTES from the agent-controlled clone is critical too: a changed script there would run outside the sandbox.
CRITICAL_PATHS = ("run-tests.sh", "e2e.sh", "build.sh", "demo.sh", "shots.sh", "host-tests.sh", "tests/e2e/guard.py", "tests/Dockerfile", "tests/host/", "requirements", ".gitattributes", ".gitmodules",
                  "app/katix/core/security.py", "app/katix/core/webauthn.py", "app/katix/core/registry.py", "app/katix/api/passkeys.py", "app/katix/api/manager.py",
                  "app/katix/integrations/", "app/katix/main.py", "executor/", "manager/", "docker-compose", "Dockerfile")
TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,40}$")


def default_runner(argv, cwd=None, env=None, timeout=1800):
    e = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": os.environ.get("HOME", "/root"), **(env or {})}
    try:
        p = subprocess.run(argv, cwd=cwd, env=e, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        return 124, "timeout"


class ReleaseError(Exception):
    pass


class Release:
    def __init__(self, repo="/opt/katix", runner=default_runner, emit=lambda *a, **k: None, keep=5, free_gb=lambda: 99, sleep=time.sleep, project="katix", service_container="katix-app-1", extra_env=None):
        self.repo, self.run, self.emit, self.keep, self.free_gb, self.sleep = repo, runner, emit, keep, free_gb, sleep
        self.project, self.container, self.extra_env = project, service_container, dict(extra_env or {})

    def _ok(self, step, argv, cwd=None, env=None, timeout=1800):
        rc, out = self.run(argv, cwd, {**self.extra_env, **(env or {})}, timeout)
        self.emit("release_step", step=step, rc=rc, tail=out[-600:])
        if rc != 0:
            raise ReleaseError(f"{step} failed (rc={rc})")
        return out

    # git run against the agent-controlled clone must not execute anything from the clone's config (external diff, textconv, fsmonitor, hooks, aliases)
    SAFE_GIT = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "diff.external=", "--no-pager"]

    def diff_summary(self, worktree, base="master"):
        base = self._fetch_base(worktree, base)
        rc, out = self.run(self.SAFE_GIT + ["diff", "--no-ext-diff", "--no-textconv", "--stat", f"{base}...HEAD"], worktree, {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}, 60)
        rc2, names = self.run(self.SAFE_GIT + ["diff", "--no-ext-diff", "--no-textconv", "--name-only", f"{base}...HEAD"], worktree, {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}, 60)
        files = [l for l in names.splitlines() if l.strip()]
        crit = [f for f in files if any(f.startswith(c) for c in CRITICAL_PATHS)]
        return {"files": files, "critical": crit, "stat": out[-1500:]}

    def _fetch_base(self, worktree, base):
        """The base to diff against is the REAL repo's master (not the clone's own idea of it)."""
        self.run(self.SAFE_GIT + ["fetch", "--no-tags", self.repo, f"{base}:refs/katix/base"], worktree, None, 120)
        return "refs/katix/base"

    def current_tag(self):
        rc, out = self.run(["docker", "inspect", "-f", "{{.Config.Image}}", self.container], None, None, 30)
        return out.strip().split(":", 1)[1] if rc == 0 and ":" in out else None

    def healthy(self, tries=30):
        for _ in range(tries):
            rc, out = self.run(["docker", "inspect", "-f", "{{.State.Health.Status}}", self.container], None, None, 30)
            if rc == 0 and out.strip() == "healthy":
                return True
            self.sleep(2)
        return False

    def _switch(self, tag):
        self._ok("switch " + tag, ["docker", "compose", "-p", self.project, "up", "-d", "--no-build", "katix-app"], self.repo, {"KATIX_TAG": tag}, 300)

    def schema(self):
        rc, out = self.run(["docker", "exec", self.container, "python", "-m", "katix.admin", "schema"], None, None, 60)
        return int(out.strip().splitlines()[-1]) if rc == 0 and out.strip().splitlines()[-1].isdigit() else None

    def release(self, worktree, tag, security_approved=False, run_e2e=True, branch=None):
        """Returns {"status": deployed|rolled_back|needs_approval|needs_owner|failed, ...}. Never raises for pipeline failures."""
        if not TAG_RE.match(tag):
            return {"status": "failed", "error": "bad tag"}
        try:
            if self.free_gb() < 8:
                raise ReleaseError("less than 8 GB free disk")
            summ = self.diff_summary(worktree)
            if summ["critical"] and not security_approved:
                return {"status": "needs_approval", "reason": "security-critical files changed", "critical": summ["critical"], "summary": summ}
            self._ok("tests", ["./run-tests.sh"], worktree, None, 1800)
            if run_e2e:
                self._ok("e2e", ["./e2e.sh"], worktree, None, 2400)
            self._ok("build", ["docker", "compose", "-p", self.project + "-build", "build", "katix-app"], worktree, {"KATIX_TAG": tag}, 1800)
            prev = self.current_tag()
            schema_before = self.schema()
            out = self._ok("backup", ["docker", "exec", self.container, "python", "-m", "katix.admin", "backup"], None, None, 300)
            try:
                b = json.loads(out.strip().splitlines()[-1])
            except Exception:
                raise ReleaseError("backup output unreadable")
            if not b.get("restorable"):
                raise ReleaseError("backup failed its restore test")
        except ReleaseError as e:
            return {"status": "failed", "error": str(e), "deployed": False}
        # ---- point of no return: from here a failure triggers rollback
        try:
            self._switch(tag)
            if not self.healthy():
                raise ReleaseError("not healthy after switch")
            self._ok("smoke", ["docker", "exec", self.container, "python", "-m", "katix.admin", "smoke"], None, None, 120)
        except ReleaseError as e:
            self.emit("release_rollback", reason=str(e), to=prev)
            if prev is None:
                return {"status": "needs_owner", "error": str(e), "note": "no previous tag known"}
            try:
                self._switch(prev)
                ok = self.healthy()
            except ReleaseError:
                ok = False
            schema_after = self.schema() if ok else None          # the OLD container reads the shared volume: a migration applied by the new version shows up here
            ran_migration = schema_before is not None and schema_after is not None and schema_after > schema_before
            if not ok:
                return {"status": "needs_owner", "error": str(e), "note": "rollback did not become healthy", "backup": b["name"]}
            if ran_migration:
                return {"status": "needs_owner", "error": str(e), "note": "a migration ran; the data was NOT restored automatically", "backup": b["name"], "rolled_back_to": prev}
            return {"status": "rolled_back", "error": str(e), "rolled_back_to": prev, "backup": b["name"]}
        # ---- success: fast-forward master to the tested commit, tag, prune old images
        merged = True
        if branch:
            # pull the tested commits INTO the real repo (fetch never runs hooks from the clone); ff-only
            rc, out = self.run(["git", "fetch", "--no-tags", worktree, branch], self.repo, None, 120)
            if rc == 0:
                rc, out = self.run(["git", "merge", "--ff-only", "FETCH_HEAD"], self.repo, None, 60)
            merged = rc == 0
            self.emit("release_step", step="merge", rc=rc, tail=out[-300:])
        self._prune_images(tag, prev)
        return {"status": "deployed", "tag": tag, "previous": prev, "backup": b["name"], "merged": merged}

    def _prune_images(self, tag, prev):
        rc, out = self.run(["docker", "images", "katix-app", "--format", "{{.Tag}}"], None, None, 30)
        tags = [t for t in out.split() if t not in ("dev", "<none>") and TAG_RE.match(t)]
        keep = {tag, prev} | set(sorted(tags, reverse=True)[: self.keep])
        for t in tags:
            if t not in keep:
                self.run(["docker", "rmi", "katix-app:" + t], None, None, 60)   # only katix-app:<tag>, never anything else

    def rollback_to(self, tag):
        """Manual: switch back to an earlier image (used by `safe-mode`)."""
        if not TAG_RE.match(tag):
            raise ReleaseError("bad tag")
        self._switch(tag)
        return self.healthy()
