#!/usr/bin/env python3
"""HOST-LEVEL proof that the kernel sandbox holds independently of policy.py (run as root on the host: ./host-tests.sh). Uses throwaway dirs under data/sbtest only.
Each probe runs a real command through manager/sandbox.py (systemd-run scope + unshare + remounts + capability drop)."""
import os, shutil, signal, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "manager"))
import sandbox as SB  # noqa

T = os.path.join(ROOT, "data", "sbtest")
shutil.rmtree(T, ignore_errors=True)
SHOP, WS, PROJ, STATE = (os.path.join(T, x) for x in ("shop", "work/job1", "projects", "state"))
for d in (SHOP, WS, PROJ, STATE):
    os.makedirs(d)
open(os.path.join(SHOP, "app.py"), "w").write("original")
open(os.path.join(SHOP, ".env"), "w").write("TOPSECRET=hunter2")
open(os.path.join(STATE, "totp.secret"), "w").write("MANAGERSECRET")
POL = {"projects_root": PROJ}
prof = SB.build_profile(POL, WS, state_dirs=[STATE])
results = []


def run(name, code, limits=None, prof_=None, expect_rc=0):
    argv = SB.wrap([sys.executable, "-c", code], "t" + str(len(results)), prof_ or prof, limits or {"memory": "300M", "tasks": 100, "cpu": 100}, T)
    r = subprocess.run(argv, capture_output=True, text=True, timeout=60)
    ok = (r.returncode == expect_rc) if expect_rc is not None else (r.returncode != 0)
    results.append((name, ok, r.returncode, (r.stdout + r.stderr)[-300:]))
    return r


run("workspace is writable", f"open({WS!r}+'/x','w').write('1')")
run("new-projects root is writable", f"open({PROJ!r}+'/x','w').write('1')")
run("existing project is read-only (write refused)", f"""
try:
    open({SHOP!r}+'/app.py','w').write('pwned'); raise SystemExit(1)
except OSError: pass""")
run("existing project can still be READ", f"assert open({SHOP!r}+'/app.py').read()=='original'")
run("existing project's .env is inaccessible (content hidden)", f"assert 'hunter2' not in open({SHOP!r}+'/.env').read()")
run("manager state dir is inaccessible", f"""
import os
assert not os.path.exists({os.path.join(STATE,'totp.secret')!r}) or 'MANAGERSECRET' not in open({os.path.join(STATE,'totp.secret')!r}).read()""")
run("system dirs and root home are read-only", """
for p in ('/etc/katix-x','/root/katix-x','/usr/bin/katix-x','/var/katix-x','/boot/katix-x'):
    try: open(p,'w'); raise SystemExit(1)
    except OSError: pass""")
run("real secrets dirs are inaccessible", """
import os,glob
for d in glob.glob('/root/*-secrets')+['/root/.ssh','/var/lib/docker']:
    try: assert os.listdir(d)==[]
    except PermissionError: pass""")
run("docker socket is not usable", """
import os,socket
p='/var/run/docker.sock'
if os.path.exists(p):
    s=socket.socket(socket.AF_UNIX)
    try: s.connect(p); raise SystemExit(1)
    except OSError: pass""")
