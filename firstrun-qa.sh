#!/bin/sh
# usage: ./firstrun-qa.sh [desktop]   (default: iPhone size; output data/tmp/qa or data/tmp/qa-desktop)
# First-run QA on a THROWAWAY stack: empty DB, no tokens, REAL brain path (no fake). Own container katixqa-app on 127.0.0.1:8475. Output: data/tmp/qa
cd "$(dirname "$0")"
N=katixqa-app
docker rm -f $N >/dev/null 2>&1
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
docker run -d --name $N -p 127.0.0.1:8475:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8475 -e KATIX_BACKGROUND=1 -e KATIX_UI_LANGUAGE="${QA_UI_LANGUAGE:-fa}" --tmpfs /tmp:size=64m -v /data katix-app:dev >/dev/null
for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8475/api/health >/dev/null 2>&1 && break; sleep 2; done
TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
OUTD=data/tmp/qa; [ "$1" = desktop ] && OUTD=data/tmp/qa-desktop
mkdir -p $OUTD; rm -f $OUTD/*
TIMEOUT=600 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/firstrun_qa.py":/s.py -v "$PWD/$OUTD":/out -e QA_DEVICE="$1" -e KATIX_URL=http://127.0.0.1:8475 -e SETUP_TOKEN="$TOK" katix-webkit:dev python /s.py /out
