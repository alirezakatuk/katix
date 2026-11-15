#!/bin/sh
# Safe wrapper for ALL throwaway containers (tests, shots, benches): named, --rm, hard timeout, removed on exit/interrupt so nothing is left behind.
# usage: TIMEOUT=900 tools/rundocker.sh <docker run args...>      (do not pass --name/--rm)
N="katix-tmp-$$-$(date +%s)"
trap 'docker rm -f "$N" >/dev/null 2>&1' EXIT INT TERM HUP
timeout -k 15 "${TIMEOUT:-900}" docker run --rm --name "$N" "$@"
RC=$?
[ $RC -eq 124 ] && echo "tools/rundocker.sh: timed out after ${TIMEOUT:-900}s; container $N removed" >&2
exit $RC