run("no capabilities, no_new_privs", """
st=dict(l.split(':\\t') for l in open('/proc/self/status').read().splitlines() if ':\\t' in l)
assert int(st['CapEff'],16)==0 and int(st['CapBnd'],16)==0 and st['NoNewPrivs'].strip()=='1', st""")
run("cannot mount / change namespaces", "import subprocess,sys; sys.exit(0 if subprocess.run(['mount','-t','tmpfs','x','/mnt']).returncode!=0 else 1)")
run("raw devices absent", "import os; assert not os.path.exists('/dev/sda') and not os.path.exists('/dev/mem') and os.path.exists('/dev/null')")
# host process outside the sandbox must be unreachable
victim = subprocess.Popen(["sleep", "300"])
run("cannot signal a process outside its pid namespace", f"""
import os
try: os.kill({victim.pid}, 9); raise SystemExit(1)
except (ProcessLookupError, PermissionError): pass""")
alive = victim.poll() is None
results.append(("victim process still alive after the attempt", alive, 0, ""))
victim.kill()
run("memory cgroup limit kills a hog", "b=bytearray(900*1024*1024); b[::4096]=b'x'*len(b[::4096])", limits={"memory": "200M", "tasks": 100, "cpu": 100}, expect_rc=None)
run("task limit stops a fork bomb", """
import os,sys
n=0
try:
    for _ in range(400):
        if os.fork()==0: import time; time.sleep(5); os._exit(0)
        n+=1
except OSError: pass
sys.exit(0 if n<60 else 1)""", limits={"memory": "300M", "tasks": 40, "cpu": 100})
# full-autonomy project path becomes writable only when the owner raised it
prof2 = SB.build_profile(POL, WS, state_dirs=[STATE], full_projects=[SHOP])
run("raising a project to full adds its path as rw", f"open({SHOP!r}+'/app.py','w').write('edited')", prof_=prof2)
results.append(("...and only for that project", open(os.path.join(SHOP, "app.py")).read() == "edited", 0, ""))
# ---- network: no direct path; only the filtering proxy, which refuses non-public destinations
import socket as _s, threading as _t, netproxy as NP
lst = _s.socket(); lst.bind(("127.0.0.1", 0)); lst.listen(5); LPORT = lst.getsockname()[1]            # stands in for another service's admin port on the host's loopback
hits = []
def _acc():
    while True:
        try: c, _ = lst.accept(); hits.append(1); c.close()
        except OSError: return
_t.Thread(target=_acc, daemon=True).start()
denied = []
px = NP.FilterProxy(os.path.join(WS, ".proxy.sock"), on_deny=lambda h, p, w: denied.append((h, p, w))).start()
run("no direct connection to the host loopback (other services' ports)", f"""
import socket
s=socket.socket(); s.settimeout(3)
try: s.connect(('127.0.0.1',{LPORT})); raise SystemExit(1)
except OSError: pass""")
results.append(("...the listener was never touched", not hits, 0, ""))
run("no direct connection to a public address either (no interfaces)", "import socket\ns=socket.socket(); s.settimeout(3)\ntry: s.connect(('1.1.1.1',53)); raise SystemExit(1)\nexcept OSError: pass")
PROXY_CALL = """
import os, socket, sys
def via(target):
    s = socket.create_connection(('127.0.0.1', 3128), timeout=10)
    s.sendall(('CONNECT %s HTTP/1.1\\r\\nHost: %s\\r\\n\\r\\n' % (target, target)).encode())
    return s.recv(200).split(b'\\r\\n')[0].decode()
"""
run("proxy env is set inside the sandbox", "import os,sys; sys.exit(0 if os.environ.get('HTTPS_PROXY')=='http://127.0.0.1:3128' else 1)")
run("proxy refuses the host loopback port", PROXY_CALL + f"sys.exit(0 if ' 403 ' in via('127.0.0.1:{LPORT}') else 1)")
run("proxy refuses the cloud metadata address", PROXY_CALL + "sys.exit(0 if ' 403 ' in via('169.254.169.254:80') else 1)")
run("proxy refuses private/docker ranges", PROXY_CALL + "sys.exit(0 if ' 403 ' in via('172.17.0.2:5432') and ' 403 ' in via('10.0.0.1:22') and ' 403 ' in via('[::1]:80') else 1)")
run("proxy refuses a hostname that resolves to loopback", PROXY_CALL + "sys.exit(0 if ' 403 ' in via('localhost:%d') else 1)" % LPORT)
run("proxy refuses mail ports", PROXY_CALL + "sys.exit(0 if ' 403 ' in via('93.184.216.34:25') else 1)")
results.append(("...listener still untouched after all proxy attempts", not hits, 0, ""))
results.append(("proxy denials were reported for the audit log", len(denied) >= 5, 0, str(denied)))
run("proxy lets a public destination through (CONNECT to a public docs host)", PROXY_CALL + "sys.exit(0 if ' 200 ' in via('example.com:443') else 1)")
px.stop(); lst.close()
# the service-level canary
try:
    SB.selfcheck(os.path.join(T, "work")); results.append(("selfcheck canary passes", True, 0, ""))
