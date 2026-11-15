"""Server-side translation (REQ-006). Source strings in the code are the Persian originals (gettext style: the msgid is the
Persian text); locales/en.json maps each msgid to its English text. The language is the owner's `ui.language` setting
(one owner per install, so no per-request plumbing). Placeholders are str.format fields: tr("... {n} ...", n=3)."""
import json
import os
import re

LANGS = ("fa", "en")
LETTER = re.compile("[\u0621-\u064a\u0671-\u06d3\u06fa-\u06ff\u060c\u061b\u061f\u066a-\u066c]")   # Arabic-script letters + Persian punctuation (comma, semicolon, question mark, percent, decimal/thousands separators); digits are not text
_DIR = os.path.join(os.path.dirname(__file__), "locales")
_cat: dict = {}


def catalog(lang: str) -> dict:
    if lang not in _cat:
        try:
            with open(os.path.join(_DIR, f"{lang}.json"), encoding="utf8") as f:
                _cat[lang] = json.load(f)
        except FileNotFoundError:
            _cat[lang] = {}
    return _cat[lang]


def lang() -> str:
    """The language of everything the owner sees or hears from the server."""
    from .core import settings as ST
    try:
        s = ST.current()
        v = s.get("ui.language") if s else os.environ.get("KATIX_UI_LANGUAGE", "en")
    except Exception:
        v = os.environ.get("KATIX_UI_LANGUAGE", "en")
    return v if v in LANGS else "en"


def reply_lang() -> str:
    """Language for model replies: owner.reply_language ('ui' = follow the UI language; 'auto' = mirror what the owner writes)."""
    from .core import settings as ST
    try:
        v = ST.current().get("owner.reply_language")
    except Exception:
        v = "ui"
    return lang() if v == "ui" else v


def tr(msgid: str, _lang: str | None = None, **kw) -> str:
    lg = _lang or lang()
    s = msgid if lg == "fa" else catalog(lg).get(msgid, msgid)
    return s.format(**kw) if kw else s


def digits(s) -> str:
    """Persian digits in fa, Latin digits in en."""
    s = str(s)
    return s.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")) if lang() == "fa" else s
