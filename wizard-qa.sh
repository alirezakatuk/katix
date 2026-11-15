#!/bin/sh
# Wizard returned values on a throwaway fresh stack (container katixwiz-app, port 8477).
cd "$(dirname "$0")"
N=katixwiz-app
docker rm -f $N >/dev/null 2>&1
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
docker run -d --name $N -p 127.0.0.1:8477:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8477 -e KATIX_BACKGROUND=0 -e KATIX_FAKE_BRAIN=1 -e KATIX_UI_LANGUAGE="${QA_UI_LANGUAGE:-fa}" --tmpfs /tmp:size=64m -v /data katix-app:dev >/dev/null
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8477/api/health >/dev/null 2>&1 && break; sleep 2; done
TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
TIMEOUT=300 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/wizard_qa.py":/s.py -e KATIX_URL=http://127.0.0.1:8477 -e SETUP_TOKEN="$TOK" katix-webkit:dev python /s.py