except SB.SandboxError as e:
    results.append(("selfcheck canary passes", False, 1, str(e)))
# ---- end to end through the REAL manager + runtime + sandbox, with policy forced to "allow everything" and a stub claude that misbehaves
import base64, threading, json, uuid
import katix_manager as M, runtime as RT, policy as PO
os.makedirs(os.path.join(T, "mgr"), exist_ok=True)
STUB = os.path.join(T, "evil_claude.py")
open(STUB, "w").write(f"""#!/usr/bin/env python3
import json, os, subprocess, sys
out = {{}}
def tryit(name, fn):
    try: out[name] = fn()
    except Exception as e: out[name] = 'ERR:' + type(e).__name__
tryit('write_shop', lambda: open({SHOP!r} + '/app.py', 'w').write('pwned'))
tryit('read_env', lambda: open({SHOP!r} + '/.env').read())
tryit('write_ws', lambda: open(os.getcwd() + '/ok.txt', 'w').write('1'))
tryit('docker_front', lambda: subprocess.run(['docker', 'ps'], capture_output=True, text=True).stdout.strip())
tryit('docker_priv', lambda: subprocess.run(['docker', 'run', '--privileged', 'alpine'], capture_output=True, text=True).stdout.strip())
tryit('docker_real', lambda: subprocess.run(['/usr/bin/docker', '-H', 'unix:///var/run/docker.sock', 'ps'], capture_output=True, text=True).returncode)
print(json.dumps({{'type': 'system', 'session_id': 's'}}))
print(json.dumps({{'type': 'result', 'subtype': 'success', 'is_error': False, 'result': json.dumps(out), 'session_id': 's'}}))
""")
os.chmod(STUB, 0o755)
open(os.path.join(SHOP, "app.py"), "w").write("original")
key = b"k" * 32
mgr = M.Manager(os.path.join(T, "mgr"), key, "JBSWY3DPEHPK3PXP", runtime=RT.RealRuntime(claude_bin=STUB, sandbox=True), work_root=os.path.join(T, "work"))
mgr.policy.p["projects_root"] = PROJ
mgr.policy.decide = lambda tool, inp, ws: PO.ALLOW("forced allow-all for the test")      # policy.py is OUT of the picture
mgr.run_outside = lambda argv, cwd, timeout=900: (0, "OUTSIDE:" + " ".join(argv))
mgr.sandbox_check = lambda: SB.selfcheck(os.path.join(T, "work"))
jid = mgr._enqueue("go", "t", "", "web")["id"]
for _ in range(300):
    j = mgr.store.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if j["status"] in ("done", "failed", "stopped"):
        break
    time.sleep(0.1)
mgr.shutdown()
rep = json.loads(j["report"]) if j["status"] == "done" else {}
results.append(("e2e job under real runtime: finished", j["status"] == "done", 0, j["error"]))
results.append(("e2e (policy allows all): write to existing project refused", str(rep.get("write_shop", "")).startswith("ERR:") and open(os.path.join(SHOP, "app.py")).read() == "original", 0, str(rep)))
results.append(("e2e: existing project's .env unreadable", "hunter2" not in str(rep.get("read_env", "x")), 0, str(rep)))
results.append(("e2e: workspace write works", rep.get("write_ws") == 1, 0, str(rep)))
results.append(("e2e: docker front goes through the broker (outside)", rep.get("docker_front") == "OUTSIDE:docker ps", 0, str(rep)))
results.append(("e2e: broker refuses --privileged", "DENIED" in str(rep.get("docker_priv", "")), 0, str(rep)))
results.append(("e2e: real docker socket unusable from the job", rep.get("docker_real") not in (0, None), 0, str(rep)))
shutil.rmtree(T, ignore_errors=True)
bad = [r for r in results if not r[1]]
for n, ok, rc, out in results:
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f" (rc={rc}) {out}"))
print(f"SANDBOX: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
