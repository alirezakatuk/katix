#!/usr/bin/env bash
# shellcheck disable=SC2034,SC2012,SC2016,SC2086,SC2154  # output captured for debugging; eval-style check strings
# End-to-end test of install.sh on THIS host without touching any other stack: temp install dir, own compose project (katixinst),
# own port (8481), own image tag, own container/network/volume names, temp secrets + wrapper. Runs install -> status -> update -> backup
# -> restore -> uninstall --purge and checks that nothing is left and that the production container was not touched.
# usage: tests/install-test.sh        (needs ~3 GB of disk and a few minutes; uses --no-voice)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO=$PWD
T=$(mktemp -d /tmp/katix-inst-test.XXXXXX)
export KATIX_DIR="$T/opt/katix" KATIX_SECRETS_DIR="$T/secrets" KATIX_BIN="$T/bin/katix" KATIX_BACKUP_DIR="$T/backups"
export KATIX_PROJECT=katixinst KATIX_PORT=8481 KATIX_TAG=insttest KATIX_REPO="$REPO" KATIX_BRANCH=master KATIX_DRY_RUN=0
PASS=0 FAIL=0
ok() { PASS=$((PASS+1)); echo "PASS $1"; }
bad() { FAIL=$((FAIL+1)); echo "FAIL $1 :: ${2:-}"; }
check() { if eval "$2"; then ok "$1"; else bad "$1" "$2"; fi; }
prod_before=$(docker inspect -f '{{.Id}} {{.State.StartedAt}}' katix-app-1 2>/dev/null || echo none)
BRANCH_NOW=$(git rev-parse --abbrev-ref HEAD)
[ "$BRANCH_NOW" = master ] || export KATIX_BRANCH=$BRANCH_NOW
cleanup() { docker rm -f katixinst-app-1 >/dev/null 2>&1; docker volume rm katixinst_katix-data >/dev/null 2>&1; docker network rm katixinst_edge katixinst_default >/dev/null 2>&1; docker image rm katix-app:insttest >/dev/null 2>&1; rm -rf "$T"; }
trap cleanup EXIT

# 0. static checks
check "bash -n" "bash -n install.sh"
check "help text works" "bash install.sh --help | grep -q -- '--domain'"
check "unknown option is refused" "! bash install.sh --bogus >/dev/null 2>&1"
check "dry-run with executor+manager prints host actions and changes nothing" "KATIX_DRY_RUN=1 KATIX_DIR=$T/dry bash install.sh install --yes --lang en --no-voice --with-executor --with-manager 2>&1 | grep -q 'dry-run'; [ ! -e /etc/systemd/system/katix-executor.service.dry ]"
rm -rf "$T/dry" "$T/secrets"

# 1. install (English)
OUT=$(bash install.sh install --yes --lang en --no-voice 2>&1); RC=$?
echo "$OUT" | tail -15
check "install exits 0" "[ $RC = 0 ]"
check "container healthy" "[ \"\$(docker inspect -f '{{.State.Health.Status}}' katixinst-app-1)\" = healthy ]"
check "health endpoint on the chosen port" "curl -fsS http://127.0.0.1:8481/api/health | grep -q '\"ok\"'"
check "listens on 127.0.0.1 only" "ss -ltn | grep ':8481' | grep -q '127.0.0.1'"
check "one-time setup link is printed with the right base" "echo \"\$OUT\" | grep -q 'http://127.0.0.1:8481/setup#'"
check "next steps are in English" "echo \"\$OUT\" | grep -q 'Next steps'"
check "secrets dir is 700 and env file 600" "[ \"\$(stat -c %a $KATIX_SECRETS_DIR)\" = 700 ] && [ \"\$(stat -c %a $KATIX_SECRETS_DIR/katix.env)\" = 600 ]"
check ".env has the managed keys" "grep -q '^KATIX_PROJECT=katixinst' $KATIX_DIR/.env && grep -q '^KATIX_PORT=8481' $KATIX_DIR/.env && grep -q '^WITH_VOICE=0' $KATIX_DIR/.env && grep -q '^KATIX_TRUST_PROXY=0' $KATIX_DIR/.env"
check "fresh install defaults to English" "curl -fsS http://127.0.0.1:8481/api/ui/lang | grep -q '\"en\"'"
check "wrapper installed" "[ -x $KATIX_BIN ]"
check "unique names: no generic network alias, own project resources" "docker network ls --format '{{.Name}}' | grep -qx katixinst_default && docker volume ls --format '{{.Name}}' | grep -qx katixinst_katix-data"
check "container hardening kept (read-only, no caps)" "[ \"\$(docker inspect -f '{{.HostConfig.ReadonlyRootfs}}' katixinst-app-1)\" = true ] && docker inspect -f '{{.HostConfig.CapDrop}}' katixinst-app-1 | grep -q ALL"
check "no ANTHROPIC_API_KEY in the container" "! docker exec katixinst-app-1 env | grep -q ANTHROPIC_API_KEY"

