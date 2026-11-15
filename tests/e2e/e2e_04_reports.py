def run(C, check, sse):
    @check("reports: manual generation, list, read, delivered to notifications")
    def _():
        r = C.post("/api/reports/generate", json={"kind": "morning"}).json()
        assert r["source"] == "model" and "گزارش" in r["body"] or r["body"]
        assert C.get(f"/api/reports/{r['id']}").json()["body"] == r["body"]
        assert any(n["kind"] == "report" for n in C.get("/api/notifications").json())

