#!/bin/sh
# Walks first-run onboarding (/setup) in WebKit at iPhone size on a THROWAWAY container (own name, port 8473, anonymous volume; never the production names). Screens -> data/tmp/setupshots
cd "$(dirname "$0")"
N=katixsetup-app
docker rm -f $N >/dev/null 2>&1
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
docker run -d --name $N -p 127.0.0.1:8473:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8473 -e KATIX_BACKGROUND=0 --tmpfs /tmp:size=64m -v /data katix-app:dev >/dev/null
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8473/api/health >/dev/null 2>&1 && break; sleep 2; done
TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
mkdir -p data/tmp/setupshots; rm -f data/tmp/setupshots/*
TIMEOUT=300 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/setup_walk.py":/s.py -v "$PWD/data/tmp/setupshots":/out -e KATIX_URL=http://127.0.0.1:8473 -e SETUP_TOKEN="$TOK" katix-webkit:dev python /s.py /out
