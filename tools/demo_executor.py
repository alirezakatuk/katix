#!/usr/bin/env python3
"""Demo/QA only: a REAL executor (all verification code) with a FAKE command runner (never touches docker or the host), serving the demo stack's run dir (./import).
Usage: python3 tools/demo_executor.py up|down"""
import os, signal, sys, threading, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "executor"))
D, RUN = os.path.join(ROOT, "data", "demo-exec"), os.path.join(ROOT, "import")
PID = os.path.join(D, "pid")
if sys.argv[1:] == ["down"]:
    try:
        pid = int(open(PID).read())
        if b"demo_executor" in open(f"/proc/{pid}/cmdline", "rb").read():
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    sys.exit(0)
if sys.argv[1:] == ["serve"]:
    import katix_executor as X
    secret, key, _ = X.load_or_create(D + "/state", RUN)
    calls = []
    ex = X.Executor(D + "/state", key, secret, runner=lambda argv, timeout=60: (calls.append(argv) or (0, "web-1\tUp 3 days\tnginx")))
    srv = X.make_server(ex, os.path.join(RUN, "executor.sock"))
    srv.serve_forever()
    sys.exit(0)
import shutil, subprocess
shutil.rmtree(D, ignore_errors=True); os.makedirs(D + "/state", mode=0o700)
env = {**os.environ, "KATIX_APP_UID": "10001"}
p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "serve"], env=env, stdout=open(D + "/log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
open(PID, "w").write(str(p.pid))
time.sleep(1.5)
print("demo executor up; secret in", D + "/state/totp.secret")
