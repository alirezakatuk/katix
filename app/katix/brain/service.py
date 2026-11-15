"""Budgeted, ledgered access to the brain. Everything that calls the model goes through BrainService.ask()."""
import time
from datetime import datetime, timedelta, timezone

from ..core import registry as R
from ..core import settings as ST
from ..core.db import utcnow
from .prompt import build_system


def _count_since(con, delta):
    since = (datetime.now(timezone.utc) - delta).strftime("%Y-%m-%dT%H:%M:%SZ")
    return con.execute("SELECT COUNT(*) FROM brain_calls WHERE ts>?", (since,)).fetchone()[0]


def model_setting(purpose):
    if purpose.startswith("report:"):
        return "brain.model_reports"
    if purpose.startswith(("summary", "news")):
        return "brain.model_summaries"
    return "brain.model_chat"


class BrainService:
    def __init__(self, con, brain):
        self.con, self.brain = con, brain

    def budget_state(self):
        S = ST.current()
        hl, dl = S.get("brain.hourly_limit"), S.get("brain.daily_limit")
        h, d = _count_since(self.con, timedelta(hours=1)), _count_since(self.con, timedelta(days=1))
        return {"hour_used": h, "hour_limit": hl, "day_used": d, "day_limit": dl, "ok": h < hl and d < dl}

    async def ask(self, purpose, history, text, *, system=None, tools=False):
        """Async generator of brain events; records every call in brain_calls."""
        S = ST.current()
        if S.get("system.panic") and purpose.startswith(R.AUTOMATIC_PURPOSES):
            yield {"type": "error", "code": "panic"}
            return
        if not self.budget_state()["ok"]:
            yield {"type": "error", "code": "budget_exceeded"}
            return
        opts = {"model": S.get(model_setting(purpose)), "max_turns": S.get("brain.max_turns"), "timeout": S.get("brain.timeout_s"),
                "effort": S.get("brain.effort") or None, "token": S.get("brain.claude_token") or None}
        t0 = time.monotonic()
        ok, tin, tout, err = 0, 0, 0, None
        try:
            async for ev in self.brain.run(system if system is not None else build_system(self.con), history, text, tools=tools, **opts):
                if ev["type"] == "done":
                    ok, tin, tout = 1, ev.get("tokens_in", 0), ev.get("tokens_out", 0)
                elif ev["type"] == "error":
                    err = ev["code"]
                yield ev
        finally:
            self.con.execute(
                "INSERT INTO brain_calls(ts,purpose,ok,tokens_in,tokens_out,duration_ms,error) VALUES (?,?,?,?,?,?,?)",
                (utcnow(), purpose, ok, tin, tout, int((time.monotonic() - t0) * 1000), err or (None if ok else "aborted")))

    async def ask_text(self, purpose, text, *, history=None, system=None, tools=False):
        out, err = "", None
        async for ev in self.ask(purpose, history or [], text, system=system, tools=tools):
            if ev["type"] == "done":
                out = ev["text"]
            elif ev["type"] == "error":
                err = ev["code"]
        return out, err
