"""Guidance cards for 'not configured' situations: shown by the UI as a neutral card (icon, short Persian text, the command in an LTR block with a copy button, a primary
button that deep-links to the right setting) instead of a red error. The same payload is attached to chat errors and to HTTP errors of model-backed actions."""
from katix.i18n import tr

GUIDES = {
    "no_token": {"icon": "lock", "title": "Katix هنوز به Claude وصل نیست",
                 "text": "برای گفتگو و گزارش‌های هوشمند یک توکن اشتراک لازم است. دستور زیر را یک بار روی سرور اجرا کنید و خروجی را در تنظیمات بگذارید. بقیه‌ی بخش‌ها (وظایف، یادداشت‌ها، پایش و …) بدون آن هم کار می‌کنند.",
                 "command": "claude setup-token", "action": {"label": "وارد کردن توکن", "link": "#/settings/brain"}},
    "claude_cli_missing": {"icon": "tool", "title": "Claude روی سرور نصب نیست",
                           "text": "تصویر Katix روی سرور بدون ابزار Claude ساخته شده است. مدیر سرور باید آن را دوباره بسازد.",
                           "command": "./build.sh", "action": {"label": "وضعیت سیستم", "link": "#/settings/sysinfo"}},
    "budget_exceeded": {"icon": "clock", "title": "سقف مصرف مدل پر شده است",
                        "text": "برای جلوگیری از مصرف بی‌رویه‌ی اشتراک، فراخوانی‌های این ساعت/روز متوقف شده‌اند. بعداً دوباره امتحان کنید یا سقف را بالا ببرید.",
                        "action": {"label": "تغییر سقف", "link": "#/settings/brain"}},
    "panic": {"icon": "alert", "title": "حالت اضطراری فعال است",
              "text": "همه‌ی فراخوانی‌های خودکار مدل متوقف شده‌اند. برای ادامه، حالت اضطراری را در تنظیمات خاموش کنید.",
              "action": {"label": "رفتن به تنظیمات حساب", "link": "#/settings/account"}},
    "rate_limited": {"icon": "clock", "title": "محدودیت اشتراک Claude",
                     "text": "اشتراک Claude موقتاً به سقف خود رسیده است؛ کمی بعد دوباره تلاش کنید."},
}


def guide_for(code):
    g = GUIDES.get(code)
    if not g:
        return None
    out = {**g, "title": tr(g["title"]), "text": tr(g["text"])}
    if g.get("action"):
        out["action"] = {**g["action"], "label": tr(g["action"]["label"])}
    return out
