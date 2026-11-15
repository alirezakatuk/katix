"""Owner bug (TOTP): paste/autofill, Persian digits, replay vs the UI, specific reasons, other-entry hints, audit detail, window on success."""
import json, os, sys, threading, time, base64, tempfile
import pyotp
import pytest
from conftest import login, fresh_totp, xenv, env  # noqa
from katix.core import security as sec

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "executor"))
import katix_manager as M  # noqa
import katix_executor as X  # noqa
from katix.integrations.manager import ManagerClient  # noqa

FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
AR = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def sens(c, n, **kw):
    return c.put("/api/settings", json={"changes": {"brain.claude_token": f"tok-{n}"}, **kw})


# ------------------------------------------------------------------ (2) normalisation, never a 500
@pytest.mark.parametrize("fmt", [lambda c: c, lambda c: c.translate(FA), lambda c: c.translate(AR), lambda c: c[:3] + " " + c[3:], lambda c: c[:3] + "-" + c[3:], lambda c: f"‏{c.translate(FA)}‎", lambda c: " " + c + "\n"])
def test_code_formats_accepted(env, fmt):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    code = fresh_totp(secret)
    r = sens(c, 1, totp=fmt(code))
    assert r.status_code == 200, (r.status_code, r.text)


def test_non_ascii_junk_is_a_clean_403_never_500(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    for bad in ["۱۲۳۴۵۶", "١٢٣٤٥٦", "١٢٣abc", "²²²²²²", "１２３４５６", "", None, "123", "1234567", "🙂🙂🙂🙂🙂🙂", "\x00\x00\x00"]:
        r = sens(c, 2, totp=bad)
        assert r.status_code == 403 and r.json()["detail"]["error"] == "totp_required", (bad, r.status_code)
    assert not sec.verify_totp(app.state.db, "JBSWY3DPEHPK3PXP", "۱۲۳۴۵۶")        # str.isdigit() is True for these; must not raise
    assert sec.normalize_code("۱۲۳ ۴۵۶") == "123456" and sec.normalize_code(None) == ""


def test_login_accepts_persian_digits(env):
    app, c, secret = env
    r = c.post("/api/auth/login", json={"password": "correct horse battery staple"[:0] or __import__("conftest").PW, "totp": fresh_totp(secret).translate(FA)})
    assert r.status_code == 200


# ------------------------------------------------------------------ (3) one successful check opens the window: several requests, one code
def test_one_code_covers_a_multi_request_save_and_the_next_minutes(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    code = fresh_totp(secret)
    assert sens(c, 1).status_code == 403                                            # no code yet
    assert sens(c, 2, totp=code).status_code == 200                                   # accepted: opens the step-up window
    for n in (3, 4, 5):                                                                # following requests (same save / next minutes) carry the SAME, now used, code
        assert sens(c, n, totp=code).status_code == 200, n
    assert c.post("/api/settings/reset", json={"key": "brain.hourly_limit", "totp": code}).status_code == 200
    app.state.db.execute("UPDATE sessions SET stepup_until=?", (time.time() - 1,))     # window over: a replayed code is rejected with the REAL reason
    r = sens(c, 6, totp=code)
    assert r.status_code == 403 and r.json()["detail"]["reason"] == "replayed"


def test_login_code_does_not_poison_the_next_sensitive_action(env):
    """Root cause #1: the owner logs in and immediately saves a sensitive setting typing the SAME visible code (same 30 s step): used by the login -> rejected.
    Now the login opens the window, so the same code is not needed (and if it IS asked, the error says 'already used')."""
    app, c, secret = env
    code = fresh_totp(secret)
    r = c.post("/api/auth/login", json={"password": __import__("conftest").PW, "totp": code})
    assert r.status_code == 200
    c.headers.update({"X-CSRF": r.json()["csrf"]})
    assert sens(c, 1, totp=code).status_code == 200


def test_setup_and_wizard_flows_use_the_window(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret, window=True).json()["csrf"]})
    assert sens(c, 1).status_code == 200


# ------------------------------------------------------------------ (4) specific reasons + audit detail without the code
def audit_details(c):
    return [json.loads(e["detail"]) if isinstance(e["detail"], str) else e["detail"] for e in c.get("/api/security/audit").json()["entries"] if e["event"] == "totp_check_failed"]


