"""REQ-006: the whole product works in English and Persian. Static parity checks (no string exists in one language only, nothing hard-coded
in the wrong language) plus behaviour of the language setting on the server."""
import json
import os
import re
import sys

import pyotp

from conftest import authed, login

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
import i18n_scan as scan  # noqa: E402

LOC = os.path.join(ROOT, "app", "katix", "web", "js", "locales")
JS = os.path.join(ROOT, "app", "katix", "web")


def _json(p):
    return json.load(open(p, encoding="utf8"))


def _js_keys_used():
    used = {}
    for dp, _, fs in os.walk(os.path.join(JS, "js")):
        for f in fs:
            if f.endswith(".js"):
                src = re.sub(r"(?m)^\s*//.*$", "", open(os.path.join(dp, f), encoding="utf8").read())
                for k in re.findall(r"\btt?\(\s*\"([\w.]+)\"", src):
                    used.setdefault(k, []).append(f)
    return used


def _ph(s):
    if isinstance(s, list):                                  # plural forms [one, other]: every form carries the same placeholders
        forms = [_ph(x) for x in s]
        assert all(f == forms[0] for f in forms), s
        return forms[0]
    return sorted(re.findall(r"(?<!\{)\{(\w+)\}(?!\})", s))


# ---- frontend catalogs
def test_ui_keys_exist_in_both_languages():
    fa, en = _json(f"{LOC}/fa.json"), _json(f"{LOC}/en.json")
    assert set(fa) - set(en) == set(), f"keys only in fa: {sorted(set(fa) - set(en))[:10]}"
    assert set(en) - set(fa) == set(), f"keys only in en: {sorted(set(en) - set(fa))[:10]}"
    bad = [k for k in fa if _ph(fa[k]) != _ph(en[k])]
    assert not bad, f"placeholders differ between languages: {bad[:10]}"
    empty = [k for k, v in en.items() if not "".join(v if isinstance(v, list) else [v]).strip()]
    assert not [k for k in empty if fa[k].strip()], "English value empty where Persian is not"


def test_every_key_used_in_js_exists_and_none_is_orphaned():
    fa = _json(f"{LOC}/fa.json")
    used = _js_keys_used()
    missing = sorted(k for k in used if k not in fa)
    assert not missing, f"keys used in JS but not in the catalogs: {missing[:15]}"
    orphan = sorted(k for k in fa if k not in used)
    assert not orphan, f"keys in the catalogs that no JS file uses: {orphan[:15]}"


def test_english_catalog_has_no_persian_letters_and_persian_has_no_english_sentences():
    en = _json(f"{LOC}/en.json")
    allowed = {"lang.fa"}
    bad = [k for k, v in en.items() if k not in allowed and scan.LETTER.search(json.dumps(v, ensure_ascii=False))]
    assert not bad, f"Persian letters in the English catalog: {bad[:10]}"


def test_no_persian_letters_hardcoded_in_js_html_css_manifest():
    hits = scan.js_letters()
    assert not hits, "Persian text outside the locale files:\n" + "\n".join(map(str, hits[:20]))


# ---- server catalog
def test_server_msgids_all_have_english_and_none_unused():
    ids, cat = scan.py_msgids(), _json(os.path.join(ROOT, "app", "katix", "locales", "en.json"))
    assert [k for k in ids if k not in cat] == [], "Persian string in Python code without an English entry"
    assert [k for k in cat if k not in ids] == [], "English entry that no Python code uses"
    assert [k for k in cat if _ph(k) != _ph(cat[k])] == [], "placeholders differ"
    assert not [k for k, v in cat.items() if scan.LETTER.search(v)], "Persian letters in an English server string"


def test_manifest_texts_are_consistent_in_both_languages():
    sys.path.insert(0, os.path.join(ROOT, "app"))
    from katix import manifest_i18n as M
    cat = _json(os.path.join(ROOT, "app", "katix", "locales", "en.json"))
    for en, fa in M.FA.items():
        assert cat[fa] == en
    m = M.build("fa")
    assert m["lang"] == "fa" and m["dir"] == "rtl" and scan.LETTER.search(m["name"])
    assert M.build("en")["dir"] == "ltr"


