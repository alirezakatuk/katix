"""Loopback-only endpoint used by the MCP bridge. Authenticated by a random per-process token."""
import hmac

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..brain import tools as T


class CallIn(BaseModel):
    name: str
    arguments: dict = {}
    scope: str = "chat"


def build_router(app) -> APIRouter:
    r = APIRouter(prefix="/internal")

    def auth(request: Request):
        tok = request.headers.get("x-internal-token", "")
        host = request.client.host if request.client else ""
        if not app.state.internal_token or not hmac.compare_digest(tok, app.state.internal_token) or host not in ("127.0.0.1", "::1"):
            raise HTTPException(403, "forbidden")

    @r.get("/tools")
    def tools(request: Request, scope: str = "chat"):
        auth(request)
        S = app.state.settings
        from ..core import registry as R
        return [t for t in T.mcp_specs(app.state.tools)
                if t["name"] in S.get("brain.tools_enabled") and S.get(f"modules.{R.TOOL_MODULE.get(t['name'], 'tasks')}.enabled" if t["name"] in R.TOOL_MODULE else "modules.tasks.enabled") is not None
                and (t["name"] not in R.TOOL_MODULE or S.get(f"modules.{R.TOOL_MODULE[t['name']]}.enabled"))]

    @r.post("/tool")
    def call(b: CallIn, request: Request):
        auth(request)
        try:
            res = app.state.call_tool(b.name, b.arguments)
        except T.ToolError as e:
            raise HTTPException(400, str(e))
        app.state.audit("brain", "tool_call", {"tool": b.name})
        return {"result": res}

    return r
