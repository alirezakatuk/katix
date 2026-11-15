"""Text-to-speech worker: text on stdin -> OGG/Opus file (Telegram voice-note format).
Usage: python -m katix.voice.tts_worker <out.ogg> <voice-name> <speed-percent> <models-dir>"""
import os
import sys
import tempfile
import wave


def main(argv):
    out, voice_name, speed, mdir = argv[1], argv[2], int(argv[3]), argv[4]
    from .pronounce import for_tts
    text = for_tts(sys.stdin.read().strip())
    if not text:
        sys.exit(2)
    from piper import PiperVoice, SynthesisConfig
    base = os.path.join(mdir, "piper", voice_name)
    voice = PiperVoice.load(base + ".onnx", config_path=base + ".onnx.json")
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        with wave.open(tmp.name, "wb") as w:
            voice.synthesize_wav(text, w, syn_config=SynthesisConfig(length_scale=100.0 / max(50, min(200, speed))))
        import av
        src = av.open(tmp.name)
        dst = av.open(out, "w", format="ogg")
        st = dst.add_stream("libopus", rate=48000)
        st.layout = "mono"
        st.bit_rate = 32000
        rs = av.AudioResampler(format="s16", layout="mono", rate=48000)
        for frame in src.decode(audio=0):
            for f in rs.resample(frame):
                for p in st.encode(f):
                    dst.mux(p)
        for p in st.encode(None):
            dst.mux(p)
        dst.close()


if __name__ == "__main__":
    main(sys.argv)
