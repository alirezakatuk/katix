import fake_services as F


def run(C, check, sse):
    @check("telegram: owner message answered by the brain over the real poller")
    def _():
        # the app may be in poll backoff because the fake server started after it: toggling the module reloads the bot at once
        C.put("/api/settings", json={"changes": {"modules.telegram.enabled": False}})
        C.put("/api/settings", json={"changes": {"modules.telegram.enabled": True}})
        F.tg_push("سلام تلگرام")
        assert F.wait_for(lambda: "پاسخ: سلام تلگرام" in F.tg_texts(), 30), F.tg_texts()  # app may be in poll backoff: fake server starts after the app

    @check("telegram: stranger gets no reply")
    def _():
        n = len(F.tg_texts())
        F.tg_push("hack", uid=999, chat=999)
        F.tg_push("بعدی")  # owner message after it, so we know the stranger one was processed before
        assert F.wait_for(lambda: "پاسخ: بعدی" in F.tg_texts())
        assert not any("hack" in t for t in F.tg_texts()[n:])

    @check("reminder due now is delivered to telegram + web exactly once")
    def _():
        import time
        C.post("/api/reminders", json={"text": "e2e-reminder", "when": "2020/01/01 10:00"})  # past (Gregorian-style year)
        assert F.wait_for(lambda: any("e2e-reminder" in t for t in F.tg_texts()), 40), F.tg_texts()
        time.sleep(22)
        assert sum("e2e-reminder" in t for t in F.tg_texts()) == 1
        assert any("e2e-reminder" in n["text"] for n in C.get("/api/notifications").json())

    @check("telegram conversation visible in web UI list")
    def _():
        assert any(x["channel"] == "telegram" for x in C.get("/api/conversations").json())