def test_reasons_are_specific_and_audited_without_the_code(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    t = pyotp.TOTP(secret)
    # empty probe: asks for a code but is NOT a failure
    r = sens(c, 1)
    assert r.json()["detail"]["reason"] == "empty" and audit_details(c) == []
    r = sens(c, 1, totp="123")
    assert r.json()["detail"]["reason"] == "format" and "۶ رقم" in r.json()["detail"]["message"]
    r = sens(c, 1, totp="000000")
    assert r.json()["detail"]["reason"] == "wrong" and "نادرست" in r.json()["detail"]["message"]
    old = t.at(sec._now() - 100)                                                    # 3-4 steps ago: outside the +-1 tolerance but a real, recent code
    r = sens(c, 1, totp=old)
    assert r.json()["detail"]["reason"] == "expired" and "منقضی" in r.json()["detail"]["message"]
    good = fresh_totp(secret)
    assert sens(c, 2, totp=good).status_code == 200
    app.state.db.execute("UPDATE sessions SET stepup_until=NULL")
    r = sens(c, 3, totp=good)
    assert r.json()["detail"]["reason"] == "replayed" and "قبلاً استفاده" in r.json()["detail"]["message"]
    det = audit_details(c)
    assert {d["reason"] for d in det} >= {"format", "wrong", "expired", "replayed"}
    blob = json.dumps(c.get("/api/security/audit").json())
    for secret_bit in ("000000", good, old, "123"):
        assert f'"{secret_bit}"' not in blob and f": {secret_bit}" not in blob                  # the code itself is never logged


# ------------------------------------------------------------------ (5) a code from another entry is recognised
def test_executor_and_manager_codes_are_named(xenv):
    app, c, secret, x = xenv
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    r = sens(c, 1, totp=x.code())                                                     # the EXECUTOR's current code typed into a web prompt
    d = r.json()["detail"]
    assert r.status_code == 403 and d["reason"] == "other_entry" and "Katix executor" in d["message"]
    assert any(e.get("reason") == "other_entry" and e.get("entry") == "Katix executor" for e in audit_details(c))
    # manager
    tmp = tempfile.mkdtemp(prefix="kmx"); key = b"z" * 32
    open(tmp + "/manager.key", "wb").write(base64.b64encode(key))
    m = M.Manager(tmp + "/state", key, "JBSWY3DPEHPK3PXP", work_root=tmp + "/work", start_workers=False)
    srv = M.make_server(m, tmp + "/manager.sock"); threading.Thread(target=srv.serve_forever, daemon=True).start()
    app.state.manager = ManagerClient(tmp + "/manager.sock", tmp + "/manager.key")
    try:
        r = sens(c, 2, totp=M.totp_at("JBSWY3DPEHPK3PXP", time.time()))
        assert r.json()["detail"]["reason"] == "other_entry" and "Katix manager" in r.json()["detail"]["message"]
        # the probe is not a guessing oracle: rate limited, does not consume, and never matches random codes
        hits = [m.op_totp_probe({"code": "%06d" % i}) for i in range(7)]
        assert sum(1 for h in hits if h.get("limited")) >= 2 and not any(h["match"] for h in hits)
        assert m.op_totp_probe({"code": "٠٠٠٠٠٠"}) == {"match": False, "limited": True}
    finally:
        srv.shutdown(); m.shutdown()


def test_services_survive_persian_digits(xenv):
    app, c, secret, x = xenv
    X_ = x.X
    code = x.code().translate(FA)
    assert x.ex._check_totp(code) is True                       # was: TypeError -> internal error
    assert x.ex._check_totp("١٢٣٤٥٦") is False and x.ex._check_totp("¹²³⁴⁵⁶") is False
    m = M.Manager(tempfile.mkdtemp(prefix="kmx") + "/s", b"z" * 32, "JBSWY3DPEHPK3PXP", start_workers=False)
    try:
        assert m.verify_totp(M.totp_at("JBSWY3DPEHPK3PXP", time.time()).translate(AR)) is True
        assert m.verify_totp("٠٠٠٠٠٠") is False
    finally:
        m.shutdown()
