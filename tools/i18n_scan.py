"""REQ-006 helpers: list the Persian msgids used by the Python code (every Persian string constant must have an English entry in
app/katix/locales/en.json) and the Persian letters found in JS/HTML outside the locale files."""
import ast
import glob
import json
import os
import re

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
APP = os.path.join(ROOT, "app", "katix")
LETTER = re.compile("[\u0621-\u064a\u0671-\u06d3\u06fa-\u06ff\u060c\u061b\u061f\u066a-\u066c]")   # Arabic-script letters + Persian punctuation (comma, semicolon, question mark, percent, decimal/thousands separators); digits are not text
# Persian text that is DATA, not UI text: exempt from translation (file -> constants)
MONTHS_WEEKDAYS_FA = ["آبان", "آذر", "اردیبهشت", "اسفند", "بهمن", "تیر", "جمعه", "خرداد", "دوشنبه", "دی", "سه‌شنبه", "شنبه", "شهریور", "فروردین", "مرداد", "مهر", "پنجشنبه", "چهارشنبه", "یکشنبه"]
PY_ALLOW = {
    "demo.py": None,                                        # demo dataset has its own per-language tables
    "modules/voice.py": {"سلام Katix"},                      # fake STT transcript used by tests
    "modules/news.py": {"من", "من ", "[,،\\n]"},      # owner's "mine" marker inside a channel-list note + list separator regex
    "core/jalali.py": set(MONTHS_WEEKDAYS_FA),               # Persian month/weekday tables (English tables sit next to them)
    "i18n.py": None,                                         # defines the letter ranges
    "core/security.py": None,                                # digit/separator tables only
}


def py_msgids():
    out = {}
    for f in sorted(glob.glob(os.path.join(APP, "**", "*.py"), recursive=True)):
        rel = os.path.relpath(f, APP)
        allow = PY_ALLOW.get(rel, set())
        if allow is None:
            continue
        tree = ast.parse(open(f, encoding="utf8").read())
        doc = {n.body[0].value for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
               and n.body and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and n not in doc and LETTER.search(n.value) and n.value not in allow:
                out.setdefault(n.value, []).append(f"{rel}:{n.lineno}")
    return out


def js_letters():
    """-> [(file, line, text)] for Persian letters in JS/HTML/CSS/JSON-manifest outside locale files and comments."""
    hits = []
    for pat in ("web/**/*.js", "web/**/*.html", "web/**/*.css", "web/**/*.webmanifest"):
        for f in glob.glob(os.path.join(APP, pat), recursive=True):
            if "/locales/" in f:
                continue
            for i, line in enumerate(open(f, encoding="utf8"), 1):
                code = re.sub(r"(^|\s)//.*$", "", line)
                if LETTER.search(code):
                    hits.append((os.path.relpath(f, APP), i, line.strip()[:100]))
    return hits


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["py"]:
        for k in py_msgids():
            print(json.dumps(k, ensure_ascii=False))
    else:
        for h in js_letters():
            print(*h)
