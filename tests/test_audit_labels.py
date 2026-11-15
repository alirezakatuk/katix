"""Every audit event the code can write has a label in the UI, in BOTH languages (no raw English names in the audit list)."""
import glob, json, os, re

ROOT = os.path.join(os.path.dirname(__file__), "..", "app", "katix")


def emitted():
    names = set()
    for f in glob.glob(ROOT + "/**/*.py", recursive=True):
        s = open(f, encoding="utf-8").read()
        names |= set(re.findall(r"audit\((?:con|app\.state\.db|self\.con), \"[a-z]+\", \"([a-z_]+)\"", s))
        names |= set(re.findall(r"app\.state\.audit\(\"[a-z]+\", \"([a-z_]+)\"", s))
        names |= set(re.findall(r"dbm\.audit\([a-z]+, \"[a-z]+\", \"([a-z_]+)\"", s))
    return {n for n in names if not n.endswith("_")}


def labelled():
    js = open(os.path.join(ROOT, "web", "js", "labels.js"), encoding="utf-8").read()
    block = js[js.index("EVENT_FA"):js.index("ACTOR_FA")]
    return set(re.findall(r"\b([a-z_]+):\s*tt?\(\"", block))


def _cat(lang):
    return json.load(open(os.path.join(ROOT, "web", "js", "locales", lang + ".json"), encoding="utf-8"))


def test_every_emitted_event_has_a_label():
    missing = sorted(emitted() - labelled())
    assert not missing, missing


def test_device_names_and_labels_exist_in_both_languages_and_never_raw():
    js = open(os.path.join(ROOT, "web", "js", "labels.js"), encoding="utf-8").read()
    fa, en = _cat("fa"), _cat("en")
    assert "iPhone" in js and "برنامه‌ی نصب‌شده" in fa.values() and "Installed app" in en.values()
    for k in ("setting_changed", "totp_check_failed", "login_ok"):
        key = re.search(k + r":\s*tt?\(\"([\w.]+)\"", js).group(1)
        assert re.search("[\u0600-\u06ff]", fa[key]) and not re.search("[\u0600-\u06ff]", en[key]) and en[key].strip()
