import json
from conftest import authed, env  # noqa


def test_manifest_icons_and_sw_are_served_and_valid(env):
    app, c, _ = env
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200
    doc = json.loads(m.text)
    assert doc["lang"] == "fa" and doc["dir"] == "rtl" and doc["display"] == "standalone" and doc["start_url"].startswith("/") and doc["id"] == "/"
    assert {s["url"] for s in doc["shortcuts"]} >= {"/#/tasks?new=1", "/#/chat", "/#/health", "/#/today"}
    st = doc["share_target"]
    assert st["method"] == "POST" and st["action"] == "/share" and st["params"]["files"][0]["name"] == "media"
    assert {i["purpose"] for i in doc["icons"]} >= {"any", "maskable", "monochrome"}
    sizes = {i["sizes"] for i in doc["icons"]}
    assert {"192x192", "512x512"} <= sizes
    for i in doc["icons"]:
        r = c.get(i["src"])
        assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    sw = c.get("/sw.js")
    assert sw.status_code == 200 and sw.headers["service-worker-allowed"] == "/"
    assert "startsWith(\"/api/\")" in sw.text                                  # API responses are never cached
    for ev in ("push", "notificationclick", "notificationclose", "pushsubscriptionchange"):
        assert f'addEventListener("{ev}"' in sw.text
    assert "credentials: \"omit\"" in sw.text                                   # the worker never sends the session cookie
    html = c.get("/").text
    assert 'rel="manifest"' in html and 'apple-touch-icon' in html
    assert c.get("/icons/favicon-32.png").status_code == 200


def test_shell_files_listed_in_sw_exist(env):
    app, c, _ = env
    import re
    sw = c.get("/sw.js").text
    for path in re.findall(r'"(/[^"]*)"', re.search(r"const SHELL = \[(.*?)\]", sw, re.S).group(1)):
        assert c.get(path).status_code == 200, path
