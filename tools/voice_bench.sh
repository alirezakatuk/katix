#!/bin/sh
# Throwaway container, 900 MB cap, cache kept in ./data/voice-cache (our own dir). Network: pip + model downloads only.
cd "$(dirname "$0")/.."
TIMEOUT=1800 tools/rundocker.sh -m 900m -v "$PWD/tools":/t -v "$PWD/data/voice-cache":/cache python:3.12-slim sh -c \
  "pip install -q --no-cache-dir piper-tts faster-whisper av==12.3.0 2>&1 | grep -v -i -E 'notice|warning'; python /t/voice_bench.py $*"
