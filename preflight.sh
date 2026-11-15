#!/bin/sh
# Preflight: prints PASS / WARN / FAIL lines, changes NOTHING, never prints secrets. Exit 1 if any FAIL.
# Usage: ./preflight.sh            (run as root on the host, from anywhere)
# Reads the install's .env (project, container, port, public URL). Optional: KATIX_PROXY_CONTAINER=<your reverse proxy container> adds
# checks that it is attached to the edge network and that no generic network alias collides.
cd "$(dirname "$0")" || exit 2
FAILS=0
ok()   { echo "PASS  $1"; }
warn() { echo "WARN  $1"; }
bad()  { echo "FAIL  $1"; FAILS=$((FAILS+1)); }
chk()  { if eval "$2" >/dev/null 2>&1; then ok "$1"; else bad "$1  ->  $3"; fi; }
wchk() { if eval "$2" >/dev/null 2>&1; then ok "$1"; else warn "$1  ->  $3"; fi; }
envv() { [ -f .env ] && sed -n "s/^$1=//p" .env | tail -1; }
SEC=${KATIX_SECRETS_DIR:-/srv/katix-secrets}
CONTAINER=$(envv KATIX_CONTAINER); CONTAINER=${CONTAINER:-katix-app-1}
PORT=$(envv KATIX_PORT); PORT=${PORT:-8470}
EDGE=$(envv KATIX_EDGE_NET); EDGE=${EDGE:-katix_edge}
URL=$(envv KATIX_PUBLIC_URL)
PROXY_CONTAINER=${KATIX_PROXY_CONTAINER:-}

echo "== host"
[ "$(id -u)" = 0 ] && ok "running as root" || bad "must run as root"
FREE=$(df -BG --output=avail / | tail -1 | tr -dc 0-9); [ "${FREE:-0}" -ge 8 ] && ok "free disk ${FREE} GB (>= 8)" || bad "free disk ${FREE} GB < 8"
chk "docker daemon reachable" "docker info" "start docker"
chk "docker compose v2" "docker compose version" "install the compose plugin"
chk "python3 >= 3.10 on host" "python3 -c 'import sys;sys.exit(sys.version_info<(3,10))'" "install python3.10+"
wchk "systemd-run, unshare, setpriv present (manager sandbox)" "command -v systemd-run && command -v unshare && command -v setpriv" "apt install util-linux systemd (only needed for the optional Manager)"
wchk "claude CLI on the host" "command -v claude" "install Claude Code (only needed for the optional Manager service)"

echo "== files and secrets"
chk ".env exists in $(pwd)" "test -f .env" "run install.sh, or see docs/INSTALL.md"
for v in KATIX_ENV_FILE KATIX_RUN_DIR; do chk ".env sets $v" "grep -q '^$v=' .env" "add $v=... to .env"; done
chk "$SEC exists, mode 700" "test \"\$(stat -c %a $SEC)\" = 700" "chmod 700 $SEC"
chk "katix.env exists, mode 600" "test \"\$(stat -c %a $SEC/katix.env)\" = 600" "chmod 600 $SEC/katix.env"
wchk "CLAUDE_CODE_OAUTH_TOKEN is filled in katix.env" "grep -Eq '^CLAUDE_CODE_OAUTH_TOKEN=.+' $SEC/katix.env" "empty: chat and the smart reports stay off until you add it (claude setup-token)"
wchk "TELEGRAM_BOT_TOKEN / TELEGRAM_OWNER_ID filled" "grep -Eq '^TELEGRAM_BOT_TOKEN=.+' $SEC/katix.env && grep -Eq '^TELEGRAM_OWNER_ID=.+' $SEC/katix.env" "empty: Telegram stays off (optional)"
if [ -n "$URL" ]; then
  case "$URL" in https://*) wchk ".env KATIX_TRUST_PROXY=1 (needed behind a proxy)" "grep -q '^KATIX_TRUST_PROXY=1\$' .env" "echo KATIX_TRUST_PROXY=1 >> .env" ;; esac
fi

echo "== images and ports"
chk "compose file valid" "docker compose config -q" "fix docker-compose.yml / .env"
wchk "app image built" "docker image inspect katix-app:\${KATIX_TAG:-dev}" "run ./build.sh"
P=$(ss -ltn 2>/dev/null | grep -c "127.0.0.1:$PORT ")
if [ "$P" = 0 ]; then ok "127.0.0.1:$PORT is free"; elif docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then ok "127.0.0.1:$PORT is held by $CONTAINER (already running)"; else bad "127.0.0.1:$PORT is used by something else"; fi

echo "== executor (optional)"
wchk "executor TOTP secret exists" "test -s $SEC/executor/totp.secret" "KATIX_EXEC_DIR=$SEC/executor KATIX_RUN_DIR=$SEC/run python3 executor/katix_executor.py init"
wchk "katix-executor.service installed and active" "systemctl is-active --quiet katix-executor" "install.sh --with-executor, or see docs/INSTALL.md section 8"

