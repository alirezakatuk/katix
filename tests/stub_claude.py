#!/usr/bin/env python3
"""Stand-in for the `claude` CLI: emits stream-json like claude -p. Behaviour chosen by the prompt text."""
import json, sys, time
argv = sys.argv
prompt = argv[argv.index("-p") + 1]
def out(o): print(json.dumps(o), flush=True)
if "HANG" in prompt:
    time.sleep(60)
if "ERR" in prompt:
    out({"type": "result", "is_error": True, "result": "usage limit reached", "usage": {}})
    sys.exit(1)
if "ENVDUMP" in prompt:
    out({"type": "result", "is_error": False, "result": ",".join(sorted(__import__("os").environ)), "usage": {}})
    sys.exit(0)
for part in ["سلام ", "دنیا"]:
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": part}}})
out({"type": "result", "is_error": False, "result": "سلام دنیا", "usage": {"input_tokens": 11, "output_tokens": 5},
     "argv_has_tools_off": "--tools" in argv, "env_keys": sorted(__import__("os").environ)})
