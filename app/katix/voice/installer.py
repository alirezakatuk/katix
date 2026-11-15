"""Model installer (explicit owner action): downloads the Persian Piper voice and a faster-whisper model into the models dir.
Usage: python -m katix.voice.installer tts <voice> <dir> | stt <model> <dir>"""
import os
import sys
import urllib.request

PIPER_BASE = {"fa_IR-gyro-medium": "https://huggingface.co/rhasspy/piper-voices/resolve/main/fa/fa_IR/gyro/medium/"}


def main(argv):
    kind, name, mdir = argv[1], argv[2], argv[3]
    if kind == "tts":
        d = os.path.join(mdir, "piper")
        os.makedirs(d, exist_ok=True)
        for ext in (".onnx", ".onnx.json"):
            tmp = os.path.join(d, name + ext + ".part")
            urllib.request.urlretrieve(PIPER_BASE[name] + name + ext, tmp)
            os.replace(tmp, os.path.join(d, name + ext))
    elif kind == "stt":
        from faster_whisper.utils import download_model
        download_model(name, cache_dir=os.path.join(mdir, "whisper"))
    else:
        sys.exit(2)
    print("ok")


if __name__ == "__main__":
    main(sys.argv)
