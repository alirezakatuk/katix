#!/bin/sh
# Runs the test suite in a throwaway container (host has no pip/venv). Usage: ./run-tests.sh [pytest args]
cd "$(dirname "$0")"
TIMEOUT=${TEST_TIMEOUT:-1200} tools/rundocker.sh -m 400m -v "$PWD":/w -w /w -e PIP_ROOT_USER_ACTION=ignore python:3.12-slim sh -c \
  "pip install -q --no-cache-dir -r requirements-dev.txt 2>&1 | tail -1; PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=app python -m pytest -p no:cacheprovider -q $*"
