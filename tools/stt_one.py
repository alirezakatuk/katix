import os, resource, sys, time
from faster_whisper import WhisperModel
name = sys.argv[1]
t = time.time()
m = WhisperModel(name, device="cpu", compute_type="int8", download_root="/cache/whisper", cpu_threads=2)
load = time.time() - t
rss_load = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
times = []
for _ in range(2):
    t = time.time()
    segs, _i = m.transcribe("/cache/tts.wav", language="fa", beam_size=1)
    txt = " ".join(s.text.strip() for s in segs)
    times.append(round(time.time() - t, 1))
print(f"{name}: load {load:.1f}s (rss {rss_load:.0f}MB), transcribe 4.3s audio: cold {times[0]}s warm {times[1]}s, peak rss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f}MB")
