"""Speech-to-text worker: ONE audio file -> JSON on stdout. Runs as a short-lived child so its memory is returned to the OS afterwards.
Usage: python -m katix.voice.stt_worker <audio-path> <model: tiny|base> <language: fa|en|auto> <models-dir>"""
import json
import os
import sys


def main(argv):
    path, model, lang, mdir = argv[1], argv[2], argv[3], argv[4]
    from faster_whisper import WhisperModel
    m = WhisperModel(model, device="cpu", compute_type="int8", download_root=os.path.join(mdir, "whisper"), cpu_threads=2,
                     local_files_only=True)  # never downloads implicitly: installation is an explicit owner action
    segs, info = m.transcribe(path, language=None if lang == "auto" else lang, beam_size=1, vad_filter=False)
    text = " ".join(s.text.strip() for s in segs).strip()
    print(json.dumps({"text": text, "language": info.language, "duration": round(info.duration, 1)}, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv)
