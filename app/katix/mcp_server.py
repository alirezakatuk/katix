"""Minimal MCP stdio server (JSON-RPC, newline-delimited) exposing Katix tools to `claude -p`.
It holds NO data and NO secrets of its own: it forwards to the app's loopback-only internal endpoint using a
per-process token passed via environment. Started by the claude CLI via --mcp-config."""
import json
import os
import sys
import urllib.request

BASE = os.environ.get("KATIX_INTERNAL_URL", "http://127.0.0.1:8470")
TOKEN = os.environ.get("KATIX_INTERNAL_TOKEN", "")
SCOPE = os.environ.get("KATIX_TOOL_SCOPE", "chat")


def _http(path, payload=None):
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"X-Internal-Token": TOKEN, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def handle(msg):
    m, id_ = msg.get("method"), msg.get("id")
    if m == "initialize":
        return {"protocolVersion": msg["params"].get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}},
                "serverInfo": {"name": "katix", "version": "1"}}
    if m == "tools/list":
        return {"tools": _http("/internal/tools?scope=" + SCOPE)}
    if m == "tools/call":
        p = msg["params"]
        try:
            res = _http("/internal/tool", {"name": p["name"], "arguments": p.get("arguments", {}), "scope": SCOPE})
            return {"content": [{"type": "text", "text": json.dumps(res["result"], ensure_ascii=False)}], "isError": False}
        except Exception as e:  # tool errors are returned to the model, never crash the server
            return {"content": [{"type": "text", "text": "error: " + str(e)[:300]}], "isError": True}
    if m == "ping":
        return {}
    return None


def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if "id" not in msg:  # notification
            continue
        try:
            res = handle(msg)
            out = {"jsonrpc": "2.0", "id": msg["id"], "result": res} if res is not None else \
                  {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": "method not found"}}
        except Exception as e:
            out = {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32000, "message": str(e)[:200]}}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
