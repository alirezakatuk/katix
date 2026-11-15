import asyncio, json, os
from datetime import datetime, timedelta, timezone
import httpx
import pytest
from conftest import authed, env, login, fresh_totp  # noqa
from fake_telegram import FakeTelegram
from katix.integrations.telegram import TelegramClient
from katix.core.notifier import Notifier
from katix.push import webpush as W
from katix.push.service import PushService, escalation_job, digest_job, BACKOFF

EP = "https://fcm.googleapis.com/fcm/send/device-1"


class FakePushService:
    """Plays the browser vendor's push service: verifies VAPID, decrypts the payload with the device's private key, records everything."""

    def __init__(self):
        self.priv = W.generate_vapid_private()
        self.pub = W.public_key_b64u(self.priv)
        self.auth = W.b64u(os.urandom(16))
        self.received, self.status, self.calls = [], {}, 0

    def sub(self, ep=EP):
        return {"endpoint": ep, "keys": {"p256dh": self.pub, "auth": self.auth}}

    def handler(self, req: httpx.Request):
        self.calls += 1
        st = self.status.get(req.url.path, 201)
        if st in (201,):
            claims = W.verify_vapid(req.headers["authorization"])
            assert claims["aud"] == f"{req.url.scheme}://{req.url.host}"
            body = json.loads(W.decrypt(req.content, self.priv, self.auth))
            self.received.append({"payload": body, "headers": dict(req.headers), "claims": claims})
        return httpx.Response(st)

    def factory(self):
        return lambda: httpx.AsyncClient(transport=httpx.MockTransport(self.handler))


def setup(env_, tg=False):
    app, c, secret = env_
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    fake = FakePushService()
    app.state.push.client_factory = fake.factory()
    slept = []
    async def nosleep(s): slept.append(s)
    app.state.push.sleep = nosleep
    ftg = None
    if tg:
        ftg = FakeTelegram()
        app.state.settings.apply({"modules.telegram.enabled": True})
        app.state.telegram = TelegramClient("T", 42, client=ftg.client())      # after the settings listener rebuilt (and cleared) it
    return app, c, secret, fake, slept, ftg


def subscribe(c, fake, ep=EP, name="گوشی من"):
    return c.post("/api/push/subscribe", json={"subscription": fake.sub(ep), "name": name})


def N(app, *a, **k):
    return asyncio.run(app.state.notifier.notify(*a, **k))


# ---------- subscriptions
def test_subscribe_validates_host_and_keys_and_needs_login(env):
    app, c, secret = env
    f = FakePushService()
    assert c.post("/api/push/subscribe", json={"subscription": f.sub()}).status_code in (401, 403)
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    assert subscribe(c, f, ep="https://evil.example.com/push").status_code == 422
    assert subscribe(c, f, ep="http://fcm.googleapis.com/x").status_code == 422
    assert c.post("/api/push/subscribe", json={"subscription": {"endpoint": EP, "keys": {"p256dh": "AAAA", "auth": "BBBB"}}}).status_code == 422
    r = subscribe(c, f)
    assert r.status_code == 200 and r.json()["token"] and r.json()["id"]
    d = c.get("/api/push/devices").json()
    assert len(d) == 1 and d[0]["name"] == "گوشی من" and "token_hash" in d[0] and d[0]["token_hash"] is None and "endpoint" not in d[0]
    subscribe(c, f)                                                   # same endpoint again: updated, not duplicated
    assert len(c.get("/api/push/devices").json()) == 1
    assert c.patch(f"/api/push/devices/{d[0]['id']}", json={"name": "آیفون"}).status_code == 200
    assert c.delete(f"/api/push/devices/{d[0]['id']}").status_code == 200 and c.get("/api/push/devices").json() == []


def test_vapid_key_created_once_and_stored_encrypted(env):
    app, c, secret, fake, slept, _ = setup(env)
    k1 = c.get("/api/push/key").json()["public_key"]
    assert c.get("/api/push/key").json()["public_key"] == k1 and len(W.unb64u(k1)) == 65
    raw = app.state.db.execute("SELECT value FROM settings WHERE key='push.vapid_private'").fetchone()[0]
    assert raw.startswith("enc:")
    assert app.state.settings.get("push.vapid_private") not in c.get("/api/settings/schema").text + c.get("/api/settings/history").text
    item = next(s for s in c.get("/api/settings/schema").json()["settings"] if s["key"] == "push.vapid_private")
    assert item["value"]["set"] is True and "value" not in item["value"]


