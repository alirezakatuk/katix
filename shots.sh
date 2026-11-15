#!/bin/sh
# UI screenshots (demo data, WebKit) in BOTH languages -> docs/screenshots/en/ and docs/screenshots/fa/
# usage: [SHOT_LANG=fa|en|both] [SHOT_DEVICES=iphone,desktop] ./shots.sh [page ...]
#   SHOT_LANG   default "both". For each language the DEMO stack (127.0.0.1:8471, never production) is wiped and seeded in that language
#               (./demo.sh reset <lang>), then every page is shot; afterwards the demo stack is left running in Persian (what the other UI tests expect).
#   SHOT_OUT    output root (default docs/screenshots)
#   SHOT_SETUP  1 (default) also shoots the first-run flow (/setup + wizard steps) on a throwaway stack; 0 skips it (it is also skipped when pages are named)
cd "$(dirname "$0")" || exit 1
LANGS=${SHOT_LANG:-both}; [ "$LANGS" = both ] && LANGS="fa en"
OUT=${SHOT_OUT:-docs/screenshots}
docker image inspect katix-webkit:dev >/dev/null 2>&1 || docker build -q -t katix-webkit:dev -f tests/Dockerfile.webkit tests >/dev/null
[ -d data/pw-cache/webkit-2388 ] || { echo "WebKit browser cache missing: run tools/install_webkit.sh"; exit 1; }
RC=0
for L in $LANGS; do
  ./demo.sh reset "$L" >/dev/null 2>&1 || { echo "demo reset $L failed"; exit 1; }
  . data/demo.creds
  mkdir -p "$OUT/$L"
  find "$OUT/$L" -maxdepth 1 -name '*.png' -delete
  TIMEOUT=${SHOT_TIMEOUT:-2400} tools/rundocker.sh --network host -v "$PWD/data/pw-cache":/root/.cache/ms-playwright -v "$PWD/tests/shots.py":/s.py -v "$PWD/$OUT/$L":/out -e SHOT_LANG="$L" -e SHOT_DEVICES="${SHOT_DEVICES:-iphone,desktop}" -e DEMO_PW="$DEMO_PW" -e DEMO_TOTP="$DEMO_TOTP" katix-webkit:dev python /s.py /out "$@" || RC=1
  # the gallery keeps the first-screen shots: full-page iPhone captures and light desktop shots are for review only
  find "$OUT/$L" -maxdepth 1 \( -name '*-full.png' -o -name '*-desktop-light.png' \) -delete
  if [ "${SHOT_SETUP:-1}" = 1 ] && [ $# -eq 0 ]; then ./shots-setup.sh "$L" "$OUT/$L" || RC=1; fi
done
./demo.sh reset fa >/dev/null 2>&1
exit $RC
