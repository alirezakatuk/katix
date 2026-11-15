"""Phase 9 voice against the REAL engines (Piper fa TTS + faster-whisper tiny) running inside the 450 MB-capped app container."""
import os, time
import fake_services as F


def run(C, check, sse):
    if os.environ.get("E2E_VOICE") != "1":
        return

    @check("voice: models visible, real TTS->STT round trip works under the container memory cap")
    def _():
        st = C.get("/api/voice/status").json()
        assert st["stt_installed"] and st["tts_installed"], st
        r = C.post("/api/voice/test", timeout=240).json()
        assert r["ok"] is True and len(r["heard"]) > 3 and r["audio_bytes"] > 1000, r

    audio = {}

    @check("voice: /speak returns real Ogg/Opus; /transcribe understands it")
    def _():
        r = C.post("/api/voice/speak", json={"text": "سلام، امروز هوا خیلی خوب است."}, timeout=120)
        assert r.status_code == 200 and r.content[:4] == b"OggS" and r.headers["content-type"] == "audio/ogg"
        audio["ogg"] = r.content
        t = C.post("/api/voice/transcribe", content=r.content, headers={"Content-Type": "audio/ogg"}, timeout=240).json()["text"]
        assert len(t) > 5, t

    @check("voice: Telegram voice note -> STT -> chat -> reply (+ voice reply when enabled)")
    def _():
        F.STATE["voice_bytes"] = audio["ogg"]
        assert C.put("/api/settings", json={"changes": {"telegram.voice_replies": True}}).status_code == 200
        n0 = len(F.tg_texts())
        F.tg_push_voice()
        assert F.wait_for(lambda: any(t.startswith("🎙️") for t in F.tg_texts()[n0:]), 120), F.tg_texts()[n0:]
        assert F.wait_for(lambda: len(F.voice_sent()) >= 1, 90)
        F.tg_push_voice(uid=999, chat=999)                      # stranger: ignored
        time.sleep(5)
        assert not any("999" in str(x) for x in F.tg_texts()[n0 + 1:])
        assert C.put("/api/settings", json={"changes": {"telegram.voice_replies": False}}).status_code == 200

    @check("voice: oversized audio refused; module switch")
    def _():
        assert C.post("/api/voice/transcribe", content=b"x" * 5_200_000, headers={"Content-Type": "audio/webm"}).status_code == 413
        assert C.put("/api/settings", json={"changes": {"modules.voice.enabled": False}}).status_code == 200
        assert C.get("/api/voice/status").status_code == 404
        assert C.put("/api/settings", json={"changes": {"modules.voice.enabled": True}}).status_code == 200
