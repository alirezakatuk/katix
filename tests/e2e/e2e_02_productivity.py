def run(C, check, sse):
    @check("task/note/goal/reminder lifecycle over real HTTP")
    def _():
        t = C.post("/api/tasks", json={"title": "e2e task", "due": "1405/08/25 09:00"}).json()
        assert "آبان" in t["due_at_fa"]
        C.patch(f"/api/tasks/{t['id']}", json={"status": "done"})
        assert all(x["id"] != t["id"] for x in C.get("/api/tasks").json())
        n = C.post("/api/notes", json={"body": "یادداشت آزمایشی تلگرام"}).json()
        assert C.get("/api/notes", params={"q": "تلگرام"}).json()[0]["id"] == n["id"]
        g = C.post("/api/goals", json={"title": "e2e goal"}).json()
        assert C.patch(f"/api/goals/{g['id']}", json={"progress": 40}).json()["progress"] == 40
        r = C.post("/api/reminders", json={"text": "e2e", "when": "1405/09/01 08:00"}).json()
        assert C.get("/api/today").json()["reminders"][0]["id"] == r["id"]

    @check("static JS has all views")
    def _():
        main = C.get("/js/main.js").text
        for k in ("tasks", "notes", "goals", "today", "manager", "settings"):
            assert k in main
        for page in ("tasks", "notes", "goals", "today", "manager"):
            r = C.get(f"/js/pages/{page}.js")
            assert r.status_code == 200 and "export async function render" in r.text, page

    @check("internal tool endpoint refuses outside callers")
    def _():
        assert C.get("/internal/tools").status_code == 403
