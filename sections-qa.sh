#!/bin/sh
# «بخش‌ها» + Persian audit list in WebKit with real toggling; screenshots in data/tmp/sections
cd "$(dirname "$0")"
./demo.sh up >/dev/null 2>&1 || { echo demo failed; exit 1; }
trap './demo.sh down >/dev/null 2>&1; docker rm -f katixdemo-app-1 >/dev/null 2>&1' EXIT
. data/demo.creds
mkdir -p data/tmp/sections; rm -f data/tmp/sections/*
TIMEOUT=300 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/sections_qa.py":/s.py -v "$PWD/data/tmp/sections":/out -e KATIX_URL=http://127.0.0.1:8471 -e DEMO_PW="$DEMO_PW" -e DEMO_TOTP="$DEMO_TOTP" katix-webkit:dev python /s.py /out
