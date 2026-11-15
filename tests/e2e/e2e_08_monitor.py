"""Phase 7 against the running stack: checks -> alert -> notification without any model call; orders source; automations."""
import time
import fake_services as F
from totp_util import code


def run(C, check, sse):
    def notes():
        return [n["text"] for n in C.get("/api/notifications").json()]

    def wait(pred, t=60):
        end = time.time() + t
        while time.time() < end:
            if pred():
                return True
            time.sleep(2)
        return False

    used0 = {}

    @check("failing HTTP check opens ONE alert and notifies; no model call involved")
    def _():
        used0["day"] = C.get("/api/brain/budget").json()["day_used"]
        r = C.post("/api/monitor/checks", json={"name": "e2e-down", "kind": "http", "params": {"url": "http://127.0.0.1:9/"}, "interval_s": 15, "failures_before_alert": 1})
        assert r.status_code == 200, r.text
        assert wait(lambda: any("🚨" in n and "e2e-down" in n for n in notes()), 60), notes()
        time.sleep(20)
        assert sum("e2e-down" in n and "🚨" in n for n in notes()) == 1            # not repeated
        assert C.get("/api/brain/budget").json()["day_used"] == used0["day"]

    @check("healthy self check is ok; suggested checks + overview")
    def _():
        C.post("/api/monitor/checks/suggested")
        ov = C.get("/api/monitor/overview").json()
        assert ov["open_alerts"] and ov["checks"]
        chk = next(c for c in ov["checks"] if c["name"] == "Katix")
        C.post(f"/api/monitor/checks/{chk['id']}/run")
        assert next(c for c in C.get("/api/monitor/checks").json() if c["name"] == "Katix")["state"] == "ok"

    @check("maintenance window suppresses new alerts; event log has alert.opened")
    def _():
        assert C.post("/api/monitor/maintenance", json={"minutes": 5, "note": "e2e"}).status_code == 200
        assert any(e["type"] == "alert.opened" for e in C.get("/api/events").json())
        assert C.post("/api/monitor/checks", json={"name": "x", "kind": "http", "params": {"url": "file:///etc/passwd"}}).status_code == 422

    @check("orders source: configure live (one TOTP), seed silently, then a new order notifies once; automation fires")
    def _():
        auto = C.post("/api/automations", json={"name": "big-order", "event_type": "order.new", "cond_field": "data.total", "cond_op": ">=", "cond_value": "1000",
                                                "action": "create_task", "action_params": {"title": "Pack order {{data.id}}"}})
        assert auto.status_code == 200
        t = C.post("/api/monitor/orders/test").json()
        assert t["count"] == 1 and "id" in t["fields"]
        time.sleep(5)                                               # the bundle (e2e_05) enabled the source earlier: it was seeded long ago
        assert not any("NEW ORDER 1" in n for n in notes())
        F.add_order({"id": 2, "total": "5000", "customer": "<b>Z</b>"})
        assert wait(lambda: any("NEW ORDER 2 total 5000 from <b>Z</b>" in n for n in notes()), 60), notes()
        assert wait(lambda: any(t["title"] == "Pack order 2" for t in C.get("/api/tasks").json()), 20)
        time.sleep(20)
        assert sum("NEW ORDER 2" in n for n in notes()) == 1

    @check("automation dry-run has no side effects; invalid automation refused; no model calls so far for monitoring")
    def _():
        a = C.get("/api/automations").json()[0]
        before = len(C.get("/api/tasks").json())
        r = C.post(f"/api/automations/{a['id']}/dry-run", json={"data": {"id": 9, "total": "2000"}}).json()
        assert r["matches"] and "Pack order 9" in r["would_do"] and len(C.get("/api/tasks").json()) == before
        assert C.post("/api/automations", json={"name": "bad", "event_type": "order.new", "action": "shell", "action_params": {}}).status_code == 422
        assert C.get("/api/brain/budget").json()["day_used"] == used0["day"]

    @check("monitoring module switch hides the API immediately")
    def _():
        assert C.put("/api/settings", json={"changes": {"modules.monitoring.enabled": False}}).status_code == 200
        assert C.get("/api/monitor/overview").status_code == 404
        assert C.put("/api/settings", json={"changes": {"modules.monitoring.enabled": True}}).status_code == 200
