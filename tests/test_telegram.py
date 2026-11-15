import asyncio
import pytest
from conftest import authed, env  # noqa
from fake_telegram import FakeTelegram
from katix.integrations.telegram import TelegramBot, TelegramClient, split_text
from katix.core.notifier import Notifier
from katix.modules import productivity as P
from katix.modules.reminder_job import deliver_due_reminders


def setup_bot(app):
    fake = FakeTelegram()
    tg = TelegramClient("TOKEN", 42, client=fake.client())
    bot = TelegramBot(app, tg)
    app.state.notifier = Notifier(app.state.db, lambda: tg)
    return fake, bot


def test_non_owner_ignored_silently(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    fake.push(fake.msg("hello", uid=666, chat=666))
    fake.push(fake.msg("hi from owner id but in group", uid=42, chat=-100, chat_type="group"))
    asyncio.run(bot.poll_once(0))
    assert fake.sent == []
    rows = app.state.db.execute("SELECT detail FROM audit_log WHERE event='unauthorized_update_dropped'").fetchall()
    assert len(rows) == 2 and all("hello" not in r[0] and "group" not in r[0] for r in rows)


def test_owner_text_roundtrip_and_offset(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    fake.push(fake.msg("سلام", update_id=10))
    assert asyncio.run(bot.poll_once(0)) == 1
    assert fake.texts() == ["پاسخ: سلام"]
    assert asyncio.run(bot.poll_once(0)) == 0  # offset advanced: not re-processed
    assert app.state.db.execute("SELECT value FROM kv_state WHERE key='tg_offset'").fetchone()[0] == "11"
    # conversation is persisted and visible in the web UI list
    assert any(x["channel"] == "telegram" for x in authed(env)[1].get("/api/conversations").json())


def test_callback_from_stranger_ignored_and_owner_handled(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    seen = []

    async def h(data):
        seen.append(data); return "ok"
    bot.callbacks["t:"] = h
    cb = lambda uid: {"update_id": 5 + uid, "callback_query": {"id": "q", "from": {"id": uid}, "data": "t:1",
                      "message": {"chat": {"id": uid, "type": "private"}}}}
    fake.push(cb(7)); fake.push(cb(42))
    asyncio.run(bot.poll_once(0))
    assert seen == ["t:1"]


def test_brain_error_goes_to_owner_in_persian(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    fake.push(fake.msg("FAIL"))
    asyncio.run(bot.poll_once(0))
    assert "خطا" in fake.texts()[0]


def test_long_message_split():
    parts = split_text("a\n" * 5000)
    assert len(parts) >= 3 and all(len(p) <= 4000 for p in parts)


def test_reminder_delivery_once(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    P.add_reminder(app.state.db, "قرص", "2020-01-01 08:00")
    asyncio.run(deliver_due_reminders(app)); asyncio.run(deliver_due_reminders(app))
    assert fake.texts() == ["⏰ یادآوری: قرص"]
    notes = authed(env)[1].get("/api/notifications").json()
    assert len(notes) == 1 and notes[0]["kind"] == "reminder"


def test_telegram_down_does_not_lose_web_notification(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    fake.fail_send = True
    P.add_reminder(app.state.db, "x", "2020-01-01 08:00")
    asyncio.run(deliver_due_reminders(app))
    assert app.state.db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 1


def test_voice_without_handler_says_so(env):
    app, c, _ = env
    fake, bot = setup_bot(app)
    u = fake.msg("")
    u["message"]["voice"] = {"file_id": "f"}
    fake.push(u)
    asyncio.run(bot.poll_once(0))
    assert "نصب" in fake.texts()[0] or "صوتی" in fake.texts()[0]
