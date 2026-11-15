#!/bin/sh
# First-run screenshots (setup link flow + wizard steps) on THROWAWAY fresh stacks (container katixshot-app on 127.0.0.1:8478, never production):
# one stack per variant because the setup link is single use. usage: ./shots-setup.sh <fa|en> <outdir>
cd "$(dirname "$0")" || exit 1
L=${1:-en}; OUT=${2:-docs/screenshots/$L}
N=katixshot-app
trap 'docker rm -f $N >/dev/null 2>&1' EXIT
mkdir -p "$OUT"
RC=0
for V in iphone:dark iphone:light desktop:dark; do
  docker rm -f $N >/dev/null 2>&1
  docker run -d --name $N -p 127.0.0.1:8478:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_PUBLIC_URL=http://127.0.0.1:8478 -e KATIX_BACKGROUND=0 -e KATIX_FAKE_BRAIN=1 --tmpfs /tmp:size=64m -v /data katix-app:dev >/dev/null
  for i in $(seq 1 30); do curl -fsS http://127.0.0.1:8478/api/health >/dev/null 2>&1 && break; sleep 2; done
  TOK=$(docker exec $N python -m katix.admin setup-link | grep -o 'setup#[^ ]*' | sed 's/setup#//')
  TIMEOUT=600 tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/shots_setup.py":/s.py -v "$PWD/$OUT":/out -e SHOT_LANG="$L" -e VARIANT="$V" -e KATIX_URL=http://127.0.0.1:8478 -e SETUP_TOKEN="$TOK" katix-webkit:dev python /s.py /out || RC=1
done
exit $RC
