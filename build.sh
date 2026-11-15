#!/bin/sh
# Builds the CLI image once (cached by tag), then the app image. Checks disk first.
set -e
cd "$(dirname "$0")"
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
[ "$FREE_GB" -ge 8 ] || { echo "ABORT: only ${FREE_GB} GB free on / (need >= 8)."; exit 3; }
V=2.1.322
docker image inspect katix-claude:$V >/dev/null 2>&1 || docker build -q -t katix-claude:$V -f Dockerfile.claude --build-arg CLAUDE_CODE_VERSION=$V .
docker compose build "$@"
docker builder prune -af --filter until=10m >/dev/null 2>&1 || true
