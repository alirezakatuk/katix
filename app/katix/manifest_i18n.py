"""The web app manifest is served per UI language (REQ-006). web/manifest.webmanifest holds the English texts; in Persian they are replaced
with the msgids below (Persian), which also have an English entry in locales/en.json (a test keeps the two in sync)."""
import json
import os

FA = {
    "Katix — Personal assistant": "Katix — دستیار شخصی",
    "Your personal assistant: chat, tasks, health, monitoring and instant notifications": "دستیار شخصی شما: گفتگو، کارها، سلامت، پایش و اعلان‌های فوری",
    "New task": "وظیفه جدید", "Task": "وظیفه", "Chat with Katix": "گفتگو با Katix", "Chat": "گفتگو", "Log health": "ثبت سلامت", "Health": "سلامت", "Today": "امروز",
}
PATH = os.path.join(os.path.dirname(__file__), "web", "manifest.webmanifest")


def build(lang: str) -> dict:
    m = json.load(open(PATH, encoding="utf8"))
    if lang == "fa":
        m["lang"], m["dir"] = "fa", "rtl"
        m["name"], m["description"] = FA[m["name"]], FA[m["description"]]
        for sc in m.get("shortcuts", []):
            sc["name"], sc["short_name"] = FA[sc["name"]], FA[sc["short_name"]]
    return m
