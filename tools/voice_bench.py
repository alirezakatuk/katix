"""Measures Persian STT/TTS candidates on THIS machine (run inside a throwaway container, see tools/voice_bench.sh)."""
import os, resource, sys, time, urllib.request, wave

CACHE = "/cache"
VOICE = "fa_IR-gyro-medium"
BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/fa/fa_IR/gyro/medium/"
TEXT = "سلام، امروز هوا خیلی خوب است و من می‌خواهم برای ورزش به پارک بروم."


def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def fetch(name):
    p = os.path.join(CACHE, name)
    if not os.path.exists(p):
        urllib.request.urlretrieve(BASE + name, p)
    return p


def main():
    os.makedirs(CACHE, exist_ok=True)
    onnx, cfg = fetch(VOICE + ".onnx"), fetch(VOICE + ".onnx.json")
    print("model files MB:", round(os.path.getsize(onnx) / 1e6, 1))
    t = time.time()
    from piper import PiperVoice
    voice = PiperVoice.load(onnx, config_path=cfg)
    print(f"TTS load {time.time()-t:.1f}s rss={rss_mb():.0f}MB")
    t = time.time()
    wav = os.path.join(CACHE, "tts.wav")
    with wave.open(wav, "wb") as w:
        voice.synthesize_wav(TEXT, w)
    secs = wave.open(wav).getnframes() / wave.open(wav).getframerate()
    print(f"TTS synth {time.time()-t:.1f}s for {secs:.1f}s audio, rss={rss_mb():.0f}MB")
    del voice
    from faster_whisper import WhisperModel
    for name in sys.argv[1:] or ["tiny", "base", "small"]:
        t = time.time()
        m = WhisperModel(name, device="cpu", compute_type="int8", download_root=os.path.join(CACHE, "whisper"), cpu_threads=2)
        load = time.time() - t
        t = time.time()
        segs, info = m.transcribe(wav, language="fa", beam_size=1)
        text = " ".join(s.text.strip() for s in segs)
        print(f"STT {name}: load {load:.1f}s, transcribe {time.time()-t:.1f}s, rss={rss_mb():.0f}MB\n   -> {text}")
        del m
    print("ORIGINAL:", TEXT)


main()
