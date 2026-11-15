"""One conversation turn, shared by the web API and Telegram."""
from katix.i18n import tr
import json

from ..core.db import utcnow
from ..core.settings import current
from .guides import guide_for

ERR_FA = {
    "budget_exceeded": "سقف مصرف مجاز مدل برای این ساعت/روز تمام شده است. بعداً دوباره امتحان کنید.",
    "rate_limited": "محدودیت اشتراک Claude فعال شده است؛ کمی بعد دوباره تلاش کنید.",
    "timeout": "مدل زمان زیادی گرفت و متوقف شد.",
    "no_token": "Katix هنوز به Claude وصل نشده است. توکن را در تنظیمات ← شخصیت و مغز وارد کنید (ساخت توکن: دستور setup-token روی سرور). بقیه‌ی بخش‌ها بدون آن هم کار می‌کنند.",
    "claude_cli_missing": "Claude روی سرور نصب نیست.",
    "panic": "حالت اضطراری فعال است؛ فراخوانی‌های خودکار مدل متوقف شده‌اند.",
    "brain_failed": "خطایی در پاسخ‌گویی پیش آمد.",
}


def new_conversation(con, title, channel):
    now = utcnow()
    return con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES (?,?,?,?)",
                       (title[:40], channel, now, now)).lastrowid


CHIP_FA = {
    "add_task": ("task", lambda a, r: tr("وظیفه «{p1}» اضافه شد", p1=(a.get('title') or '')[:40])),
    "update_task": ("task", lambda a, r: tr("وظیفه به‌روز شد") + (tr(" و انجام شد") if a.get("status") == "done" else "")),
    "list_tasks": ("task", lambda a, r: tr("فهرست وظایف را دید")),
    "add_note": ("note", lambda a, r: tr("یادداشت ذخیره شد")), "search_notes": ("note", lambda a, r: tr("در یادداشت‌ها جست‌وجو کرد")),
    "add_goal": ("goal", lambda a, r: tr("هدف «{p1}» ساخته شد", p1=(a.get('title') or '')[:40])), "update_goal": ("goal", lambda a, r: tr("پیشرفت هدف به‌روز شد")),
    "list_goals": ("goal", lambda a, r: tr("اهداف را دید")),
    "add_reminder": ("bell", lambda a, r: tr("یادآور «{p1}» تنظیم شد", p1=(a.get('text') or '')[:40])), "list_reminders": ("bell", lambda a, r: tr("یادآورها را دید")),
    "server_status": ("server", lambda a, r: tr("وضعیت سرورها را بررسی کرد")), "summarize_logs": ("server", lambda a, r: tr("لاگ {p1} را خلاصه کرد", p1=a.get('source', ''))),
    "propose_action": ("shield", lambda a, r: tr("کار «{p1}» را برای تأیید شما پیشنهاد داد", p1=a.get('action', ''))),
    "log_health": ("heart", lambda a, r: tr("ثبت سلامت انجام شد")), "health_today": ("heart", lambda a, r: tr("وضعیت سلامت امروز را دید")),
    "news_digest": ("news", lambda a, r: tr("چکیده خبر را خواند")), "draft_content": ("content", lambda a, r: tr("پیش‌نویس پست ساخت (منتظر تأیید شما)")),
    "remember": ("brain", lambda a, r: tr("چیزی را به خاطر سپرد")), "forget": ("brain", lambda a, r: tr("چیزی را فراموش کرد")),
    "get_setting": ("settings", lambda a, r: tr("تنظیم {p1} را خواند", p1=a.get('key', ''))), "propose_setting_change": ("settings", lambda a, r: tr("تغییر یک تنظیم را پیشنهاد داد")),
    "today": ("clock", lambda a, r: tr("تاریخ و ساعت را دید")),
}


def make_chip(name, args, result):
    kind, fn = CHIP_FA.get(name, ("tool", lambda a, r: name))
    chip = {"tool": name, "kind": kind, "text": fn(args or {}, result)}
    if isinstance(result, dict) and result.get("approval_id"):
        chip["approval_id"] = result["approval_id"]
    return chip


class Turn:
    """Collects the tool activity of the turn that is currently talking to the model (tools run in other threads/processes)."""

    def __init__(self):
        self.chips = []
        self._sent = 0

    def record(self, name, args, result):
        self.chips.append(make_chip(name, args, result))

    def drain(self):
        new = self.chips[self._sent:]
        self._sent = len(self.chips)
        return new


async def stream_turn(app, conv_id, text, purpose="chat"):
    """Yields {'type': delta|done|error, ...}. Persists user message first, assistant message on success."""
    con = app.state.db
    hist = [dict(x) for x in con.execute(
        "SELECT role,content FROM messages WHERE conv_id=? ORDER BY id DESC LIMIT ?", (conv_id, current().get("brain.context_messages")))][::-1]
    con.execute("INSERT INTO messages(conv_id,role,content,created_at) VALUES (?,?,?,?)", (conv_id, "user", text, utcnow()))
    turn = Turn()
    app.state.active_turn = turn
    async for ev in app.state.brain_service.ask(purpose, hist, text, tools=True):
        for chip in turn.drain():
            yield {"type": "tool", **chip}
        if ev["type"] == "done":
            con.execute("INSERT INTO messages(conv_id,role,content,created_at,tools) VALUES (?,?,?,?,?)",
                        (conv_id, "assistant", ev["text"], utcnow(), json.dumps(turn.chips, ensure_ascii=False) if turn.chips else None))
            app.state.active_turn = None
            con.execute("UPDATE conversations SET updated_at=? WHERE id=?", (utcnow(), conv_id))
            yield ev
        elif ev["type"] == "error":
            yield {"type": "error", "code": ev["code"], "message": tr(ERR_FA.get(ev["code"], ERR_FA["brain_failed"])), "guide": guide_for(ev["code"])}
        else:
            yield ev
