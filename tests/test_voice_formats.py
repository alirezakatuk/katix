"""iOS Safari records audio/mp4 (AAC); Chromium records webm/opus; Firefox ogg/opus. The voice pipeline decodes with PyAV (same as faster-whisper)."""
import math, os, struct
import pytest

av = pytest.importorskip("av")


def make(path, fmt, codec, rate=48000, secs=1.0):
    out = av.open(path, "w", format=fmt)
    st = out.add_stream(codec, rate=rate)
    st.layout = "mono"
    n = int(rate * secs)
    samples = [int(12000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)]
    data = struct.pack("<%dh" % n, *samples)
    frame = av.AudioFrame(format="s16", layout="mono", samples=n)
    frame.sample_rate = rate
    frame.planes[0].update(data)
    for p in st.encode(frame):
        out.mux(p)
    for p in st.encode(None):
        out.mux(p)
    out.close()


@pytest.mark.parametrize("fmt,codec,suffix", [("mp4", "aac", ".m4a"), ("webm", "libopus", ".webm"), ("ogg", "libopus", ".ogg"), ("wav", "pcm_s16le", ".wav")])
def test_recordings_from_each_platform_are_decodable(tmp_path, fmt, codec, suffix):
    p = str(tmp_path / ("rec" + suffix))
    make(p, fmt, codec)
    renamed = str(tmp_path / "upload.audio")           # the server stores uploads with a neutral suffix: decoding must not depend on it
    os.rename(p, renamed)
    c = av.open(renamed)
    total = 0
    for fr in c.decode(audio=0):
        total += fr.samples
    c.close()
    assert total > 20000