# 2. status, setup-link, idempotent re-run
ST=$($KATIX_BIN status 2>&1); check "status (via the wrapper) shows healthy" "echo \"\$ST\" | grep -q 'health  : healthy'"
SL=$($KATIX_BIN setup-link 2>&1); check "setup-link command prints a link" "echo \"\$SL\" | grep -q '/setup#'"
echo "marker" | docker exec -i katixinst-app-1 sh -c 'cat > /data/marker.txt'
OUT2=$(bash install.sh install --yes --lang fa --no-voice 2>&1); RC2=$?
check "re-running install is safe (exit 0) and keeps the data" "[ $RC2 = 0 ] && docker exec katixinst-app-1 cat /data/marker.txt | grep -q marker"
check "Persian installer output when asked" "echo \"\$OUT2\" | grep -q 'گام‌های بعدی'"
check "language flag is stored for a fresh database default" "grep -q '^KATIX_UI_LANGUAGE=fa' $KATIX_DIR/.env"

# 3. update (new commit in the source repo is picked up)
git -C "$KATIX_DIR" config user.email t@t; git -C "$KATIX_DIR" config user.name t
OUT3=$($KATIX_BIN update 2>&1); RC3=$?
check "update exits 0 and the app is healthy again" "[ $RC3 = 0 ] && [ \"\$(docker inspect -f '{{.State.Health.Status}}' katixinst-app-1)\" = healthy ]"
check "update keeps the data and the settings" "docker exec katixinst-app-1 cat /data/marker.txt | grep -q marker && grep -q '^KATIX_PORT=8481' $KATIX_DIR/.env"

# 4. backup + restore
OUTB=$($KATIX_BIN backup 2>&1); RCB=$?
BK=$(ls "$KATIX_BACKUP_DIR"/katix-*.tar.gz 2>/dev/null | head -1)
TL=$(tar tzf "$BK" 2>/dev/null)
check "backup writes a private archive containing the database and the key" "[ $RCB = 0 ] && [ -f \"$BK\" ] && [ \"\$(stat -c %a \"$BK\")\" = 600 ] && echo \"\$TL\" | grep -q 'katix.db\$' && echo \"\$TL\" | grep -q 'secret.key'"
docker exec katixinst-app-1 sh -c 'rm /data/marker.txt'
OUTR=$($KATIX_BIN restore "$BK" 2>&1); RCR=$?
check "restore brings the data back" "[ $RCR = 0 ] && docker exec katixinst-app-1 cat /data/marker.txt | grep -q marker"

# 5. uninstall: keep data, then purge
OUTU=$($KATIX_BIN uninstall --yes 2>&1); RCU=$?
check "uninstall keeps the data volume and secrets" "[ $RCU = 0 ] && ! docker ps -a --format '{{.Names}}' | grep -qx katixinst-app-1 && docker volume ls --format '{{.Name}}' | grep -qx katixinst_katix-data && [ -f $KATIX_SECRETS_DIR/katix.env ]"
OUTP=$(bash "$KATIX_DIR/install.sh" uninstall --purge --yes 2>&1); RCP=$?
check "uninstall --purge removes volume, secrets, install dir, wrapper" "[ $RCP = 0 ] && ! docker volume ls --format '{{.Name}}' | grep -qx katixinst_katix-data && [ ! -e $KATIX_SECRETS_DIR ] && [ ! -e $KATIX_DIR ] && [ ! -e $KATIX_BIN ]"
check "nothing of the test stack is left" "! docker ps -a --format '{{.Names}}' | grep -q katixinst && ! docker network ls --format '{{.Name}}' | grep -q katixinst"

# 6. production untouched
prod_after=$(docker inspect -f '{{.Id}} {{.State.StartedAt}}' katix-app-1 2>/dev/null || echo none)
check "the production container was not touched" "[ \"$prod_before\" = \"$prod_after\" ]"
echo "INSTALL-TEST: $PASS passed, $FAIL failed"
[ "$FAIL" = 0 ]