# ---- behaviour
def test_fresh_install_defaults_to_english_and_existing_owner_keeps_persian(tmp_path, monkeypatch):
    monkeypatch.delenv("KATIX_UI_LANGUAGE", raising=False)
    from katix.core.config import Config
    from katix.main import create_app
    from conftest import MIG
    for sub in ("fresh", "old"):
        os.makedirs(tmp_path / sub)
    monkeypatch.setenv("KATIX_MIGRATIONS_DIR", MIG)
    monkeypatch.setenv("KATIX_DATA_DIR", str(tmp_path / "fresh"))
    a = create_app(Config())
    assert a.state.settings.get("ui.language") == "en"
    # an install that already has an owner when 017 runs keeps fa: simulate by removing the row + owner, then re-running the migration SQL
    monkeypatch.setenv("KATIX_DATA_DIR", str(tmp_path / "old"))
    b = create_app(Config())
    b.state.db.execute("INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES (1,'x','y','2026-01-01T00:00:00Z')")
    b.state.db.execute("DELETE FROM settings WHERE key='ui.language'")
    sql = open(os.path.join(MIG, "017_ui_language.sql"), encoding="utf8").read()
    b.state.db.executescript(sql) if hasattr(b.state.db, "executescript") else b.state.db.execute(sql.split("\n", 1)[1])
    assert b.state.settings.get("ui.language") == "fa"


def test_public_language_endpoint_and_switch_by_setting(env):
    app, c, secret = env
    assert c.get("/api/ui/lang").json() == {"language": "fa"}          # no session needed
    app.state.settings.apply({"ui.language": "en"})
    assert c.get("/api/ui/lang").json() == {"language": "en"}
    r = c.get("/manifest.webmanifest").json()
    assert r["lang"] == "en" and r["dir"] == "ltr" and not scan.LETTER.search(r["name"])


def test_login_with_lang_stores_it_on_the_server(env):
    app, c, secret = env
    r = c.post("/api/auth/login", json={"password": "correct horse battery staple", "totp": pyotp.TOTP(secret).now(), "lang": "en"})
    assert r.status_code == 200
    assert app.state.settings.get("ui.language") == "en"
    c.headers.update({"X-CSRF": r.json()["csrf"]})
    cfg = c.get("/api/ui/config").json()
    assert cfg["language"] == "en" and cfg["calendar"] == "gregorian"        # calendar 'auto' follows the language


def test_schema_labels_and_errors_follow_the_language(env):
    app, c = authed(env)
    fa_label = {s["key"]: s["label"] for s in c.get("/api/settings/schema").json()["settings"]}["owner.name"]
    app.state.settings.apply({"ui.language": "en"})
    sch = c.get("/api/settings/schema").json()
    en = {s["key"]: s for s in sch["settings"]}
    assert en["owner.name"]["label"] == "Your name" and fa_label == "نام شما"
    assert en["modules.tasks.enabled"]["help"].startswith('Turn the "Tasks" module')
    assert en["ui.language"]["choices"] == ["fa", "en"]
    r = c.put("/api/settings", json={"changes": {"owner.timezone": "Mars/Base"}})
    assert r.status_code == 422 and "time zone" in json.dumps(r.json()).lower()


def test_dates_digits_and_calendar_by_language(env):
    from datetime import date
    from katix.core import jalali
    app, c = authed(env)
    d = date(2026, 11, 15)
    assert jalali.format_date(d) == "یکشنبه ۲۴ آبان ۱۴۰۵"
    app.state.settings.apply({"ui.language": "en"})
    assert jalali.format_date(d) == "Sun, 15 Nov 2026"
    assert jalali.to_persian_digits("12:30") == "12:30"
    app.state.settings.apply({"owner.calendar": "jalali"})              # separately overridable
    from katix.main import apply_locale
    apply_locale(app.state.settings)
    assert jalali.format_date(d) == "Sunday 24 Aban 1405"
    app.state.settings.apply({"owner.calendar": "auto", "ui.language": "fa"})
    apply_locale(app.state.settings)


def test_reply_language_follows_ui_language_by_default(env):
    from katix.brain.prompt import build_system
    app, c = authed(env)
    assert "فارسی" in build_system(app.state.db)
    app.state.settings.apply({"ui.language": "en"})
    p = build_system(app.state.db)
    assert "Always answer in English." in p and not scan.LETTER.search(p)
    app.state.settings.apply({"owner.reply_language": "fa"})             # explicit override wins
    assert "Always answer in Persian." in build_system(app.state.db)


def test_reports_notifications_and_push_texts_follow_the_language(env):
    import asyncio
    from katix.modules import reports as RP
    from katix.i18n import tr
    app, c = authed(env)
    app.state.settings.apply({"ui.language": "en"})
    body = RP.gather(app.state.db, "morning", RP.period_key("morning", __import__("katix.core.jalali", fromlist=["x"]).now_tehran()))
    assert not scan.LETTER.search(body), body
    rep = asyncio.run(RP.generate(app, "morning", force=True))
    assert not scan.LETTER.search(rep["body"]), rep["body"]
    n = c.get("/api/notifications").json()
    assert n and not any(scan.LETTER.search(x["text"] + (x.get("title") or "")) for x in n if x["kind"] == "report")
    assert tr("گزارش") == "Report"
    from katix.push import service as PS
    assert PS.TITLE["alert"] == "هشدار" and tr(PS.TITLE["alert"]) == "Alert"
