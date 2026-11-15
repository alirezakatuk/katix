#!/usr/bin/env python3
"""Stub `claude`: emits stream-json. Behaviour from env STUB_MODE: ok | ratelimit_then_ok | hang. Records argv in STUB_LOG."""
import json, os, sys, time
mode = os.environ.get("STUB_MODE", "ok")
log = os.environ.get("STUB_LOG")
if log:
    open(log, "a").write(json.dumps(sys.argv[1:]) + "\n")
n = sum(1 for _ in open(log)) if log else 1
def out(o): print(json.dumps(o), flush=True)
out({"type": "system", "session_id": "sess-1"})
if mode == "hang":
    time.sleep(60)
if mode == "ratelimit_then_ok" and n == 1:
    out({"type": "result", "subtype": "error", "is_error": True, "result": "usage limit reached", "session_id": "sess-1"}); sys.exit(1)
out({"type": "assistant", "message": {"content": [{"type": "text", "text": "working"}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
out({"type": "result", "subtype": "success", "is_error": False, "result": "REPORT: hello world service created", "session_id": "sess-1", "num_turns": 3, "total_cost_usd": 0.01, "duration_ms": 5})
