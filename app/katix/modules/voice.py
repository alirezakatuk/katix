"""Voice service: STT/TTS run in short-lived child processes (memory returns to the OS after each use). Models live in the
data volume and are installed only by an explicit owner action. A FakeVoice replaces this in tests."""
from katix.i18n import tr
import asyncio
import os
import sys
import tempfile

from ..core import settings as ST

MODELS_DIR = lambda: os.environ.get("KATIX_MODELS_DIR", "/data/models")
MAX_AUDIO = 5_000_000
TTS_MAX_CHARS = 1500
# measured on this server (tools/voice_bench.sh): peak RSS of the child process
STT_NEED_MB = {"tiny": 300, "base": 480}


class VoiceError(Exception):
    def __init__(self, code, message=""):
        super().__init__(code)
        self.code, self.message = code, message


def cgroup_limit_mb():
    for p in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            v = open(p).read().strip()
            return None if v == "max" else int(v) // 1_000_000
        except (OSError, ValueError):
            continue
    return None


class VoiceService:
    def __init__(self, app):
        self.app = app
        self.sem = None
        self.install_task = None

    def _sem(self):
        if self.sem is None:
            self.sem = asyncio.Semaphore(1)
        return self.sem

    def status(self):
        S = ST.current()
        d = MODELS_DIR()
        voice = S.get("voice.tts_voice")
        model = S.get("voice.stt_model")
        limit = cgroup_limit_mb()
        eff = model
        if limit is not None and STT_NEED_MB[model] + 120 > limit:
            eff = "tiny"  # protect the container from the OOM killer: the chosen model does not fit the memory cap
        return {"enabled": S.get("modules.voice.enabled"),
                "stt_installed": os.path.isdir(os.path.join(d, "whisper", f"models--Systran--faster-whisper-{eff}")),
                "tts_installed": os.path.exists(os.path.join(d, "piper", voice + ".onnx")),
                "stt_model": model, "stt_effective": eff, "memory_limit_mb": limit,
                "installing": bool(self.install_task and not self.install_task.done()),
                "last_error": self.app.state.db.execute("SELECT value FROM kv_state WHERE key='voice_install_error'").fetchone() and
                self.app.state.db.execute("SELECT value FROM kv_state WHERE key='voice_install_error'").fetchone()[0]}

    async def _run(self, argv, stdin=None, timeout=120):
        proc = await asyncio.create_subprocess_exec(sys.executable, "-m", *argv, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(proc.communicate(stdin.encode() if stdin is not None else None), timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            raise VoiceError("timeout", tr("پردازش صدا زمان زیادی گرفت."))
        if proc.returncode != 0:
            raise VoiceError("worker_failed", tr("پردازش صدا ناموفق بود."))
        return out

    async def transcribe(self, audio: bytes):
        S = ST.current()
        if not S.get("modules.voice.enabled") or not S.get("voice.input_enabled"):
            raise VoiceError("disabled", tr("ورودی صوتی خاموش است."))
        if not audio or len(audio) > MAX_AUDIO:
            raise VoiceError("bad_audio", tr("فایل صوتی نامعتبر یا بزرگ است."))
        st = self.status()
        if not st["stt_installed"]:
            raise VoiceError("not_installed", tr("مدل تشخیص گفتار نصب نشده است (تنظیمات ← صدا ← نصب)."))
        async with self._sem():
            with tempfile.NamedTemporaryFile(suffix=".audio", dir="/tmp") as f:
                f.write(audio)
                f.flush()
                out = await self._run(["katix.voice.stt_worker", f.name, st["stt_effective"], S.get("voice.stt_language"), MODELS_DIR()], timeout=180)
        import json
        r = json.loads(out.decode().strip().splitlines()[-1])
        if r["duration"] > S.get("voice.max_seconds"):
            raise VoiceError("too_long", tr("پیام صوتی طولانی‌تر از حد مجاز است."))
        from ..voice.pronounce import normalise_transcript
        return normalise_transcript(r["text"])

    async def speak(self, text: str) -> bytes:
        S = ST.current()
        if not S.get("modules.voice.enabled") or not S.get("voice.output_enabled"):
            raise VoiceError("disabled", tr("خروجی صوتی خاموش است."))
        if not self.status()["tts_installed"]:
            raise VoiceError("not_installed", tr("صدای فارسی نصب نشده است (تنظیمات ← صدا ← نصب)."))
        text = (text or "").strip()[:TTS_MAX_CHARS]
        if not text:
            raise VoiceError("empty", tr("متنی برای خواندن نیست."))
        async with self._sem():
            with tempfile.NamedTemporaryFile(suffix=".ogg", dir="/tmp") as f:
                await self._run(["katix.voice.tts_worker", f.name, S.get("voice.tts_voice"), str(S.get("voice.speed")), MODELS_DIR()], stdin=text, timeout=120)
                return open(f.name, "rb").read()

    def start_install(self):
        if self.install_task and not self.install_task.done():
            return False
        self.install_task = asyncio.get_running_loop().create_task(self._install())
        return True

    async def _install(self):
        S = ST.current()
        con = self.app.state.db
        con.execute("DELETE FROM kv_state WHERE key='voice_install_error'")
        try:
            await self._run(["katix.voice.installer", "tts", S.get("voice.tts_voice"), MODELS_DIR()], timeout=900)
            await self._run(["katix.voice.installer", "stt", S.get("voice.stt_model") if self.status()["stt_effective"] == S.get("voice.stt_model") else "tiny", MODELS_DIR()], timeout=1800)
        except Exception as e:
            con.execute("INSERT INTO kv_state(key,value) VALUES ('voice_install_error',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (type(e).__name__,))


class FakeVoice:
    """Test double: deterministic, no models."""

    def __init__(self, transcript="سلام Katix", fail=None):
        self.transcript, self.fail, self.spoken, self.heard = transcript, fail, [], []

    def status(self):
        return {"enabled": True, "stt_installed": True, "tts_installed": True, "stt_model": "tiny", "stt_effective": "tiny", "memory_limit_mb": None, "installing": False, "last_error": None}

    async def transcribe(self, audio):
        if self.fail:
            raise VoiceError(self.fail, tr("خطای آزمایشی"))
        self.heard.append(audio)
        return self.transcript

    async def speak(self, text):
        if self.fail:
            raise VoiceError(self.fail, tr("خطای آزمایشی"))
        self.spoken.append(text)
        return b"OggS" + text.encode()[:32]

    def start_install(self):
        return True
