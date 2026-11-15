from katix.i18n import tr
from ..core.db import utcnow
from . import productivity as P


async def deliver_due_reminders(app):
    from ..core.settings import current as _cur
    if not _cur().get("modules.reminders.enabled"):
        return
    con = app.state.db
    for r in P.due_reminders(con, utcnow()):
        await app.state.notifier.notify("reminder", tr("⏰ یادآوری: ") + r["text"], title=tr("یادآوری"), link=f"/#/act/reminder/{r['id']}", tag=f"rem-{r['id']}",
                                        actions=[("done", tr("انجام شد"), f"/#/today?do=rem_done&id={r['id']}"), ("snooze", tr("۱ ساعت بعد"), f"/#/today?do=rem_snooze&id={r['id']}")])
        P.mark_reminder_sent(con, r["id"])
        await app.state.emit("reminder.fired", {"text": r["text"], "id": r["id"]})
