"""Owner-defined scheduled prompts ("every Thursday 18:00 ask me X")."""
from katix.i18n import tr
from datetime import datetime, timezone

from ..core import settings as ST
from ..core.jalali import tz


async def run_scheduled_prompts(app, now_utc=None):
    S = ST.current()
    if S.get("system.panic"):
        return
    con = app.state.db
    now = (now_utc or datetime.now(timezone.utc)).astimezone(tz())
    key = now.date().isoformat()
    iran_wd = (now.weekday() - 5) % 7          # 0 = Saturday
    for p in con.execute("SELECT * FROM scheduled_prompts WHERE enabled=1"):
        if p["last_run_key"] == key or (p["weekday"] is not None and p["weekday"] != iran_wd) or now.strftime("%H:%M") < p["at_time"]:
            continue
        con.execute("UPDATE scheduled_prompts SET last_run_key=? WHERE id=?", (key, p["id"]))
        text, err = await app.state.brain_service.ask_text(f"prompt:{p['id']}", p["prompt"], tools=False)
        await app.state.notifier.notify("report", f"📌 {p['title']}\n\n" + (text if not err else tr("(مدل در دسترس نبود)")))