echo "== manager (optional)"
wchk "manager TOTP secret exists" "test -s $SEC/manager/totp.secret" "KATIX_MGR_DIR=$SEC/manager KATIX_RUN_DIR=$SEC/run python3 manager/katix_manager.py init"
wchk "katix-manager.service installed and active" "systemctl is-active --quiet katix-manager" "install.sh --with-manager, or see docs/INSTALL.md section 8"
wchk "kernel sandbox works (canary job)" "KATIX_WORK_ROOT=\${KATIX_WORK_ROOT:-/var/lib/katix-work} python3 -c \"import os,sys; sys.path.insert(0,'manager'); import sandbox as S; w=os.environ['KATIX_WORK_ROOT']; os.makedirs(w,exist_ok=True); S.selfcheck(w)\"" "the Manager refuses to start jobs without it; see docs/DESIGN.md"

if [ -n "$URL" ]; then
  echo "== public address"
  HOST=$(echo "$URL" | sed 's#^[a-z]*://##; s#[/:].*##')
  case "$HOST" in 127.*|localhost) ;; *) wchk "$HOST resolves" "getent hosts $HOST" "DNS record missing" ;; esac
fi

if [ -n "$PROXY_CONTAINER" ]; then
  echo "== reverse proxy ($PROXY_CONTAINER) and $EDGE aliases (a generic alias can hijack another stack's upstream)"
  wchk "network $EDGE exists" "docker network inspect $EDGE" "appears after 'docker compose up -d'"
  wchk "proxy attached to $EDGE" "docker inspect -f '{{json .NetworkSettings.Networks}}' $PROXY_CONTAINER | grep -q $EDGE" "docker network connect $EDGE $PROXY_CONTAINER"
  python3 - "$PROXY_CONTAINER" "$EDGE" <<'PY' && ok "no generic or colliding aliases on the edge network" || FAILS=$((FAILS+1))
import json, subprocess, sys, re
proxy, edge = sys.argv[1], sys.argv[2]
GENERIC = {"app","web","db","api","backend","frontend","server","proxy","caddy","nginx","redis","postgres","mysql","mongo","worker","site","www","service","default","localhost"}
def j(*a):
    r = subprocess.run(a, capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else None
net = j("docker", "network", "inspect", edge)
if not net:
    print("WARN  network %s does not exist yet (checked after compose up)" % edge); sys.exit(0)
bad = []
mine = {}
for cid, c in net[0]["Containers"].items():
    info = j("docker", "inspect", cid)
    al = set((info[0]["NetworkSettings"]["Networks"].get(edge) or {}).get("Aliases") or []) | {c["Name"]}
    al = {a for a in al if not re.fullmatch(r"[0-9a-f]{12,64}", a)}
    if c["Name"] == proxy:
        continue
    mine[c["Name"]] = al
    for a in al:
        if a in GENERIC: bad.append(f"{c['Name']}: generic alias '{a}'")
pj = j("docker", "inspect", proxy)
if pj:
    for nname in pj[0]["NetworkSettings"]["Networks"]:
        if nname == edge: continue
        n = j("docker", "network", "inspect", nname)
        for cid, c in (n[0]["Containers"] if n else {}).items():
            other = {c["Name"]}
            info = j("docker", "inspect", cid)
            other |= set((info[0]["NetworkSettings"]["Networks"].get(nname) or {}).get("Aliases") or []) if info else set()
            for owner, al in mine.items():
                if owner == c["Name"]:
                    continue
                for a in al & {o for o in other if not re.fullmatch(r"[0-9a-f]{12,64}", o)}:
                    bad.append(f"{owner}: alias '{a}' also resolves to {c['Name']} on {nname} (from {proxy})")
for b in bad: print("FAIL  " + b)
sys.exit(1 if bad else 0)
PY
fi

echo "== running stack (only if started)"
if docker ps --format '{{.Names}}' | grep -qx "$CONTAINER"; then
  chk "$CONTAINER healthy" "[ \"\$(docker inspect -f '{{.State.Health.Status}}' $CONTAINER)\" = healthy ]" "docker compose logs katix-app"
  chk "liveness over loopback" "curl -fsS http://127.0.0.1:$PORT/api/health | grep -q '\"ok\":true'" "see logs"
  wchk "owner exists (else run: katix setup-link)" "docker compose exec -T katix-app python -c \"from katix.core import db;from katix.core.config import Config;import sys;sys.exit(0 if db.connect(Config().db_path).execute('select 1 from owner').fetchone() else 1)\"" "docker compose exec katix-app python -m katix.admin setup-link"
else
  warn "stack not running yet"
fi
echo
[ $FAILS -eq 0 ] && echo "PREFLIGHT OK (warnings are optional items)" || echo "PREFLIGHT: $FAILS FAIL"
exit $([ $FAILS -eq 0 ] && echo 0 || echo 1)
