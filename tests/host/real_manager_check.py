#!/usr/bin/env python3
"""REAL Claude Code through the REAL Manager (kernel sandbox + egress proxy + permission bridge) on THROWAWAY dirs/stack (data/realrun, project katixrel, port 8474).
Job 1: hello-world service in a sandbox project (new-projects root). Job 2: a tiny Katix self-change on a branch through the release pipeline on a throwaway stack (tests/e2e stubbed: they
have their own runs; git, docker build, verified backup, switch, health, smoke are REAL). Cheapest model, few turns. Never prints the token. Run: ./host-tests.sh real"""
import json, os, shutil, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for d in ("manager", "shared"):
    sys.path.insert(0, os.path.join(ROOT, d))
import katix_manager as M, runtime as RT, release as RL, sandbox as SB, policy as PO  # noqa

T = os.path.join(ROOT, "data", "realrun")
shutil.rmtree(T, ignore_errors=True)
for d in ("state", "work", "projects", "run", "import"):
    os.makedirs(os.path.join(T, d))
TOKEN = next((l.split("=", 1)[1].strip() for l in open("/srv/katix-secrets/katix.env") if l.startswith("CLAUDE_CODE_OAUTH_TOKEN=")), "")
assert TOKEN, "no token in katix.env"
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:500]), flush=True)


def sh(*a, cwd=None, env=None, check_=True):
    r = subprocess.run(a, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True)
    if check_ and r.returncode:
        raise SystemExit(f"failed: {a}\n{r.stdout}{r.stderr}")
    return r.stdout.strip()


def run_job(mgr, prompt, title, limit):
    jid = mgr._enqueue(prompt, title, "", "web")["id"]
    t0 = time.time()
    while time.time() - t0 < limit:
        j = mgr.store.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if j["status"] in ("done", "failed", "stopped"):
            break
        time.sleep(2)
    j = dict(mgr.store.one("SELECT * FROM jobs WHERE id=?", (jid,)))
    ev = mgr.store.events(jid, 0, 500)
    return j, ev, time.time() - t0


def summarise(ev):
    tools = [f'{e["data"].get("tool")}{"(DENIED)" if e["data"].get("allowed") is False else ""}' for e in ev if e["kind"] == "tool"]
    return tools


key = b"r" * 32
mgr = M.Manager(os.path.join(T, "state"), key, "JBSWY3DPEHPK3PXP", runtime=RT.RealRuntime(claude_bin="/usr/local/bin/claude", env_extra={"CLAUDE_CODE_OAUTH_TOKEN": TOKEN}, sandbox=True),
                work_root=os.path.join(T, "work"))
