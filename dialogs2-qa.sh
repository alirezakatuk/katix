#!/bin/sh
# UI-driven tests for date picker / Manager step-up + scope / content publish confirmation (demo stack + demo manager; started and stopped here).
cd "$(dirname "$0")"
./demo.sh up >/dev/null 2>&1 || { echo demo failed; exit 1; }
trap './demo.sh down >/dev/null 2>&1; docker rm -f katixdemo-app-1 >/dev/null 2>&1' EXIT
. data/demo.creds
MGR_TOTP=$(cat data/demo-mgr/state/totp.secret)
TIMEOUT=420 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/dialogs2_qa.py":/s.py -e KATIX_URL=http://127.0.0.1:8471 -e DEMO_PW="$DEMO_PW" -e DEMO_TOTP="$DEMO_TOTP" -e MGR_TOTP="$MGR_TOTP" katix-webkit:dev python /s.py
