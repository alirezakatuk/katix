#!/bin/sh
# Demo stack for UI work: ./demo.sh up | down | creds | seed   (127.0.0.1:8471, fake brain, canned server data, demo dataset)
set -e
cd "$(dirname "$0")"
DC="docker compose -f docker-compose.yml -f docker-compose.demo.yml"
case "$1" in
  up)
    FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc 0-9); [ "$FREE_GB" -ge 8 ] || { echo "ABORT: only ${FREE_GB} GB free"; exit 3; }
    ./build.sh -q >/dev/null 2>&1 || { echo build failed; exit 1; }
    python3 tools/demo_executor.py up >/dev/null 2>&1 || echo "(demo executor not started)"      # BEFORE the app: it reads link.key at start
    KATIX_RUN_DIR=$PWD/import $DC up -d 2>&1 | tail -1
    for i in $(seq 1 30); do [ "$(docker inspect -f '{{.State.Health.Status}}' katixdemo-app-1)" = healthy ] && break; sleep 2; done
    if ! $DC exec -T katix-app python -c "
from katix.core import db;from katix.core.config import Config
c=db.connect(Config().db_path);import sys;sys.exit(0 if c.execute('select 1 from owner').fetchone() else 1)" 2>/dev/null; then
      PW="demo-$(head -c9 /dev/urandom | base64 | tr -d '/+=')-pw"
      SECRET=$($DC exec -T -e PW="$PW" katix-app python - <<'PY'
import os
from katix.core import db, security as s
from katix.core.config import Config
c=db.connect(Config().db_path); sec=s.new_totp_secret()
c.execute("INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES(1,?,?,?)",(s.hash_password(os.environ["PW"]),sec,db.utcnow()))
print(sec)
PY
)
      mkdir -p data; printf 'DEMO_PW=%s\nDEMO_TOTP=%s\n' "$PW" "$SECRET" > data/demo.creds; chmod 600 data/demo.creds
      $DC exec -T katix-app python -m katix.admin demo-seed "${DEMO_LANG:-fa}"
    fi
    DEMO_LANG="${DEMO_LANG:-fa}" python3 tools/demo_manager.py up >/dev/null 2>&1 || echo "(demo manager not started)"
    $DC exec -T katix-app python -m katix.admin demo-seed "${DEMO_LANG:-fa}" >/dev/null 2>&1 || true   # re-apply so modules.manager.enabled is on
    echo "demo up: http://127.0.0.1:8471 (creds in data/demo.creds)" ;;
  seed) $DC exec -T katix-app python -m katix.admin demo-seed "${2:-${DEMO_LANG:-fa}}" ;;
  reset) "$0" down; DEMO_LANG="${2:-fa}" "$0" up ;;                       # wipe the demo volume and seed it again (fa|en)
  down) python3 tools/demo_manager.py down; python3 tools/demo_executor.py down; $DC down -v; rm -f data/demo.creds ;;
  creds) cat data/demo.creds ;;
  *) echo "usage: ./demo.sh up|seed|reset [fa|en]|down|creds   (DEMO_LANG=en ./demo.sh up seeds an English demo)" ;;
esac
