#!/bin/sh
# One-time: download the WebKit browser into ./data/pw-cache (mounted into the screenshot container). ~260 MB.
cd "$(dirname "$0")/.."
mkdir -p data/pw-cache
docker image inspect katix-webkit:dev >/dev/null 2>&1 || docker build -q -t katix-webkit:dev -f tests/Dockerfile.webkit tests
TIMEOUT=900 "$(dirname "$0")/rundocker.sh" -v "$PWD/data/pw-cache":/root/.cache/ms-playwright katix-webkit:dev playwright install webkit
