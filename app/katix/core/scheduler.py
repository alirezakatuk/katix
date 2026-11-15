"""Tiny in-process scheduler. Jobs are async callables run when due; failures never kill the loop."""
import asyncio
import logging
import time


class Scheduler:
    def __init__(self):
        self.jobs = []  # dicts: name, every (seconds), fn, last (monotonic)
        self.errors = {}

    def add(self, name, every, fn, run_at_start=False):
        self.jobs.append({"name": name, "every": every, "fn": fn, "last": 0 if run_at_start else time.monotonic(), "last_run": None})

    async def run_due(self, force=False):
        now = time.monotonic()
        for j in self.jobs:
            if force or now - j["last"] >= j["every"]:
                j["last"] = now
                j["last_run"] = time.time()
                try:
                    await j["fn"]()
                    self.errors.pop(j["name"], None)
                except Exception as e:
                    self.errors[j["name"]] = type(e).__name__
                    logging.getLogger("katix.scheduler").warning("job %s failed: %s", j["name"], type(e).__name__)

    async def run_forever(self, tick=5):
        while True:
            await self.run_due()
            await asyncio.sleep(tick)

    def status(self):
        return [{"name": j["name"], "every_s": j["every"], "last_run": j.get("last_run"), "error": self.errors.get(j["name"])} for j in self.jobs]
