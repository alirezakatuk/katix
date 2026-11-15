"""Telegram front door: long polling, owner-only. Plain text only (no parse_mode) so model output can't inject markup."""
from katix.i18n import tr
import asyncio

import httpx

from ..brain.chat_service import new_conversation, stream_turn
from ..core.db import audit

MAX_LEN = 4000


def split_text(text, n=MAX_LEN):
    out = []
    while len(text) > n:
        cut = text.rfind("\n", 0, n)
        cut = cut if cut > n // 2 else n
        out.append(text[:cut]); text = text[cut:].lstrip("\n")
    out.append(text)
    return out


class TelegramClient:
    def __init__(self, token, owner_id, base="https://api.telegram.org", client=None):
        self.owner_id = int(owner_id)
        self.url = f"{base}/bot{token}/"
        self.file_url = f"{base}/file/bot{token}/"
        self.http = client or httpx.AsyncClient(timeout=40)

    async def call(self, method, **params):
        r = await self.http.post(self.url + method, json=params)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"telegram {method} failed: {str(data.get('description',''))[:100]}")
        return data["result"]

    async def send_message(self, text, buttons=None, chat_id=None):
        markup = None
        if buttons:  # [[(label, callback_data), ...], ...]
            markup = {"inline_keyboard": [[{"text": l, "callback_data": d} for l, d in row] for row in buttons]}
        parts = split_text(text or "…")
        for i, p in enumerate(parts):
            kw = {"reply_markup": markup} if markup and i == len(parts) - 1 else {}
            await self.call("sendMessage", chat_id=chat_id or self.owner_id, text=p, **kw)

    async def download(self, file_path, max_bytes=5_000_000):
        r = await self.http.get(self.file_url + file_path)
        r.raise_for_status()
        if len(r.content) > max_bytes:
            raise RuntimeError("file too large")
        return r.content

    async def send_voice(self, audio: bytes, chat_id=None):
        r = await self.http.post(self.url + "sendVoice", data={"chat_id": str(chat_id or self.owner_id)}, files={"voice": ("reply.ogg", audio, "audio/ogg")})
        if not r.json().get("ok"):
            raise RuntimeError("telegram sendVoice failed")

    async def typing(self):
        try:
            await self.call("sendChatAction", chat_id=self.owner_id, action="typing")
        except Exception:
            pass


