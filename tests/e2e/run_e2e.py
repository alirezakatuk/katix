"""End-to-end checks against the RUNNING stack (http://127.0.0.1:8472) with the fake brain.
Usage (via ./e2e.sh): creates a temporary owner, runs all e2e modules, prints PASS/FAIL counts."""
import json, os, sys, time, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import httpx, pyotp

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8472")
SECRET = os.environ["E2E_TOTP"]
PW = os.environ["E2E_PW"]
results = []


def check(name):
    def deco(fn):
        try:
            fn(); results.append((name, True, ""))
        except Exception as e:
            results.append((name, False, "".join(traceback.format_exception_only(type(e), e)).strip()))
        return fn
    return deco


from guard import guard as _guard  # noqa: E402


def client():
    c = httpx.Client(base_url=BASE, timeout=30, event_hooks={"request": [_guard]})
    for _ in range(3):
        r = c.post("/api/auth/login", json={"password": PW, "totp": pyotp.TOTP(SECRET).now()})
        if r.status_code == 200:
            c.headers["X-CSRF"] = r.json()["csrf"]
            return c
        time.sleep(31)  # TOTP replay window
    raise RuntimeError("login failed " + r.text)


def sse(r):
    return [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")]


import fake_services
fake_services.start(); fake_services.start_orders(); fake_services.start_feed()
C = client()
import importlib
for mod in sorted(f[:-3] for f in os.listdir(os.path.dirname(__file__)) if f.startswith("e2e_") and f.endswith(".py")):
    importlib.import_module(mod).run(C, check, sse)

bad = [r for r in results if not r[1]]
for n, ok, msg in results:
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else " :: " + msg))
print(f"E2E: {len(results)-len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
