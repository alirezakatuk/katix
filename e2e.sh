#!/bin/sh
# Full local e2e: (re)build stack with fake brain on a FRESH volume, create temp owner, run e2e suite, tear down.
set -e
cd "$(dirname "$0")"
FREE_GB=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
[ "$FREE_GB" -ge 8 ] || { echo "ABORT: only ${FREE_GB} GB free on / (need >= 8). Clean katix artefacts first."; exit 3; }
DC="docker compose -p katixe2e -f docker-compose.yml -f docker-compose.e2e.yml"   # own project/port 8472: never the production stack
# --- real executor on the host (own temp dirs under ./data/e2e, never the production ones) + a harmless sandbox container
E2E_DIR="$PWD/data/e2e"
case "$E2E_DIR" in /srv/katix-secrets*) echo "ABORT: e2e must never use the production secrets dir"; exit 4;; esac
# a previous interrupted run may have left its OWN executor behind: kill only what the pidfile says AND whose cmdline is the executor
if [ -f "$PWD/data/e2e.pid" ]; then OLD=$(cat "$PWD/data/e2e.pid"); grep -q katix_executor "/proc/$OLD/cmdline" 2>/dev/null && kill "$OLD" 2>/dev/null; rm -f "$PWD/data/e2e.pid"; fi
rm -rf "$E2E_DIR"; mkdir -p "$E2E_DIR/secrets" "$E2E_DIR/run"
export KATIX_RUN_DIR="$E2E_DIR/run" KATIX_ENV_FILE=/dev/null   # never feed the real secrets file to a test stack
KATIX_EXEC_DIR="$E2E_DIR/secrets" KATIX_RUN_DIR="$E2E_DIR/run" KATIX_APP_UID=10001 nohup python3 executor/katix_executor.py serve >"$E2E_DIR/executor.log" 2>&1 &
EXPID=$!; echo $EXPID > "$PWD/data/e2e.pid"
# a second host process: the Manager service with the FAKE runtime, own temp dirs, work root inside data/e2e
mkdir -p "$E2E_DIR/mgr" "$E2E_DIR/work"
KATIX_MGR_DIR="$E2E_DIR/mgr" KATIX_RUN_DIR="$E2E_DIR/run" KATIX_WORK_ROOT="$E2E_DIR/work" KATIX_MGR_RUNTIME=fake KATIX_APP_UID=10001 nohup python3 manager/katix_manager.py serve >"$E2E_DIR/manager.log" 2>&1 &
MGPID=$!
docker rm -f katix-sandbox >/dev/null 2>&1; docker run -d --name katix-sandbox --memory 16m --label katix.e2e=1 alpine sleep 3600 >/dev/null
cleanup() { kill $EXPID $MGPID 2>/dev/null; rm -f "$PWD/data/e2e.pid"; docker rm -f katix-sandbox >/dev/null 2>&1; [ "$KEEP" = 1 ] || $DC down -v >/dev/null 2>&1; }
trap cleanup EXIT
[ -f data/voice-cache/piper/fa_IR-gyro-medium.onnx ] && E2E_VOICE=1 || E2E_VOICE=0
sleep 1; E2E_EXEC_TOTP=$(cat "$E2E_DIR/secrets/totp.secret"); E2E_MGR_TOTP=$(cat "$E2E_DIR/mgr/totp.secret")
$DC down -v >/dev/null 2>&1 || true
./build.sh -q >/dev/null 2>&1 || { echo build failed; exit 1; }
$DC up -d 2>&1 | tail -2
docker builder prune -af --filter until=10m >/dev/null 2>&1 || true  # keep disk lean
for i in $(seq 1 30); do [ "$(docker inspect -f '{{.State.Health.Status}}' katixe2e-app-1)" = healthy ] && break; sleep 2; done
PW="e2e-$(head -c9 /dev/urandom | base64 | tr -d '/+=')-pw"
SECRET=$($DC exec -T -e PW="$PW" katix-app python - <<'PY'
import os
from katix.core import db, security as s
from katix.core.config import Config
c=db.connect(Config().db_path); sec=s.new_totp_secret()
c.execute("INSERT INTO owner(id,pw_hash,totp_secret,created_at) VALUES(1,?,?,?)",(s.hash_password(os.environ["PW"]),sec,db.utcnow()))
print(sec)
PY
)
set +e
docker image inspect katix-webkit:dev >/dev/null 2>&1 || docker build -q -t katix-webkit:dev -f tests/Dockerfile.webkit tests >/dev/null
TIMEOUT=${E2E_TIMEOUT:-1500} tools/rundocker.sh --network host -v "$PWD/tests/e2e":/e -e KATIX_URL=http://127.0.0.1:8472 -e E2E_TOTP="$SECRET" -e E2E_PW="$PW" -e E2E_EXEC_TOTP="$E2E_EXEC_TOTP" -e E2E_MGR_TOTP="$E2E_MGR_TOTP" -e E2E_VOICE="$E2E_VOICE" katix-webkit:dev python /e/run_e2e.py
RC=$?
docker stats --no-stream --format 'app memory: {{.MemUsage}}' katixe2e-app-1
exit $RC
