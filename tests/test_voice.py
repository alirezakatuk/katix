import asyncio, itertools, json
import pytest
from conftest import authed, env, login, sse  # noqa
from fake_telegram import FakeTelegram
from katix.integrations.telegram import TelegramBot, TelegramClient
from katix.core.notifier import Notifier
from katix.modules import voice as V
from katix.modules.voice import FakeVoice, VoiceService


def tg(app, voice=None):
    fake = FakeTelegram()
    client = TelegramClient("T", 42, client=fake.client())
    bot = TelegramBot(app, client)
    app.state.telegram, app.state.telegram_bot = client, bot
    app.state.notifier = Notifier(app.state.db, lambda: client)
    app.state.voice = voice or FakeVoice()
    return fake, bot


_ids = itertools.count(500)


def voice_msg(fake, **kw):
    u = fake.msg("")
    u["message"]["voice"] = {"file_id": "abc", "duration": kw.get("duration", 5)}
    u["update_id"] = next(_ids)
    fake.push(u)


def test_transcribe_api_roundtrip_and_limits(env):
    app, c = authed(env)
    app.state.voice = FakeVoice("سلام ببین")
    r = c.post("/api/voice/transcribe", content=b"\x1aE\xdf\xa3" + b"x" * 100, headers={"Content-Type": "audio/webm"})
    assert r.status_code == 200 and r.json() == {"text": "سلام ببین"} and app.state.voice.heard
    assert c.post("/api/voice/transcribe", content=b"x" * 5_100_000, headers={"Content-Type": "audio/webm"}).status_code == 413
    app.state.voice = FakeVoice(fail="timeout")
    assert c.post("/api/voice/transcribe", content=b"abc", headers={"Content-Type": "audio/webm"}).status_code == 503


