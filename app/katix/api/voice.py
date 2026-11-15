from katix.i18n import tr
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from ..modules.voice import MAX_AUDIO, VoiceError


class SpeakIn(BaseModel):
    text: str


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/api", dependencies=[Depends(app.state.require_session)])

    def fail(e: VoiceError):
        raise HTTPException(409 if e.code == "not_installed" else 503 if e.code in ("timeout", "worker_failed") else 422,
                            {"error": e.code, "message": e.message or e.code})

    @r.get("/voice/status")
    def status():
        return app.state.voice.status()

    @r.post("/voice/install")
    async def install():
        return {"started": app.state.voice.start_install()}

    @r.post("/voice/transcribe")
    async def transcribe(request: Request):
        body = await request.body()
        if len(body) > MAX_AUDIO:
            raise HTTPException(413, {"error": "bad_audio", "message": tr("فایل صوتی بزرگ است.")})
        try:
            return {"text": await app.state.voice.transcribe(body)}
        except VoiceError as e:
            fail(e)

    @r.post("/voice/speak")
    async def speak(b: SpeakIn):
        try:
            audio = await app.state.voice.speak(b.text)
        except VoiceError as e:
            fail(e)
        return Response(audio, media_type="audio/ogg", headers={"Cache-Control": "no-store"})

    @r.post("/voice/test")
    async def test():
        """Round trip: speak a sentence, then transcribe it. Proves both engines work on this server."""
        try:
            audio = await app.state.voice.speak(tr("سلام، این یک آزمایش است."))
            return {"ok": True, "heard": await app.state.voice.transcribe(audio), "audio_bytes": len(audio)}
        except VoiceError as e:
            return {"ok": False, "error": e.code, "message": e.message}

    return r
