import asyncio, json, os
import httpx
import pytest
from conftest import authed, env, login, fresh_totp  # noqa
from katix.core import netguard
from katix.brain.base import ClaudeCliBrain
from katix.modules import monitor as M, news as NW, orders as ORD

STUB = os.path.join(os.path.dirname(__file__), "stub_claude.py")


# ---------- SSRF / redirects
@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data", "http://[fe80::1]/x", "ftp://x.example/", "file:///etc/passwd", "http://0.0.0.0/"])
def test_netguard_blocks_dangerous_targets(url):
    with pytest.raises(netguard.Blocked):
        netguard.check_url(url)


def test_netguard_allows_normal_targets():
    for u in ("http://127.0.0.1:8470/api/health", "https://93.184.216.34/", "http://10.0.0.5/status"):
        netguard.check_url(u)


def _redirecting(monkeypatch, module):
    real = httpx.AsyncClient

    def handler(req):
        if req.url.host == "start.example":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})
        return httpx.Response(200, text="SECRET-METADATA")
    # the guard hook must run on the redirected request too: wrap the real client factory used by netguard
    monkeypatch.setattr(netguard.httpx, "AsyncClient", lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handler)}))


def test_redirect_to_metadata_is_blocked_for_monitor_and_news(env, monkeypatch):
    app, c = authed(env)
    _redirecting(monkeypatch, M)
    ok, detail, _ = asyncio.run(M.run_check(app, "http", {"url": "http://start.example/", "expect_status": 0, "max_ms": 0}))
    assert ok is False and "Blocked" in detail
    c.post("/api/news/sources", json={"url": "http://start.example/feed"})
    asyncio.run(NW.fetch_all(app))
    assert c.get("/api/news/sources").json()[0]["last_error"] == "Blocked"
    assert c.get("/api/news/items").json() == []


def test_orders_source_does_not_follow_redirects(env, monkeypatch):
    app, c = authed(env)
    app.state.settings.apply({"monitoring.orders_enabled": True, "monitoring.orders_url": "http://start.example/orders"}, totp_ok=True)
    _redirecting(monkeypatch, ORD)
    r = asyncio.run(ORD.poll(app))
    assert "error" in r


# ---------- request size / framing
def test_body_size_limits(env):
    app, c = authed(env)
    assert c.post("/api/notes", content=b"{" + b"a" * 1_200_000, headers={"Content-Type": "application/json"}).status_code == 413
    assert c.post("/api/voice/transcribe", content=b"x" * 5_500_000, headers={"Content-Type": "audio/webm"}).status_code in (413, 422, 503, 409)   # not rejected by the generic limit
    assert c.post("/api/voice/transcribe", content=b"x" * 6_500_000, headers={"Content-Type": "audio/webm"}).status_code == 413


def test_chunked_bodies_are_refused(env):
    app, c = authed(env)
    r = c.post("/api/notes", headers={"Transfer-Encoding": "chunked", "Content-Type": "application/json"}, content=b'{"body":"x"}')
    assert r.status_code in (411, 400)