class TelegramBot:
    def __init__(self, app, client: TelegramClient):
        self.app, self.tg, self.con = app, client, app.state.db
        self.callbacks = {}        # prefix -> async handler(data) -> text   (approvals register here in phase 6)
        self.voice_handler = self._voice
        self.callbacks["ap:"] = self._approval_callback

    def _offset(self):
        r = self.con.execute("SELECT value FROM kv_state WHERE key='tg_offset'").fetchone()
        return int(r[0]) if r else 0

    def _set_offset(self, v):
        self.con.execute("INSERT INTO kv_state(key,value) VALUES ('tg_offset',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(v),))

    def is_owner(self, upd):
        src = upd.get("message") or upd.get("callback_query") or {}
        msg = upd.get("message") or src.get("message") or {}
        frm, chat = src.get("from") or {}, msg.get("chat") or {}
        return frm.get("id") == self.tg.owner_id and chat.get("id") == self.tg.owner_id and chat.get("type") == "private"

    def _conv(self):
        r = self.con.execute("SELECT id FROM conversations WHERE channel='telegram' ORDER BY id DESC LIMIT 1").fetchone()
        return r[0] if r else new_conversation(self.con, tr("تلگرام"), "telegram")

    async def handle_update(self, upd):
        if not self.is_owner(upd):
            frm = (upd.get("message") or upd.get("callback_query") or {}).get("from") or {}
            audit(self.con, "telegram", "unauthorized_update_dropped", {"from_id": frm.get("id")})
            return  # silent: no reply, no content logged
        if "callback_query" in upd:
            cq = upd["callback_query"]
            data = cq.get("data", "")
            text = tr("نامعتبر")
            for prefix, h in self.callbacks.items():
                if data.startswith(prefix):
                    text = await h(data)
                    break
            try:
                await self.tg.call("answerCallbackQuery", callback_query_id=cq["id"], text=(text or "")[:150])
            except Exception:
                pass
            return
        msg = upd.get("message") or {}
        if msg.get("voice") or msg.get("audio"):
            await self.voice_handler(msg)
            return
        text = (msg.get("text") or "").strip()
        if not text:
            return
        if text.startswith("/approve"):
            await self._approve_command(text, msg)
            return
        if text == "/start":
            await self.tg.send_message(tr("سلام! من Katix هستم. هر چه می‌خواهید بنویسید."))
            return
        if text == "/new":
            new_conversation(self.con, tr("تلگرام"), "telegram")
            await self.tg.send_message(tr("گفتگوی جدید شروع شد."))
            return
        await self.tg.typing()
        final, err = "", None
        async for ev in stream_turn(self.app, self._conv(), text[:8000], purpose="telegram"):
            if ev["type"] == "done":
                final = ev["text"]
            elif ev["type"] == "error":
                err = ev["message"]
        await self.tg.send_message(final or err or "…")

    async def _voice(self, msg):
        """Voice note -> local STT -> normal chat turn (the transcript is flagged as possibly misheard) -> text (+ voice) reply."""
        from ..core.settings import current
        from ..modules.voice import VoiceError
        S = current()
        if not S.get("modules.voice.enabled") or not S.get("voice.input_enabled"):
            await self.tg.send_message(tr("پیام صوتی فعال نیست؛ لطفاً متن بفرستید."))
            return
        media = msg.get("voice") or msg.get("audio") or {}
        if (media.get("duration") or 0) > S.get("voice.max_seconds"):
            await self.tg.send_message(tr("پیام صوتی خیلی طولانی است."))
            return
        await self.tg.typing()
        try:
            info = await self.tg.call("getFile", file_id=media["file_id"])
            audio = await self.tg.download(info["file_path"])
            text = await self.app.state.voice.transcribe(audio)
        except VoiceError as e:
            await self.tg.send_message("⚠️ " + (e.message or e.code))
            return
        except Exception:
            await self.tg.send_message(tr("⚠️ دریافت یا تشخیص پیام صوتی ناموفق بود."))
            return
        if not text.strip():
            await self.tg.send_message(tr("چیزی نشنیدم؛ دوباره بفرستید."))
            return
        flagged = tr("[پیام صوتی؛ متن تشخیص‌داده‌شده ممکن است خطا داشته باشد — اگر مطمئن نیستی بپرس]\n") + text
        final, err = "", None
        async for ev in stream_turn(self.app, self._conv(), flagged[:8000], purpose="telegram"):
            if ev["type"] == "done":
                final = ev["text"]
            elif ev["type"] == "error":
                err = ev["message"]
        await self.tg.send_message(f"🎙️ «{text[:300]}»\n\n" + (final or err or "…"))
        if final and S.get("telegram.voice_replies"):
            try:
                await self.tg.send_voice(await self.app.state.voice.speak(final))
            except Exception:
                pass

    async def _approval_callback(self, data):
        from ..modules import servers as SV
        from .executor import ExecError
        _, aid, yn = (data.split(":") + ["", ""])[:3]
        row = self.con.execute("SELECT risk FROM approvals WHERE id=?", (aid,)).fetchone()
        if not row:
            return tr("نامعتبر")
        try:
            if yn == "n":
                await asyncio.to_thread(SV.decide, self.app, aid, False, None, "telegram")
                return tr("رد شد")
            if row["risk"] == "risky":
                await self.tg.send_message(tr("این کار پرخطر است. کد «اجراکننده» را به این شکل بفرستید:\n/approve {aid} 123456", aid=aid))
                return tr("کد لازم است")
            it = await asyncio.to_thread(SV.decide, self.app, aid, True, None, "telegram")
            await self.tg.send_message((tr("✅ اجرا شد") if it["status"] == "executed" else tr("⚠️ اجرا ناموفق بود")) + f" ({aid})")
            return tr("انجام شد")
        except ExecError as e:
            return (e.message or e.code)[:150]

    async def _approve_command(self, text, msg):
        from ..modules import servers as SV
        from .executor import ExecError
        parts = text.split()
        if len(parts) != 3:
            await self.tg.send_message(tr("قالب: /approve شناسه کد"))
            return
        try:
            it = await asyncio.to_thread(SV.decide, self.app, parts[1], True, parts[2], "telegram")
            await self.tg.send_message((tr("✅ اجرا شد") if it["status"] == "executed" else tr("⚠️ اجرا ناموفق بود")) + f" ({parts[1]})")
        except ExecError as e:
            await self.tg.send_message("❌ " + (e.message or e.code))
        try:  # remove the message that contains the one-time code
            await self.tg.call("deleteMessage", chat_id=self.tg.owner_id, message_id=msg.get("message_id"))
        except Exception:
            pass

    async def poll_once(self, timeout=25):
        ups = await self.tg.call("getUpdates", offset=self._offset(), timeout=timeout, allowed_updates=["message", "callback_query"])
        for u in ups:
            try:
                await self.handle_update(u)
            except Exception as e:
                import logging
                logging.getLogger("katix.telegram").warning("update handling failed: %s", type(e).__name__)  # class only, never content
            self._set_offset(u["update_id"] + 1)
        return len(ups)

    async def run_forever(self):
        backoff = 1
        while True:
            try:
                await self.poll_once()
                backoff = 1
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)


class TelegramCtl:
    """Owns the Telegram client/bot/poll task and rebuilds them live when settings change (no restart)."""

    def __init__(self, app):
        self.app, self.task, self.running = app, None, False
        app.state.telegram = None
        app.state.telegram_bot = None

    def _build(self):
        import os
        from ..core.settings import current
        S = current()
        tok, oid = S.get("telegram.bot_token"), S.get("telegram.owner_id")
        if not (S.get("modules.telegram.enabled") and tok and oid):
            return None, None
        base = os.environ.get("KATIX_TELEGRAM_API_BASE", "https://api.telegram.org")
        client = TelegramClient(tok, oid, base=base)
        return client, TelegramBot(self.app, client)

    async def _stop(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except BaseException:
                pass
            self.task = None

    def reload(self, keys=None):
        """Sync entry point used by settings listeners (runs inside request handlers -> event loop is running)."""
        self.app.state.telegram, self.app.state.telegram_bot = self._build()
        if self.task:
            self.task.cancel()
            self.task = None
        if self.running and self.app.state.telegram_bot:
            import asyncio
            self.task = asyncio.get_event_loop().create_task(self.app.state.telegram_bot.run_forever())

    def start(self):
        self.running = True
        self.reload()

    async def stop(self):
        self.running = False
        await self._stop()
