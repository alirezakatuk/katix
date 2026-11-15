#!/bin/sh
# Safe mode: start Katix on a previous image with the Manager module OFF, from the host, no UI needed.
#   ./manager/safe-mode.sh <image-tag>     e.g. ./manager/safe-mode.sh 20261101-1
#   ./manager/safe-mode.sh --list          shows available tags
set -e
cd "$(dirname "$0")/.."
if [ "$1" = "--list" ] || [ -z "$1" ]; then docker images katix-app --format '{{.Tag}}  {{.CreatedSince}}'; exit 0; fi
systemctl stop katix-manager 2>/dev/null || true       # no more agent jobs while we recover
KATIX_TAG="$1" docker compose -p katix up -d --no-build katix-app
sleep 8
docker exec katix-app-1 python - <<'PY'
import sqlite3
c = sqlite3.connect("/data/katix.db")
c.execute("INSERT INTO settings(key,value) VALUES ('modules.manager.enabled','false') ON CONFLICT(key) DO UPDATE SET value='false'")
c.commit()
print("manager module disabled in settings")
PY
echo "Katix is running image katix-app:$1 with the Manager disabled. Start the manager service again only after you fixed the problem."
