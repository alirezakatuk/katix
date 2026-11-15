#!/bin/sh
# Typing/keyboard regression in WebKit (iPhone size, simulated software keyboard) against the demo stack (started here, stopped afterwards).
cd "$(dirname "$0")"
./demo.sh up >/dev/null 2>&1 || { echo demo failed; exit 1; }
trap './demo.sh down >/dev/null 2>&1; docker rm -f katixdemo-app-1 >/dev/null 2>&1' EXIT
. data/demo.creds
TIMEOUT=600 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/keyboard_qa.py":/s.py -e KATIX_URL=http://127.0.0.1:8471 -e DEMO_PW="$DEMO_PW" -e DEMO_TOTP="$DEMO_TOTP" katix-webkit:dev python /s.py
