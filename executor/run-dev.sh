#!/bin/sh
# Development launcher for the host executor (production uses executor/katix-executor.service).
# Usage: executor/run-dev.sh start|stop|init|status
cd "$(dirname "$0")/.."
export KATIX_EXEC_DIR="${KATIX_EXEC_DIR:-/srv/katix-secrets/executor}" KATIX_RUN_DIR="${KATIX_RUN_DIR:-/srv/katix-secrets/run}" KATIX_APP_UID=10001
PIDF="$KATIX_EXEC_DIR/executor.pid"
case "$1" in
  init) python3 executor/katix_executor.py init ;;
  start) mkdir -p -m 700 "$KATIX_EXEC_DIR"; [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null && { echo already running; exit 0; }
         nohup python3 executor/katix_executor.py serve >>"$KATIX_EXEC_DIR/executor.log" 2>&1 & echo $! > "$PIDF"; sleep 1; echo started "$(cat $PIDF)" ;;
  stop) [ -f "$PIDF" ] && kill "$(cat $PIDF)" && rm -f "$PIDF" "$KATIX_RUN_DIR/executor.sock"; echo stopped ;;
  status) [ -f "$PIDF" ] && kill -0 "$(cat $PIDF)" 2>/dev/null && echo running || echo stopped ;;
esac
