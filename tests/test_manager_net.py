"""Filtering egress proxy: destination decisions on the RESOLVED address (unit level; the real-kernel proof is ./host-tests.sh)."""
import os, socket, sys, tempfile, threading
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
import netproxy as NP  # noqa
from policy import POLICY_VALIDATORS  # noqa


@pytest.mark.parametrize("ip,port,ok", [
    ("93.184.216.34", 443, True), ("8.8.8.8", 53, True), ("2606:2800:220:1:248:1893:25c8:1946", 443, True),
    ("127.0.0.1", 3000, False), ("::1", 80, False), ("169.254.169.254", 80, False), ("10.0.0.5", 22, False), ("172.17.0.2", 5432, False), ("192.168.1.1", 80, False),
    ("100.64.0.1", 80, False), ("0.0.0.0", 80, False), ("224.0.0.1", 80, False), ("fd00::1", 80, False), ("::ffff:127.0.0.1", 80, False), ("::ffff:169.254.169.254", 80, False),
    ("not-an-ip", 80, False),
])
def test_ip_allowed(ip, port, ok):
    assert NP.ip_allowed(ip, port, []) is ok


def test_exact_allow_entry_only():
    assert NP.ip_allowed("127.0.0.1", 3000, ["127.0.0.1:3000"]) and not NP.ip_allowed("127.0.0.1", 3001, ["127.0.0.1:3000"])


def run_proxy(resolver, allow=(), connector=None):
    d = tempfile.mkdtemp(prefix="np")
    denied = []
    px = NP.FilterProxy(d + "/p.sock", allow=lambda: list(allow), on_deny=lambda *a: denied.append(a), resolver=resolver, connector=connector).start()
    return px, d + "/p.sock", denied


def ask(sock_path, req):
    s = socket.socket(socket.AF_UNIX); s.settimeout(5); s.connect(sock_path)
    s.sendall(req.encode())
    out = b""
    try:
        while True:
            c = s.recv(4096)
            if not c:
                break
            out += c
    except socket.timeout:
        pass
    s.close()
    return out.decode(errors="replace")


def fake_resolver(table):
    return lambda host, port, type=0: [(2, 1, 6, "", (a, port)) for a in table.get(host, [host])]


def test_connect_allowed_and_blocked_and_rebinding():
    seen = []

    class Up:
        def sendall(self, b): seen.append(b)
        def recv(self, n): return b""
        def close(self): pass
        def settimeout(self, t): pass
        def fileno(self): return -1
    px, sp, denied = run_proxy(fake_resolver({"good.example": ["93.184.216.34"], "meta.example": ["169.254.169.254"], "mixed.example": ["93.184.216.34", "10.0.0.1"], "lo.example": ["127.0.0.1"]}),
                               connector=lambda ip, port: seen.append((ip, port)) or Up())
    try:
        assert " 403 " in ask(sp, "CONNECT meta.example:80 HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 403 " in ask(sp, "CONNECT mixed.example:443 HTTP/1.1\r\n\r\n").split("\r\n")[0]          # one bad answer poisons the name
        assert " 403 " in ask(sp, "CONNECT lo.example:3000 HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 403 " in ask(sp, "CONNECT 169.254.169.254:80 HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 403 " in ask(sp, "CONNECT good.example:25 HTTP/1.1\r\n\r\n").split("\r\n")[0]            # mail port
        assert not seen and len(denied) == 5
        assert " 200 " in ask(sp, "CONNECT good.example:443 HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert seen[0] == ("93.184.216.34", 443)                                                          # connected to the validated literal IP
    finally:
        px.stop()


def test_plain_http_rewritten_and_bad_requests():
    got = []

    class Up:
        def sendall(self, b): got.append(b)
        def recv(self, n): return b""
        def close(self): pass
        def settimeout(self, t): pass
        def fileno(self): return -1
    px, sp, _ = run_proxy(fake_resolver({"good.example": ["93.184.216.34"], "lo.example": ["127.0.0.1"]}), connector=lambda ip, port: Up())
    try:
        ask(sp, "GET http://good.example/a/b?x=1 HTTP/1.1\r\nHost: good.example\r\nProxy-Connection: keep-alive\r\nProxy-Authorization: x\r\n\r\n")
        req = got[0].decode()
        assert req.startswith("GET /a/b?x=1 HTTP/1.1") and "Proxy-" not in req and "Connection: close" in req
        assert " 403 " in ask(sp, "GET http://lo.example:3000/ HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 400 " in ask(sp, "GET /relative HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 400 " in ask(sp, "BREW http://good.example/ HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 400 " in ask(sp, "CONNECT good.example:99999 HTTP/1.1\r\n\r\n").split("\r\n")[0]
    finally:
        px.stop()


def test_owner_listed_ip_port_passes_via_policy_allow():
    class Up:
        def sendall(self, b): pass
        def recv(self, n): return b""
        def close(self): pass
        def settimeout(self, t): pass
        def fileno(self): return -1
    px, sp, _ = run_proxy(fake_resolver({"app.local": ["127.0.0.1"]}), allow=["127.0.0.1:3000"], connector=lambda ip, port: Up())
    try:
        assert " 200 " in ask(sp, "CONNECT app.local:3000 HTTP/1.1\r\n\r\n").split("\r\n")[0]
        assert " 403 " in ask(sp, "CONNECT app.local:3001 HTTP/1.1\r\n\r\n").split("\r\n")[0]
    finally:
        px.stop()


def test_net_allow_validator():
    v = POLICY_VALIDATORS["net_allow"]
    assert v([]) and v(["127.0.0.1:3000", "::1:80"]) and not v(["evil.com:80"]) and not v("127.0.0.1:1") and not v(["127.0.0.1"]) and not v(["x"] * 51)
