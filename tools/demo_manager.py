#!/usr/bin/env python3
"""Demo only: starts a Manager (FAKE runtime, temp dirs under data/demo-mgr) next to the demo stack and seeds a few jobs/cards so the Manager page has content.
Usage: python3 tools/demo_manager.py up|down   (run dir = ./import, the same dir the demo stack mounts at /run/katix)"""
import os, sys, time, json, uuid, subprocess, base64, signal
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "manager"))
D, RUN = os.path.join(ROOT, "data", "demo-mgr"), os.path.join(ROOT, "import")
PID = os.path.join(D, "pid")

if sys.argv[1:] == ["down"]:
    try:
        pid = int(open(PID).read())
        if b"katix_manager" in open(f"/proc/{pid}/cmdline", "rb").read():
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass
    sys.exit(0)

import katix_manager as M, shutil
shutil.rmtree(D + "/state", ignore_errors=True)       # idempotent: every start seeds a clean demo manager
shutil.rmtree(D + "/work", ignore_errors=True)
os.makedirs(D, exist_ok=True)
env = {**os.environ, "KATIX_MGR_DIR": D + "/state", "KATIX_RUN_DIR": RUN, "KATIX_WORK_ROOT": D + "/work", "KATIX_MGR_RUNTIME": "fake", "KATIX_APP_UID": "10001"}
p = subprocess.Popen([sys.executable, os.path.join(ROOT, "manager", "katix_manager.py"), "serve"], env=env, stdout=open(D + "/log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
open(PID, "w").write(str(p.pid))
time.sleep(1.5)
secret = open(D + "/state/totp.secret").read().strip()
key = base64.b64decode(open(RUN + "/manager.key", "rb").read().strip())
import socket
def call(op, **a):
    ts, n = time.time(), uuid.uuid4().hex
    s = socket.socket(socket.AF_UNIX); s.connect(RUN + "/manager.sock")
    s.sendall((json.dumps({"ts": ts, "nonce": n, "op": op, "args": a, "mac": M.sign(key, ts, n, op, a)}) + "\n").encode())
    return json.loads(s.makefile().readline())
sid = call("stepup", code=M.totp_at(secret, time.time()))["result"]["sid"]
EN = os.environ.get("DEMO_LANG") == "en"          # the demo dataset follows the demo language (./demo.sh reset en)
T = (lambda fa, en: en) if EN else (lambda fa, en: fa)
j1 = call("job_start", sid=sid, title=T("ساخت سرویس hello-world و تست آن", "Build the hello-world service and test it"),
          prompt=T("SAY یک پوشه‌ی پروژه ساختم\nBASH mkdir -p /srv/katix-projects/hello && cd /srv/katix-projects/hello && git init\nBASH pytest -q\nSAY همه‌ی آزمون‌ها سبز شد\nREPORT **سرویس hello-world** ساخته و آزمایش شد.\n\n- پوشه: `/srv/katix-projects/hello`\n- ۳ آزمون، همه سبز",
                   "SAY I created a project folder\nBASH mkdir -p /srv/katix-projects/hello && cd /srv/katix-projects/hello && git init\nBASH pytest -q\nSAY All tests are green\nREPORT **hello-world service** built and tested.\n\n- Folder: `/srv/katix-projects/hello`\n- 3 tests, all green"))["result"]["id"]
j2 = call("job_start", sid=sid, title=T("ری‌استارت سرویس فروشگاه پس از به‌روزرسانی", "Restart the shop service after the update"),
          prompt=T("SAY لاگ‌ها را خواندم؛ ری‌استارت لازم است\nBASH docker restart shop-app-1\nREPORT x", "SAY I read the logs; a restart is needed\nBASH docker restart shop-app-1\nREPORT x"))["result"]["id"]
j3 = call("job_start", sid=sid, title=T("بررسی رشد دیسک (در حال اجرا)", "Check disk growth (running)"), prompt=T("SAY در حال خواندن گزارش دیسک", "SAY Reading the disk report") + "\nSLEEP 3600")["result"]["id"]
call("project_set", sid=sid, name=T("فروشگاه", "Shop"), goal=T("مراقبت روزانه از سرویس‌ها و سفارش‌ها", "Daily care of the services and orders"), scope="propose", next_step=T("بررسی گزارش شب", "Review the night report"))
print("demo manager up; secret in", D + "/state/totp.secret")
