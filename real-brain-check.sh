#!/bin/sh
# REAL Claude on a throwaway stack (container katixreal-app, port 8476, own volume). The token comes from /srv/katix-secrets/katix.env via --env-file (never printed).
cd "$(dirname "$0")"
N=katixreal-app
docker rm -f $N >/dev/null 2>&1
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
docker run -d --name $N -p 127.0.0.1:8476:8470 --env-file /srv/katix-secrets/katix.env -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8476 -e KATIX_BACKGROUND=0 \
  -e TELEGRAM_BOT_TOKEN= -e TELEGRAM_OWNER_ID= --tmpfs /tmp:size=64m -v /data -m 450m katix-app:dev >/dev/null
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8476/api/health >/dev/null 2>&1 && break; sleep 2; done
TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
TIMEOUT=600 tools/rundocker.sh --network host -v "$PWD/tests/real_brain_check.py":/s.py -e KATIX_URL=http://127.0.0.1:8476 -e SETUP_TOKEN="$TOK" katix-webkit:dev python /s.py
