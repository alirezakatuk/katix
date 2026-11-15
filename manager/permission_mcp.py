#!/usr/bin/env python3
"""Minimal stdio MCP server exposing one tool, `approve`, used as Claude Code's --permission-prompt-tool.
It forwards every permission request to the manager's per-job unix socket and returns the decision (allow/deny).
Fails CLOSED: any error -> deny."""
import json
import os
import socket
import sys


def ask(payload):
    try:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(float(os.environ.get("KATIX_PERM_TIMEOUT", "90000")))
        s.connect(os.environ["KATIX_PERM_SOCK"])
        s.sendall((json.dumps({"token": os.environ.get("KATIX_PERM_TOKEN", ""), **payload}) + "\n").encode())
        buf = b""
        while not buf.endswith(b"\n"):
            c = s.recv(65536)
            if not c:
                break
            buf += c
        return json.loads(buf)
    except Exception:
        return {"behavior": "deny", "message": "permission service unavailable"}


def reply(i, result=None, error=None):
    m = {"jsonrpc": "2.0", "id": i}
    m.update({"error": error} if error else {"result": result})
    sys.stdout.write(json.dumps(m) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        m, i = req.get("method"), req.get("id")
        if m == "initialize":
            reply(i, {"protocolVersion": req.get("params", {}).get("protocolVersion", "2024-11-05"), "capabilities": {"tools": {}}, "serverInfo": {"name": "katixmgr", "version": "1"}})
        elif m == "tools/list":
            reply(i, {"tools": [{"name": "release", "description": "Deploy a tested Katix worktree through the safe pipeline (tests, e2e, build, backup, switch, smoke, auto-rollback). Args: worktree (path inside your workspace), tag, branch.", "inputSchema": {"type": "object", "properties": {"worktree": {"type": "string"}, "tag": {"type": "string"}, "branch": {"type": "string"}}, "required": ["worktree", "tag"]}}, {"name": "approve", "description": "permission gate", "inputSchema": {"type": "object", "properties": {"tool_name": {"type": "string"}, "input": {"type": "object"}}, "required": ["tool_name", "input"]}}]})
        elif m == "tools/call" and (req.get("params") or {}).get("name") == "release":
            a = (req.get("params") or {}).get("arguments") or {}
            d = ask({"action": "release", "worktree": a.get("worktree", ""), "tag": a.get("tag", ""), "branch": a.get("branch")})
            reply(i, {"content": [{"type": "text", "text": json.dumps(d)}]})
        elif m == "tools/call":
            a = (req.get("params") or {}).get("arguments") or {}
            d = ask({"tool": a.get("tool_name", ""), "input": a.get("input", {})})
            if d.get("behavior") == "allow":
                out = {"behavior": "allow", "updatedInput": a.get("input", {})}
            else:
                out = {"behavior": "deny", "message": d.get("message", "denied")}
            reply(i, {"content": [{"type": "text", "text": json.dumps(out)}]})
        elif i is not None:
            reply(i, error={"code": -32601, "message": "unknown method"})


if __name__ == "__main__":
    main()