# ---------- headers
def test_security_headers_hsts_and_permissions(env):
    app, c, _ = env
    r = c.get("/")
    assert "max-age=31536000" in r.headers["strict-transport-security"]
    assert "microphone=(self)" in r.headers["permissions-policy"] and "camera=()" in r.headers["permissions-policy"]
    assert r.headers["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "unsafe-inline" not in r.headers["content-security-policy"] and "unsafe-eval" not in r.headers["content-security-policy"]


def test_no_inline_script_or_style_in_shipped_pages(env):
    app, c, _ = env
    html = c.get("/").text
    assert "<script>" not in html and " onclick=" not in html and "style=" not in html


# ---------- lockout: the owner cannot be locked out by one attacker
def test_global_lockout_does_not_block_owner_after_few_failures(env):
    app, c, secret = env
    app.state.cfg.trust_proxy = True
    for i in range(30):                                          # an attacker rotating through many IPs
        r = c.post("/api/auth/login", json={"password": "bad bad bad bad", "totp": "000000"}, headers={"X-Forwarded-For": f"203.0.113.{i}"})
        assert r.status_code == 401
    ok = c.post("/api/auth/login", json={"password": __import__("conftest").PW, "totp": __import__("pyotp").TOTP(secret).now()}, headers={"X-Forwarded-For": "198.51.100.7"})
    assert ok.status_code == 200
    assert app.state.settings.get("security.lockout_max_fail_global") == 100


def test_per_ip_lockout_still_works(env):
    app, c, secret = env
    for _ in range(5):
        c.post("/api/auth/login", json={"password": "bad bad bad bad", "totp": "000000"})
    assert c.post("/api/auth/login", json={"password": __import__("conftest").PW, "totp": __import__("pyotp").TOTP(secret).now()}).status_code == 429


# ---------- the model child process gets a minimal environment
def test_claude_child_does_not_inherit_secrets(tmp_path, monkeypatch):
    for k, v in (("TELEGRAM_BOT_TOKEN", "tg-secret"), ("KATIX_SECRET_KEY", "key-secret"), ("ANTHROPIC_API_KEY", "api-secret"),
                 ("KATIX_INTERNAL_TOKEN", "int-secret"), ("CLAUDE_CODE_OAUTH_TOKEN", "oauth-ok")):
        monkeypatch.setenv(k, v)
    b = ClaudeCliBrain(binary=STUB, home=str(tmp_path))

    async def go():
        return [e async for e in b.run("s", [], "ENVDUMP")]
    done = asyncio.run(go())[-1]
    keys = done["text"].split(",")
    assert "CLAUDE_CODE_OAUTH_TOKEN" in keys and "PATH" in keys and "HOME" in keys
    for leaked in ("TELEGRAM_BOT_TOKEN", "KATIX_SECRET_KEY", "ANTHROPIC_API_KEY", "KATIX_INTERNAL_TOKEN"):
        assert leaked not in keys


def test_settings_token_overrides_env_for_the_child(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "from-env")
    b = ClaudeCliBrain(binary=STUB, home=str(tmp_path))
    assert "CLAUDE_CODE_OAUTH_TOKEN" in asyncio.run(_dump(b, token="from-settings")).split(",")


async def _dump(b, **kw):
    return [e async for e in b.run("s", [], "ENVDUMP", **kw)][-1]["text"]


# ---------- misc
def test_brain_memory_is_capped(env):
    app, c = authed(env)
    for i in range(100):
        app.state.call_tool("remember", {"text": f"fact {i}"})
    with pytest.raises(Exception, match="memory is full"):
        app.state.call_tool("remember", {"text": "one more"})
    assert c.post("/api/memories", json={"text": "owner can still add"}).status_code == 200


def test_expired_sessions_are_cleaned(env):
    app, c = authed(env)
    app.state.db.execute("INSERT INTO sessions(token_hash,csrf,created_at,expires_at) VALUES ('x','y','2000-01-01T00:00:00Z','2000-01-02T00:00:00Z')")
    job = next(j for j in app.state.scheduler.jobs if j["name"] == "cleanup")
    asyncio.run(job["fn"]())
    assert app.state.db.execute("SELECT COUNT(*) FROM sessions WHERE expires_at<'2001-01-01'").fetchone()[0] == 0
    assert c.get("/api/auth/me").status_code == 200                                # the live session survives


def test_unknown_api_paths_and_methods_do_not_leak_details(env):
    app, c = authed(env)
    r = c.get("/api/nonexistent")
    assert r.status_code in (404, 405) and "Traceback" not in r.text
    assert c.get("/internal/tools").status_code == 403


def test_all_api_routes_require_a_session(env):
    app, c, _ = env
    public = {"/api/health", "/api/auth/login", "/api/auth/passkey/options", "/api/auth/passkey/login", "/api/setup/status", "/api/setup/begin", "/api/setup/finish", "/api/ui/lang"}   # ui/lang: public by design (login screen language, reveals only fa/en); setup: public by design, token-gated (tests/test_setup.py)
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path in public:
            continue
        for m in (getattr(route, "methods", None) or []):
            if m in ("HEAD", "OPTIONS"):
                continue
            url = path.replace("{", "").replace("}", "") if "{" in path else path
            url = __import__("re").sub(r"\{[^}]+\}", "1", path)
            r = c.request(m, url, json={}, headers={"X-CSRF": "x"})
            assert r.status_code in (401, 403, 404), f"{m} {path} -> {r.status_code}"


def test_csp_allows_the_media_the_app_actually_uses(env):
    """Voice replies are played from blob: URLs and the iOS audio-unlock uses a data: URI; images shared into the app are blob: previews."""
    app, c, _ = env
    csp = c.get("/").headers["content-security-policy"]
    assert "media-src 'self' blob: data:" in csp and "img-src 'self' data: blob:" in csp
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp and "script-src 'self'" in csp


def test_static_shell_is_gzipped_api_is_not_and_assets_are_cacheable(env):
    app, c, secret = env
    r = c.get("/js/ui.js", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    assert c.get("/js/ui.js", headers={"Accept-Encoding": "identity"}).headers.get("content-encoding") is None
    assert c.get("/api/health", headers={"Accept-Encoding": "gzip"}).headers.get("content-encoding") is None      # API never compressed
    f = c.get("/fonts/Vazirmatn.woff2")
    assert f.headers["cache-control"] == "public, max-age=604800"
    assert c.get("/js/ui.js").headers["cache-control"] == "no-cache"
    assert 'rel="modulepreload"' in c.get("/").text


def test_gzip_skips_binary_assets(env):
    app, c, secret = env
    assert c.get("/fonts/Vazirmatn.woff2", headers={"Accept-Encoding": "gzip"}).headers.get("content-encoding") is None