# ---------- delivery
def test_push_delivery_payload_headers_and_deep_link(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    N(app, "reminder", "⏰ یادآوری: قرص", title="یادآوری", link="/#/today", tag="rem-5", actions=[("done", "انجام شد", "/#/today?do=rem_done&id=5"), ("snooze", "۱ ساعت بعد", "/#/today?do=rem_snooze&id=5")])
    assert len(fake.received) == 1
    p, h = fake.received[0]["payload"], fake.received[0]["headers"]
    assert p["t"] == "یادآوری" and "قرص" in p["b"] and p["tag"] == "rem-5" and p["u"] == "/#/today" and p["k"] == "reminder"
    assert [a["action"] for a in p["a"]] == ["done", "snooze"] and p["a"][0]["url"].endswith("do=rem_done&id=5") and p["ack"] and p["l"]
    assert h["content-encoding"] == "aes128gcm" and h["urgency"] == "high" and h["topic"] == "rem-5" and int(h["ttl"]) == 12 * 3600
    log = c.get("/api/push/log").json()
    assert log[0]["status"] == "accepted" and log[0]["device"] == "گوشی من" and log[0]["http_status"] == 201
    assert app.state.db.execute("SELECT link,tag,title FROM notifications").fetchone()[:] == ("/#/today", "rem-5", "یادآوری")


def test_urgency_and_ttl_per_class(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    N(app, "alert", "x", tag="a1"); N(app, "report", "x", tag="r1"); N(app, "order", "x", tag="o1")
    got = {r["payload"]["k"]: r["headers"] for r in fake.received}
    assert got["alert"]["urgency"] == "high" and got["order"]["urgency"] == "normal" and got["report"]["urgency"] == "low" and int(got["report"]["ttl"]) == 3600
    assert next(r for r in fake.received if r["payload"]["k"] == "alert")["payload"]["ri"] is True     # critical stays on screen


@pytest.mark.parametrize("status", [404, 410])
def test_gone_subscription_is_removed(env, status):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    fake.status["/fcm/send/device-1"] = status
    N(app, "alert", "x")
    assert c.get("/api/push/devices").json() == []
    assert c.get("/api/push/log").json()[0]["status"] == "gone" and fake.calls == 1             # no retry on 404/410


def test_server_errors_are_retried_with_backoff_then_counted(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    fake.status["/fcm/send/device-1"] = 503
    N(app, "alert", "x")
    assert fake.calls == len(BACKOFF) + 1 and slept == list(BACKOFF)
    d = c.get("/api/push/devices").json()[0]
    assert d["fail_count"] == 1 and c.get("/api/push/log").json()[0]["status"] == "failed"


def test_auth_errors_are_not_retried(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    for st in (400, 401, 403, 413):
        fake.calls = 0; fake.status["/fcm/send/device-1"] = st
        N(app, "alert", "x")
        assert fake.calls == 1 and slept == []


def test_forged_subscription_endpoint_cannot_be_called(env):
    app, c, secret, fake, slept, _ = setup(env)
    f2 = FakePushService()
    app.state.db.execute("INSERT INTO push_subscriptions(endpoint,p256dh,auth,token_hash,created_at) VALUES (?,?,?,?,?)",
                         ("https://169.254.169.254/latest/meta-data", f2.pub, f2.auth, "x", "2026-01-01T00:00:00Z"))      # bypasses the API
    N(app, "alert", "x")
    assert fake.calls == 0 and f2.calls == 0
    assert c.get("/api/push/log").json()[0]["detail"] == "host_not_allowed"


def test_panic_and_disabled_and_no_devices(env):
    app, c, secret, fake, slept, _ = setup(env)
    N(app, "alert", "no devices")
    assert fake.calls == 0
    subscribe(c, fake)
    app.state.settings.apply({"push.enabled": False})
    N(app, "alert", "disabled")
    assert fake.calls == 0
    app.state.settings.apply({"push.enabled": True, "system.panic": True})
    N(app, "alert", "panic")
    assert fake.calls == 0
    app.state.settings.apply({"system.panic": False})
    N(app, "alert", "ok")
    assert fake.calls == 1


def test_routing_matrix_controls_push(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    r = app.state.settings.get("notify.routing"); r["order"] = ["web"]
    app.state.settings.apply({"notify.routing": r}, totp_ok=True)
    N(app, "order", "web only")
    assert fake.calls == 0
    N(app, "alert", "pushed")
    assert fake.calls == 1


# ---------- privacy, badge, size
def test_hide_details_sends_generic_text_and_no_actions(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    app.state.settings.apply({"push.hide_details": True})
    N(app, "reminder", "⏰ یادآوری: نتیجه آزمایش خون", title="یادآوری", actions=[("done", "انجام", "/#/x")])
    p = fake.received[0]["payload"]
    assert "آزمایش خون" not in json.dumps(p, ensure_ascii=False) and p["a"] == [] and p["t"] == "یادآوری"
    assert app.state.db.execute("SELECT text FROM notifications").fetchone()[0].endswith("نتیجه آزمایش خون")     # details remain inside the app


def test_badge_counts_approvals_alerts_due_reminders(env):
    from katix.modules import productivity as P
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    con = app.state.db
    con.execute("INSERT INTO approvals(id,action,params,risk,status,hash,preview,created_at) VALUES ('a','x','{}','low','pending','h','p','2026-01-01T00:00:00Z')")
    con.execute("INSERT INTO checks(name,kind,params,created_at) VALUES ('c','http','{}','2026-01-01T00:00:00Z')")
    con.execute("INSERT INTO alerts(check_id,opened_at) VALUES (1,'2026-01-01T00:00:00Z')")
    P.add_reminder(con, "x", "2020-01-01 10:00")
    N(app, "reminder", "x")
    assert fake.received[-1]["payload"]["bd"] == 3
    app.state.settings.apply({"push.badge": False})
    N(app, "alert", "y")
    assert fake.received[-1]["payload"]["bd"] is None


def test_long_text_is_trimmed_below_the_record_limit(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    N(app, "alert", "ب" * 5000, title="ت" * 600, actions=[("a", "x" * 300, "/#/y" * 300)])
    assert len(fake.received) == 1 and len(fake.received[0]["payload"]["b"]) <= 240


# ---------- dedupe / escalation / quiet / digest
def test_push_accepted_suppresses_telegram_but_failure_falls_back(env):
    app, c, secret, fake, slept, ftg = setup(env, tg=True)
    app.state.notifier = Notifier(app.state.db, lambda: app.state.telegram, lambda: app.state.push)
    N(app, "reminder", "no device")
    assert ftg.texts() == ["no device"]                               # no device: Telegram as before
    subscribe(c, fake)
    N(app, "reminder", "both")
    assert fake.calls == 1 and ftg.texts() == ["no device"]            # push reached the phone: do not ring twice
    fake.status["/fcm/send/device-1"] = 410
    N(app, "reminder", "gone")
    assert ftg.texts()[-1] == "gone"                                    # push failed -> Telegram covers it


def test_dedupe_can_be_turned_off(env):
    app, c, secret, fake, slept, ftg = setup(env, tg=True)
    app.state.notifier = Notifier(app.state.db, lambda: app.state.telegram, lambda: app.state.push)
    subscribe(c, fake)
    app.state.settings.apply({"push.dedupe_telegram": False})
    N(app, "reminder", "x")
    assert fake.calls == 1 and ftg.texts() == ["x"]


def test_critical_alert_escalates_to_telegram_only_if_unopened(env):
    app, c, secret, fake, slept, ftg = setup(env, tg=True)
    app.state.notifier = Notifier(app.state.db, lambda: app.state.telegram, lambda: app.state.push)
    subscribe(c, fake)
    N(app, "alert", "🚨 disk")
    assert fake.calls == 1 and ftg.texts() == []
    due = datetime.now(timezone.utc) + timedelta(minutes=6)
    asyncio.run(escalation_job(app, now=datetime.now(timezone.utc) + timedelta(minutes=1)))
    assert ftg.texts() == []                                            # not due yet
    asyncio.run(escalation_job(app, now=due))
    assert ftg.texts() == ["🚨 disk"]                                   # unopened after N minutes -> Telegram too
    asyncio.run(escalation_job(app, now=due))
    assert ftg.texts() == ["🚨 disk"]                                   # only once
    # an alert that was opened (push click) is never escalated
    N(app, "alert", "🚨 second")
    lg = c.get("/api/push/log").json()[0]
    token = app.state.push.ack_token(lg["id"])
    assert c.post("/api/push/ack", json={"id": lg["id"], "token": token, "event": "clicked"}).status_code == 200
    asyncio.run(escalation_job(app, now=due + timedelta(minutes=10)))
    assert ftg.texts() == ["🚨 disk"]


def test_escalation_zero_sends_telegram_together(env):
    app, c, secret, fake, slept, ftg = setup(env, tg=True)
    app.state.notifier = Notifier(app.state.db, lambda: app.state.telegram, lambda: app.state.push)
    subscribe(c, fake)
    app.state.settings.apply({"push.escalate_after_min": 0})
    N(app, "alert", "🚨 now")
    assert fake.calls == 1 and ftg.texts() == ["🚨 now"]


def test_quiet_hours_hold_normal_push_but_critical_passes_and_info_is_digested(env):
    from katix.core.jalali import tz
    T = lambda h, m=0: datetime(2026, 11, 10, h, m, tzinfo=tz()).astimezone(timezone.utc)
    app, c, secret, fake, slept, ftg = setup(env)
    subscribe(c, fake)
    app.state.settings.apply({"quiet.enabled": True, "quiet.start": "23:00", "quiet.end": "07:00"})
    night = T(23, 30)
    N(app, "reminder", "normal", now_utc=night)
    assert fake.calls == 0
    N(app, "alert", "critical", now_utc=night)
    assert fake.calls == 1
    N(app, "info", "low one", title="یک", now_utc=night)
    assert fake.calls == 1 and app.state.db.execute("SELECT COUNT(*) FROM push_queue").fetchone()[0] == 1


def test_info_is_digested_into_one_push(env):
    app, c, secret, fake, slept, ftg = setup(env)
    subscribe(c, fake)
    for i in range(4):
        N(app, "info", f"خبر {i}", title=f"عنوان {i}")
    assert fake.calls == 0 and app.state.db.execute("SELECT COUNT(*) FROM push_queue").fetchone()[0] == 4
    asyncio.run(digest_job(app, now=datetime.now(timezone.utc) + timedelta(minutes=10)))
    assert fake.calls == 0                                              # window (60 min) not reached
    asyncio.run(digest_job(app, now=datetime.now(timezone.utc) + timedelta(minutes=61)))
    assert fake.calls == 1 and "۴" in fake.received[0]["payload"]["t"] and "و ۱ مورد دیگر" in fake.received[0]["payload"]["b"]
    assert app.state.db.execute("SELECT COUNT(*) FROM push_queue").fetchone()[0] == 0
    app.state.settings.apply({"push.digest_low": False})
    N(app, "info", "فوری")
    assert fake.calls == 2


# ---------- service-worker endpoints
def test_ack_endpoint_needs_valid_token_not_a_session(env):
    app, c, secret, fake, slept, _ = setup(env)
    subscribe(c, fake)
    N(app, "alert", "x")
    lg = c.get("/api/push/log").json()[0]
    c.cookies.clear(); c.headers.pop("X-CSRF", None)                    # the service worker has neither a session nor a CSRF header
    assert c.post("/api/push/ack", json={"id": lg["id"], "token": "bad", "event": "clicked"}).status_code == 403
    assert c.post("/api/push/ack", json={"id": lg["id"], "token": app.state.push.ack_token(lg["id"]), "event": "launch-missiles"}).status_code == 403
    assert c.post("/api/push/ack", json={"id": lg["id"], "token": app.state.push.ack_token(lg["id"] + 1), "event": "clicked"}).status_code == 403
    assert c.post("/api/push/ack", json={"id": lg["id"], "token": app.state.push.ack_token(lg["id"]), "event": "clicked"}).status_code == 200
    assert app.state.db.execute("SELECT read FROM notifications").fetchone()[0] == 1
    assert app.state.db.execute("SELECT COUNT(*) FROM push_log WHERE status='clicked'").fetchone()[0] == 1


def test_resubscribe_with_device_token_replaces_endpoint(env):
    app, c, secret, fake, slept, _ = setup(env)
    token = subscribe(c, fake).json()["token"]
    f2 = FakePushService()
    c.cookies.clear()
    new = f2.sub("https://updates.push.services.mozilla.com/wpush/v2/new")
    assert c.post("/api/push/resubscribe", json={"device_token": "wrong", "subscription": new}).status_code == 403
    assert c.post("/api/push/resubscribe", json={"device_token": token, "subscription": f2.sub("https://evil.example/x")}).status_code == 403
    assert c.post("/api/push/resubscribe", json={"device_token": token, "subscription": new}).status_code == 200
    row = app.state.db.execute("SELECT endpoint FROM push_subscriptions").fetchone()
    assert row[0] == new["endpoint"] and app.state.db.execute("SELECT COUNT(*) FROM push_subscriptions").fetchone()[0] == 1


def test_test_endpoint_and_no_devices(env):
    app, c, secret, fake, slept, _ = setup(env)
    assert c.post("/api/push/test", json={}).status_code == 409
    subscribe(c, fake)
    app.state.settings.apply({"quiet.enabled": True, "quiet.start": "00:00", "quiet.end": "23:59"})
    r = c.post("/api/push/test", json={}).json()
    assert r == {"sent": 1, "accepted": 1} and fake.received[0]["payload"]["t"] == "آزمایش اعلان"      # bypasses quiet hours/routing on purpose


def test_rotate_key_needs_totp_and_invalidates_devices(env):
    app, c, secret, fake, slept, _ = setup(env)
    old = c.get("/api/push/key").json()["public_key"]
    subscribe(c, fake)
    assert c.post("/api/push/rotate-key", json={}).status_code == 403
    r = c.post("/api/push/rotate-key", json={"totp": fresh_totp(secret)})
    assert r.status_code == 200 and r.json()["removed_devices"] == 1
    assert c.get("/api/push/key").json()["public_key"] != old and c.get("/api/push/devices").json() == []
    assert any(e["event"] == "vapid_rotated" for e in c.get("/api/security/audit").json()["entries"])


def test_status_endpoint(env):
    app, c, secret, fake, slept, _ = setup(env)
    st = c.get("/api/push/status").json()
    assert st["enabled"] is True and st["devices"] == 0 and len(W.unb64u(st["public_key"])) == 65 and "push" in st["routing"]["alert"]


def test_reminder_snooze_endpoint(env):
    from katix.modules import productivity as P
    app, c, secret, fake, slept, _ = setup(env)
    r = P.add_reminder(app.state.db, "قرص", "2020-01-01 10:00")
    s = c.post(f"/api/reminders/{r['id']}/snooze", json={"minutes": 60}).json()
    assert s["text"] == "قرص" and s["fire_at"] > r["fire_at"] and s["sent_at"] is None
    assert c.post(f"/api/reminders/{r['id']}/snooze", json={"minutes": 99999}).status_code == 422


def test_ios_devices_get_declarative_web_push_android_gets_the_worker_payload(env):
    app, c, secret, fake, slept, _ = setup(env)
    ios, droid = FakePushService(), FakePushService()
    fake_by_ep = {"/fcm/send/ios": ios, "/fcm/send/droid": droid}
    def handler(req):
        return fake_by_ep[req.url.path].handler(req)
    app.state.push.client_factory = lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    c.post("/api/push/subscribe", json={"subscription": ios.sub("https://web.push.apple.com/fcm/send/ios"), "name": "آیفون"}, headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 27_0 like Mac OS X) Safari/605"})
    c.post("/api/push/subscribe", json={"subscription": droid.sub("https://fcm.googleapis.com/fcm/send/droid"), "name": "اندروید"}, headers={"user-agent": "Mozilla/5.0 (Linux; Android 15) Chrome/130"})
    fake_by_ep = {"/fcm/send/ios": ios, "/fcm/send/droid": droid}
    N(app, "reminder", "⏰ یادآوری: قرص", title="یادآوری", link="/#/act/reminder/5", tag="rem-5", actions=[("done", "انجام شد", "/#/x")])
    p_ios = ios.received[0]["payload"]
    assert p_ios["web_push"] == 8030 and p_ios["notification"]["title"] == "یادآوری" and p_ios["notification"]["dir"] == "rtl" and p_ios["notification"]["lang"] == "fa"
    nav = p_ios["notification"]["navigate"]
    assert nav.startswith("https://katix.example.com/#/act/reminder/5?l=") and "&t=" in nav and "app_badge" in p_ios["notification"] and "a" not in p_ios["notification"]
    p_and = droid.received[0]["payload"]
    assert "web_push" not in p_and and p_and["a"][0]["action"] == "done" and p_and["u"] == "/#/act/reminder/5"
    # the navigate link's token acknowledges the notification without a session (no worker runs for declarative pushes)
    import re
    lg, tok = re.search(r"l=(\d+)&t=([0-9a-f]+)", nav).groups()
    c.cookies.clear(); c.headers.pop("X-CSRF", None)
    assert c.post("/api/push/ack", json={"id": int(lg), "token": tok, "event": "clicked"}).status_code == 200
