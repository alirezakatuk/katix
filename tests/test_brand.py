"""The product name is always the Latin "Katix". The Persian spelling is forbidden in product text (UI, API strings, manifest, docs, READMEs)."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..")
FA = "".join(chr(c) for c in (1705, 1575, 1578, 1740, 1705, 1587))   # the forbidden spelling, built from code points so this file does not contain it
EXT = (".py", ".js", ".html", ".css", ".webmanifest", ".md", ".sql", ".yml", ".sh", ".json", ".txt")
SCAN = ["app", "executor", "tests", "docs", "README.md", "README.fa.md", "docker-compose.yml", "Dockerfile", "migrations", ".env.example"]
EXEMPT = {os.path.join("docs", "DECISIONS.md")}


def files():
    for top in SCAN:
        p = os.path.join(ROOT, top)
        if os.path.isfile(p):
            yield p
        for root, _, fs in os.walk(p):
            for f in fs:
                if f.endswith(EXT) or f == "Dockerfile":
                    yield os.path.join(root, f)


def test_persian_spelling_of_the_name_is_not_used_anywhere():
    bad = []
    for p in files():
        if os.path.relpath(p, ROOT) in EXEMPT:
            continue
        try:
            txt = open(p, encoding="utf-8").read()
        except UnicodeDecodeError:
            continue
        if FA in txt:
            bad.append(os.path.relpath(p, ROOT))
    assert bad == [], f"use the Latin name 'Katix': {bad}"


def test_manifest_and_ui_use_the_latin_name():
    import json
    m = json.load(open(os.path.join(ROOT, "app/katix/web/manifest.webmanifest"), encoding="utf-8"))
    assert m["short_name"] == "Katix" and m["name"].startswith("Katix")
    html = open(os.path.join(ROOT, "app/katix/web/index.html"), encoding="utf-8").read()
    assert "<title>Katix</title>" in html and 'apple-mobile-web-app-title" content="Katix"' in html


def test_tts_says_the_name_correctly_and_stt_normalises_back():
    import sys
    sys.path.insert(0, os.path.join(ROOT, "app"))
    from katix.voice.pronounce import for_tts, normalise_transcript
    assert FA in for_tts("سلام، Katix اینجاست. katix هم همین است")
    assert "Katix" not in for_tts("Katix") and "katix" not in for_tts("katix")
    assert normalise_transcript(f"از {FA} بپرس") == "از Katix بپرس"
    assert normalise_transcript("".join(chr(c) for c in (1705, 1578, 1740, 1705, 1587)) + " کمک کن") == "Katix کمک کن"
    assert for_tts("متن بدون نام") == "متن بدون نام" and normalise_transcript("") == ""


def test_notifications_and_reports_carry_the_latin_name(tmp_path):
    src = open(os.path.join(ROOT, "app/katix/push/service.py"), encoding="utf-8").read()
    assert '"Katix"' in src