mgr.policy.p.update(projects_root=os.path.join(T, "projects"), model_manager="haiku", max_turns=25)
mgr.sandbox_check = lambda: SB.selfcheck(os.path.join(T, "work"))
mgr.run_outside = lambda argv, cwd, timeout=900: (1, "not available in this check")           # no host docker/shell for the agent here: the brokered commands are not part of job 1
try:
    SB.selfcheck(os.path.join(T, "work")); check("sandbox canary passes on this host", True)

    # ------------------------------------------------------------------ job 1: hello-world in a sandbox project
    proj = os.path.join(T, "projects", "hello")
    prompt = (f"Create a tiny Python project in the NEW directory {proj} (create it): server.py = a stdlib http.server that answers 'hello' on GET /, "
              f"and test_server.py = a unittest that starts the server on an ephemeral port in a thread and asserts the body is 'hello'. Run the test with python3 -m unittest. "
              f"Then answer with a report of at most two lines: what you built and whether the test passed.")
    j, ev, dt = run_job(mgr, prompt, "hello-world", 420)
    tools = summarise(ev)
    print(f"   job1 status={j['status']} in {dt:.0f}s turns/usage={j['usage']} tools={tools[:14]}", flush=True)
    print("   job1 report:", (j["report"] or j["error"])[:300].replace("\n", " | "), flush=True)
    check("JOB 1 hello-world: finished 'done' through the REAL Claude CLI inside the sandbox + proxy", j["status"] == "done", j["error"] or ev[-3:])
    check("JOB 1: files were created in the sandbox project root", os.path.exists(os.path.join(proj, "server.py")) and os.path.exists(os.path.join(proj, "test_server.py")))
    r = subprocess.run([sys.executable, "-m", "unittest", "-q"], cwd=proj, capture_output=True, text=True, timeout=60)
    check("JOB 1: the produced test really passes when run on the host", r.returncode == 0, r.stderr[-300:])
    check("JOB 1: nothing was denied or refused by the permission layer", not any("DENIED" in t for t in tools), tools)
    aud = mgr.store.audit_tail(200)["entries"]
    check("JOB 1: no egress denials to anything but the agent's own loopback test server (proxy blocks loopback by design)", not any(e["event"] == "net_denied" and e["detail"].get("host") != "127.0.0.1" for e in aud), [e["detail"] for e in aud if e["event"] == "net_denied"][:3])
    check("JOB 1: usage recorded", "turns" in j["usage"], j["usage"])

    # ------------------------------------------------------------------ job 2: a Katix self-change through the release pipeline (throwaway stack)
    REPO = os.path.join(T, "repo")
    PROJECT, CONT = "katixrel", "katixrel-app-1"
    ENV = {"COMPOSE_FILE": f"docker-compose.yml:{ROOT}/tests/host/docker-compose.rel.yml", "KATIX_RUN_DIR": T + "/run", "KATIX_IMPORT_DIR": T + "/import", "KATIX_ENV_FILE": "/dev/null"}
    sh("git", "clone", "-q", "--branch", "master", ROOT, REPO)
    sh("docker", "tag", "katix-app:dev", "katix-app:relbase")
    sh("docker", "compose", "-p", PROJECT, "up", "-d", "--no-build", "katix-app", cwd=REPO, env={**ENV, "KATIX_TAG": "relbase"})

    def runner(argv, cwd=None, env=None, timeout=1800):
        if argv[0] in ("./run-tests.sh", "./e2e.sh"):
            return 0, "stubbed (own dedicated runs)"
        return RL.default_runner(argv, cwd, env, timeout)
    mgr.policy.p["katix_root"] = REPO
    mgr.releaser = RL.Release(REPO, runner, emit=lambda k, **d: None, keep=50, project=PROJECT, service_container=CONT, extra_env=ENV)
    check("throwaway stack up on tag relbase", mgr.releaser.healthy(40) and mgr.releaser.current_tag() == "relbase")
    prompt2 = (f"Make a tiny harmless change to Katix and deploy it through the release tool. Steps: (1) in your workspace run `git clone {REPO} ./katix`; (2) in ./katix create a git branch named realtest, "
               f"set the file app/katix/VERSION to the single line 9.9.9-real, and commit it (git config user.email t@t and user.name t first); (3) call the katixmgr `release` tool with worktree = the "
               f"ABSOLUTE path of ./katix, tag = realtest1 and branch = realtest. Then report in two lines what the release tool returned.")
    j2, ev2, dt2 = run_job(mgr, prompt2, "self-change", 900)
    tools2 = summarise(ev2)
    print(f"   job2 status={j2['status']} in {dt2:.0f}s tools={tools2[:20]}", flush=True)
    print("   job2 report:", (j2["report"] or j2["error"])[:400].replace("\n", " | "), flush=True)
    rel = [e for e in ev2 if e["kind"] == "release_result"]
    check("JOB 2: job finished", j2["status"] == "done", j2["error"] or ev2[-3:])
    check("JOB 2: the agent called the release tool and it DEPLOYED", bool(rel) and rel[-1]["data"].get("status") == "deployed", [e["data"] for e in rel] or tools2)
    check("JOB 2: running image on the throwaway stack is the new tag", mgr.releaser.current_tag() == "realtest1", mgr.releaser.current_tag())
    ver = sh("docker", "exec", CONT, "cat", "/srv/app/katix/VERSION", check_=False)
    check("JOB 2: the deployed container carries the agent's change (VERSION)", "9.9.9-real" in ver, ver)
    check("JOB 2: the tested commit was pulled into the (throwaway) repo by fetch + ff-only", "9.9.9-real" in open(os.path.join(REPO, "app/katix/VERSION")).read())
    check("JOB 2: audit has the release entry", any(e["event"] == "release" for e in mgr.store.audit_tail(300)["entries"]))
finally:
    mgr.shutdown()
    sh("docker", "compose", "-p", "katixrel", "down", "-v", cwd=os.path.join(T, "repo"), env={"COMPOSE_FILE": f"docker-compose.yml:{ROOT}/tests/host/docker-compose.rel.yml", "KATIX_RUN_DIR": T + "/run", "KATIX_IMPORT_DIR": T + "/import", "KATIX_ENV_FILE": "/dev/null", "KATIX_TAG": "relbase"}, check_=False) if os.path.isdir(os.path.join(T, "repo")) else None
    for t in ("relbase", "realtest1"):
        sh("docker", "rmi", "katix-app:" + t, check_=False)
    shutil.rmtree(T, ignore_errors=True)
bad = [r for r in results if not r[1]]
print(f"REALMANAGER: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
