#!/bin/sh
# REQ-006 bilingual UI in WebKit: language switching (login, first-run setup + wizard, Settings) and rtl<->ltr layout on iPhone and desktop widths.
# Uses the DEMO stack (127.0.0.1:8471, started here in Persian) and a throwaway fresh stack (katixi18n-app on 127.0.0.1:8479). Never production.
cd "$(dirname "$0")" || exit 1
./demo.sh reset fa >/dev/null 2>&1 || { echo demo failed; exit 1; }
. data/demo.creds
N=katixi18n-app
docker rm -f $N >/dev/null 2>&1
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
docker run -d --name $N -p 127.0.0.1:8479:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8479 -e KATIX_BACKGROUND=0 -e KATIX_FAKE_BRAIN=1 --tmpfs /tmp:size=64m -v /data katix-app:dev >/dev/null
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8479/api/health >/dev/null 2>&1 && break; sleep 2; done
TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
TIMEOUT=900 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/i18n_qa.py":/s.py -e KATIX_URL=http://127.0.0.1:8471 -e FRESH_URL=http://127.0.0.1:8479 -e SETUP_TOKEN="$TOK" -e DEMO_PW="$DEMO_PW" -e DEMO_TOTP="$DEMO_TOTP" katix-webkit:dev python /s.py
