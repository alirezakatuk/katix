#!/bin/sh
# Tests that need the real host (kernel namespaces, cgroups, docker). Throwaway dirs/projects only (data/sbtest, data/reltest, project katixrel on port 8474).
#   ./host-tests.sh            sandbox probes (~1 min)
#   ./host-tests.sh release    real self-update + rollback pipeline on a throwaway stack (~10 min, needs ./build.sh image katix-app:dev)
cd "$(dirname "$0")"
case "$1" in
  release) timeout 1500 python3 tests/host/release_check.py ;;
  real) timeout 1800 python3 -u tests/host/real_manager_check.py ;;          # REAL Claude through the REAL manager on throwaway dirs/stack (uses the subscription token: a few short calls)
  *) timeout 300 python3 tests/host/sandbox_check.py ;;
esac
