"""Systematic sweep for the bug class "the UI calls a URL/method that does not exist" (found twice by hand: /api/settings/sections, ...): every API path used by web/js must match a
registered route with the right method."""
import glob, os, re
import pytest
from conftest import env  # noqa

JS = os.path.join(os.path.dirname(__file__), "..", "app", "katix", "web", "js")
STR = r"""(?:"(/api/[^"]*)"|'(/api/[^']*)'|`(/api/[^`]*)`)"""


def uses():
    out = []
    for f in glob.glob(JS + "/**/*.js", recursive=True):
        s = open(f, encoding="utf-8").read()
        rel = os.path.relpath(f, JS)
        for m in re.finditer(r"""\b(?:send|withTotp|mut)\(\s*(?:"|')(GET|POST|PUT|PATCH|DELETE)(?:"|')\s*,\s*""" + STR, s):
            out.append((rel, m.group(1), next(g for g in m.groups()[1:] if g)))
        for m in re.finditer(r"""\b(?:jget|jgetRaw)\(\s*""" + STR, s):
            out.append((rel, "GET", next(g for g in m.groups() if g)))
        for m in re.finditer(r"""\b(?:api|fetch)\(\s*""" + STR, s):
            path = next(g for g in m.groups() if g)
            after = s[m.end():m.end() + 220]
            nxt = re.split(r"\bapi\(|\bfetch\(|\bsend\(", after)[0]                   # only options that belong to THIS call
            mm = re.search(r"""method:\s*["'](\w+)["']""", nxt)
            out.append((rel, (mm.group(1) if mm else "GET").upper(), path))
    return out


def concrete(path):
    p = re.sub(r"\$\{[^}]*\}", "1", path).split("?")[0]
    return p + "1" if p.endswith("/") else p                 # "/api/x/" + id  (string concatenation)


def mismatches(found, routes):
    bad = []
    for rel, method, path in found:
        p = concrete(path)
        paths_ok = [(rx, ms) for rx, ms in routes if rx.match(p)]
        if not paths_ok:
            bad.append(f"{rel}: {method} {path}  -> no such route")
        elif not any(method in ms for _, ms in paths_ok):
            bad.append(f"{rel}: {method} {path}  -> route exists but not for {method} (allowed: {sorted(set().union(*[ms for _, ms in paths_ok]))})")
    return sorted(set(bad))


def app_routes(app):
    return [(r.path_regex, set(r.methods or [])) for r in app.routes if hasattr(r, "path_regex") and hasattr(r, "methods")]


def test_every_ui_api_call_matches_a_route_and_method(env):
    app, c, secret = env
    found = uses()
    assert len(found) > 150, f"extractor found only {len(found)} calls: the sweep is not looking at enough code"
    bad = mismatches(found, app_routes(app))
    assert not bad, "\n" + "\n".join(bad)


def test_the_sweep_itself_catches_the_bug_class(env):
    app, c, secret = env
    r = app_routes(app)
    assert mismatches([("p.js", "GET", "/api/sections")], r)                          # the production bug: route registered under another path
    assert mismatches([("p.js", "POST", "/api/tasks/1/does-not-exist")], r)
    assert mismatches([("p.js", "DELETE", "/api/health")], r)                         # wrong method
    assert not mismatches([("p.js", "GET", "/api/settings/sections"), ("p.js", "POST", "/api/tasks"), ("p.js", "PATCH", "/api/tasks/${id}")], r)
    got = {(m, concrete(p)) for _, m, p in uses()}
    assert ("GET", "/api/settings/sections") in got and ("PUT", "/api/settings") in got      # the extractor really sees the sections screen and settings saves


def test_ui_pages_and_modules_referenced_by_the_shell_exist():
    main = open(os.path.join(JS, "main.js"), encoding="utf-8").read()
    for mod in re.findall(r'"(/js/[^"]+\.js)"', main):
        assert os.path.exists(os.path.join(JS, "..", mod.lstrip("/"))), mod
    sw = open(os.path.join(JS, "..", "sw.js"), encoding="utf-8").read()
    for f in re.findall(r'"(/(?:js|css)/[^"]+)"', sw):
        assert os.path.exists(os.path.join(JS, "..", f.lstrip("/"))), f"service worker precaches a missing file: {f}"
    # every page module imported by name exists too
    for f in glob.glob(JS + "/**/*.js", recursive=True):
        s = open(f, encoding="utf-8").read()
        for imp in re.findall(r'from "(/js/[^"]+)"', s):
            assert os.path.exists(os.path.join(JS, "..", imp.lstrip("/"))), (os.path.basename(f), imp)
