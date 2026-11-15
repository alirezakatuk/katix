import os
import sys
os.environ.setdefault("KATIX_UI_LANGUAGE", "fa")   # the suite asserts Persian texts; REQ-006 tests switch language explicitly

import pyotp
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
MIG = os.path.join(os.path.dirname(__file__), "..", "migrations")
PW = "correct horse battery staple"


@pytest.fixture(autouse=True)
def _no_leftover_settings():
    """Settings.CURRENT is process-wide; a test that switched the UI language must not leak it into the next test."""
    from katix.core import settings as ST
    from katix.core import jalali
    ST.set_current(None)
    jalali.configure("Asia/Tehran", 5, "auto")
    yield


@pytest.fixture()
def env(tmp_path, monkeypatch, brain=None):
    monkeypatch.setenv("KATIX_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("KATIX_SECURE_COOKIES", "1")
    monkeypatch.setenv("KATIX_MIGRATIONS_DIR", MIG)
    from katix.core.config import Config
    from katix.main import create_app
    from katix.core import db as dbm, security as sec

    from katix.brain.base import FakeBrain
    app = create_app(Config(), brain=brain or FakeBrain())
    secret = sec.new_totp_secret()
    app.state.db.execute(
        "INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES (1,?,?,?)",
        (sec.hash_password(PW), secret, dbm.utcnow()),
    )
    client = TestClient(app, base_url="https://testserver")
    return app, client, secret


def login(client, secret, pw=PW, code=None, window=False):
    """Logs in. The real app opens a short step-up window at login (REQ-005); most tests are about the code gates, so by default the window is closed again."""
    code = code or pyotp.TOTP(secret).now()
    r = client.post("/api/auth/login", json={"password": pw, "totp": code})
    if r.status_code == 200 and not window:
        client.app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    return r


def authed(env):
    app, c, secret = env
    csrf = login(c, secret).json()["csrf"]
    c.headers.update({"X-CSRF": csrf})
    return app, c


def sse(resp):
    import json
    return [json.loads(l[6:]) for l in resp.text.splitlines() if l.startswith("data: ")]


_n = [0]


def fresh_totp(secret):
    """A valid, never-used TOTP code: steps the module clock forward 2 steps per call (no replay, no skew overlap)."""
    import time
    from katix.core import security as sec
    _n[0] += 2
    base = time.time()
    off = 30 * _n[0]
    sec._now = lambda: base + off
    return pyotp.TOTP(secret).at(base + off)


@pytest.fixture(autouse=True)
def _restore_clock():
    yield
    import time
    from katix.core import security as sec
    sec._now = lambda: time.time()


# ---------- real executor wired to the app (unix socket in a temp dir, fake runner)
EXEC_TSEC = "JBSWY3DPEHPK3PXP"
EXEC_KEY = b"k" * 32


class ExecEnv:
    def __init__(self, tmp, runner_calls):
        import base64, threading
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "executor"))
        import katix_executor as X
        self.X, self.calls, self.offset = X, runner_calls, 0
        self.key_path = os.path.join(tmp, "link.key")
        open(self.key_path, "wb").write(base64.b64encode(EXEC_KEY))
        self.sock = os.path.join(tmp, "e.sock")

        self.outputs = {}   # tuple(argv[:2]) -> output, to script docker/df/free/cat results per test

        def runner(argv, timeout=60):
            self.calls.append(argv)
            return 0, self.outputs.get(tuple(argv[:2]), "web-1\tUp 3 days\tnginx")  # default: docker ps shaped output

        self.ex = X.Executor(os.path.join(tmp, "state"), EXEC_KEY, EXEC_TSEC, runner=runner, totp_clock=lambda: time.time() + self.offset)
        self.srv = X.make_server(self.ex, self.sock)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def code(self):
        """A fresh executor TOTP code (steps the executor's TOTP clock 2 steps so it was never used)."""
        self.offset += 60
        return self.X.totp_at(EXEC_TSEC, time.time() + self.offset)

    def close(self):
        self.srv.shutdown(); self.srv.server_close()


import time  # noqa: E402


@pytest.fixture()
def xenv(env, tmp_path):
    from katix.integrations.executor import ExecutorClient
    app, c, secret = env
    x = ExecEnv(str(tmp_path), [])
    app.state.executor = ExecutorClient(x.sock, x.key_path, timeout=10)
    app.state.policy_cache.clear()
    app.state.settings.apply({"modules.servers.enabled": True})
    yield app, c, secret, x
    x.close()