def test_speak_api_returns_audio_and_validates(env):
    app, c = authed(env)
    app.state.voice = FakeVoice()
    r = c.post("/api/voice/speak", json={"text": "سلام"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/ogg" and r.content.startswith(b"OggS")
    assert c.post("/api/voice/speak", json={}).status_code == 422
    assert app.state.brain_service.brain.calls == []                       # speaking never touches the model


def test_unauthenticated_and_module_switch(env):
    app, c, secret = env
    assert c.post("/api/voice/transcribe", content=b"x").status_code in (401, 403)
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    c.put("/api/settings", json={"changes": {"modules.voice.enabled": False}})
    assert c.get("/api/voice/status").status_code == 404 and c.post("/api/voice/speak", json={"text": "x"}).status_code == 404


def test_real_service_reports_not_installed_cleanly(env, tmp_path, monkeypatch):
    app, c = authed(env)
    monkeypatch.setenv("KATIX_MODELS_DIR", str(tmp_path))
    app.state.voice = VoiceService(app)
    st = c.get("/api/voice/status").json()
    assert st["stt_installed"] is False and st["tts_installed"] is False
    r = c.post("/api/voice/transcribe", content=b"abc", headers={"Content-Type": "audio/webm"})
    assert r.status_code == 409 and "نصب" in r.json()["detail"]["message"]
    assert c.post("/api/voice/speak", json={"text": "x"}).status_code == 409
    assert c.post("/api/voice/test").json()["ok"] is False


def test_model_choice_is_downgraded_when_memory_cap_is_too_small(env, monkeypatch):
    app, c = authed(env)
    svc = VoiceService(app)
    app.state.settings.apply({"voice.stt_model": "base"})
    monkeypatch.setattr(V, "cgroup_limit_mb", lambda: 450)
    assert svc.status()["stt_effective"] == "tiny" and svc.status()["stt_model"] == "base"
    monkeypatch.setattr(V, "cgroup_limit_mb", lambda: 900)
    assert svc.status()["stt_effective"] == "base"
    monkeypatch.setattr(V, "cgroup_limit_mb", lambda: None)
    assert svc.status()["stt_effective"] == "base"


def test_worker_failure_and_timeout_are_mapped(env, tmp_path, monkeypatch):
    app, c = authed(env)
    monkeypatch.setenv("KATIX_MODELS_DIR", str(tmp_path))
    (tmp_path / "whisper" / "models--Systran--faster-whisper-tiny").mkdir(parents=True)
    svc = VoiceService(app)
    # models dir looks installed but is empty: the child fails -> a clean error, not a crash
    with pytest.raises(V.VoiceError) as e:
        asyncio.run(svc.transcribe(b"not audio"))
    assert e.value.code == "worker_failed"


def test_install_is_single_flight(env, monkeypatch):
    app, c = authed(env)
    svc = VoiceService(app)
    calls = []

    async def fake_run(argv, stdin=None, timeout=120):
        calls.append(argv[0]); await asyncio.sleep(0.05); return b"ok"
    monkeypatch.setattr(svc, "_run", fake_run)

    async def go():
        a = svc.start_install(); b = svc.start_install()
        await svc.install_task
        return a, b
    a, b = asyncio.run(go())
    assert (a, b) == (True, False) and calls == ["katix.voice.installer", "katix.voice.installer"]


# ---------- Telegram voice
def test_voice_note_becomes_a_flagged_chat_turn_and_text_reply(env):
    app, c, _ = env
    fake, bot = tg(app, FakeVoice("یادآوری کن فردا به دکتر بروم"))
    voice_msg(fake)
    asyncio.run(bot.poll_once(0))
    call = app.state.brain_service.brain.calls[-1]
    assert "یادآوری کن فردا به دکتر بروم" in call["text"] and "ممکن است خطا" in call["text"]         # brain is told it may be misheard
    reply = fake.texts()[-1]
    assert reply.startswith("🎙️ «یادآوری کن فردا به دکتر بروم»")
    assert not any(m == "sendVoice" for m, _ in fake.sent)                                          # voice replies are off by default


def test_voice_replies_setting_sends_voice_note(env):
    app, c, _ = env
    fake, bot = tg(app)
    app.state.settings.apply({"telegram.voice_replies": True})
    voice_msg(fake)
    asyncio.run(bot.poll_once(0))
    assert any(m == "sendVoice" and p["multipart_bytes"] > 50 for m, p in fake.sent) and app.state.voice.spoken


def test_voice_edge_cases(env):
    app, c, _ = env
    fake, bot = tg(app, FakeVoice(transcript="  "))
    voice_msg(fake)
    asyncio.run(bot.poll_once(0))
    assert "چیزی نشنیدم" in fake.texts()[-1] and app.state.brain_service.brain.calls == []
    fake.updates.clear(); voice_msg(fake, duration=9999)
    asyncio.run(bot.poll_once(0))
    assert "طولانی" in fake.texts()[-1]
    app.state.voice = FakeVoice(fail="not_installed")
    fake.updates.clear(); voice_msg(fake)
    asyncio.run(bot.poll_once(0))
    assert "⚠️" in fake.texts()[-1]
    app.state.settings.apply({"modules.voice.enabled": False})
    fake.updates.clear(); voice_msg(fake)
    asyncio.run(bot.poll_once(0))
    assert "فعال نیست" in fake.texts()[-1]


def test_stranger_voice_note_is_ignored_and_never_downloaded(env):
    app, c, _ = env
    fake, bot = tg(app)
    u = fake.msg("", uid=666, chat=666)
    u["message"]["voice"] = {"file_id": "x", "duration": 3}
    fake.push(u)
    asyncio.run(bot.poll_once(0))
    assert fake.sent == [] and app.state.voice.heard == []


def test_voice_registry_settings_validation(env):
    app, c = authed(env)
    assert c.put("/api/settings", json={"changes": {"voice.speed": 20}}).status_code == 422
    assert c.put("/api/settings", json={"changes": {"voice.stt_model": "large"}}).status_code == 422
    assert c.put("/api/settings", json={"changes": {"voice.speed": 120, "voice.autoplay": True, "voice.stt_model": "base"}}).status_code == 200
