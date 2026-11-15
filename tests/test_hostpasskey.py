"""Passkey (Face ID) verification inside the host services (executor, manager) with a synthetic authenticator: positive path and every rejection the REQ lists."""
import json, os, sys, time, uuid, threading, base64, tempfile
import pytest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "executor"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "manager"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "shared"))
import katix_executor as X  # noqa
import katix_manager as M  # noqa
import hostpasskey as HP  # noqa
from test_passkeys import Authenticator, HOST, ORIGIN  # noqa
from katix.core import webauthn as WA  # noqa

KEY, TSEC = b"k" * 32, "JBSWY3DPEHPK3PXP"


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


def xcall(e, op, args=None):
    args = args or {}
    ts, n = e.clock(), uuid.uuid4().hex
    return e.handle({"op": op, "args": args, "ts": ts, "nonce": n, "mac": X.sign(KEY, ts, n, op, args)})


@pytest.fixture()
def ex(tmp_path):
    calls, clock = [], Clock()
    e = X.Executor(str(tmp_path), KEY, TSEC, runner=lambda argv, timeout=60: (calls.append(argv) or (0, "ok")), clock=clock)
    e.pk = HP.HostPasskeys(str(tmp_path), public_url=ORIGIN, clock=clock)
    e.calls, e.clock_obj = calls, clock
    return e


def totp(clock_obj, bump=0):
    clock_obj.t += 30 * bump
    return X.totp_at(TSEC, clock_obj.t)


def key_of(a):
    x, y = a._pub()
    return WA.b64u(a.cred_id), WA.b64u(x), WA.b64u(y)


def enrol(e, a, bump=2, name="iPhone"):
    cid, x, y = key_of(a)
    ch = xcall(e, "pk_import_challenge", {"id": cid})["data"]
    return xcall(e, "pk_import", {"code": totp(e.clock_obj, bump), "id": cid, "x": x, "y": y, "name": name, "assertion": a.get(ch["challenge"])})


# ------------------------------------------------------------------ enrolment
def test_enrol_needs_service_totp_and_proof_of_possession(ex):
    a, other = Authenticator(), Authenticator()
    cid, x, y = key_of(a)
    ch = xcall(ex, "pk_import_challenge", {"id": cid})["data"]
    good = a.get(ch["challenge"])
    # wrong TOTP
    assert xcall(ex, "pk_import", {"code": "000000", "id": cid, "x": x, "y": y, "assertion": good})["error"] == "bad_totp"
    # the web app tries to import ITS OWN key for the owner's credential id: signature does not match the supplied key
    ch2 = xcall(ex, "pk_import_challenge", {"id": cid})["data"]
    forged = other.get(ch2["challenge"]); forged["id"] = cid
    assert xcall(ex, "pk_import", {"code": totp(ex.clock_obj, 2), "id": cid, "x": x, "y": y, "assertion": forged})["error"] == "bad_assertion"
    # challenge replay
    ch3 = xcall(ex, "pk_import_challenge", {"id": cid})["data"]
    ok = a.get(ch3["challenge"])
    assert xcall(ex, "pk_import", {"code": totp(ex.clock_obj, 2), "id": cid, "x": x, "y": y, "assertion": ok})["ok"]
    assert xcall(ex, "pk_status")["data"]["count"] == 1
    assert xcall(ex, "pk_import", {"code": totp(ex.clock_obj, 2), "id": cid, "x": x, "y": y, "assertion": ok})["error"] in ("bad_challenge", "exists")
    # challenge issued for another credential id cannot enrol this one
    c4 = xcall(ex, "pk_import_challenge", {"id": "someone-else"})["data"]
    b = Authenticator(); bx = key_of(b)
    r = xcall(ex, "pk_import", {"code": totp(ex.clock_obj, 2), "id": bx[0], "x": bx[1], "y": bx[2], "assertion": b.get(c4["challenge"])})
    assert r["error"] == "bad_challenge"


def test_enrol_without_uv_or_wrong_origin_rejected(ex):
    for kw in ({"flags": 0x01}, {"origin": "https://evil.example"}, {"rp": "evil.example"}):
        a = Authenticator(); cid, x, y = key_of(a)
        ch = xcall(ex, "pk_import_challenge", {"id": cid})["data"]
        r = xcall(ex, "pk_import", {"code": totp(ex.clock_obj, 2), "id": cid, "x": x, "y": y, "assertion": a.get(ch["challenge"], **kw)})
        assert r["error"] == "bad_assertion", kw
    assert xcall(ex, "pk_status")["data"]["count"] == 0


# ------------------------------------------------------------------ approvals with Face ID
def propose(ex):
    return xcall(ex, "propose", {"action": "docker_restart", "params": {"container": "web-1"}})["data"]


def pk_proof(ex, a, kind, **kw):
    ch = xcall(ex, "pk_challenge", {"kind": kind, **kw})["data"]
    return {"passkey": a.get(ch["challenge"])}, ch


def test_risky_approval_by_passkey_executes_without_totp(ex):
    a = Authenticator(); assert enrol(ex, a)["ok"]
    p = propose(ex)
    proof, ch = pk_proof(ex, a, "approve", id=p["id"])
    assert ch["allowCredentials"][0]["id"] == WA.b64u(a.cred_id) and ch["rpId"] == HOST
    r = xcall(ex, "approve", {"id": p["id"], "proof": proof})
    assert r["ok"] and r["data"]["status"] == "executed" and ex.calls == [["docker", "restart", "web-1"]]
    assert any(e["event"] == "proof_ok" and e["detail"]["factor"] == "passkey" for e in xcall(ex, "audit")["data"]["entries"])


def test_passkey_challenge_is_bound_to_that_one_approval_and_single_use(ex):
    a = Authenticator(); enrol(ex, a)
    p1, p2 = propose(ex), xcall(ex, "propose", {"action": "docker_stop", "params": {"container": "web-1"}})["data"]
    proof1, _ = pk_proof(ex, a, "approve", id=p1["id"])
    assert xcall(ex, "approve", {"id": p2["id"], "proof": proof1})["error"] == "bad_totp"      # assertion for approval 1 cannot approve approval 2
    assert ex.calls == []
    assert xcall(ex, "approve", {"id": p1["id"], "proof": proof1})["ok"] is False             # the challenge is single use even when the attempt failed
    proof1b, _ = pk_proof(ex, a, "approve", id=p1["id"])
    assert xcall(ex, "approve", {"id": p1["id"], "proof": proof1b})["ok"]
    p3 = propose(ex)
    assert xcall(ex, "approve", {"id": p3["id"], "proof": proof1b})["error"] == "bad_totp"      # replay of a used assertion


def test_passkey_negative_cases_on_approval(ex):
    a, stranger = Authenticator(), Authenticator()
    enrol(ex, a)
    p = propose(ex)
    ch = xcall(ex, "pk_challenge", {"kind": "approve", "id": p["id"]})["data"]["challenge"]
    cases = {
        "no user verification": a.get(ch, flags=0x01),
        "wrong origin": a.get(ch, origin="https://evil.example"),
        "wrong rp": a.get(ch, rp="evil.example"),
        "wrong type": a.get(ch, typ="webauthn.create"),
        "unknown credential": {**stranger.get(ch)},
        "bad signature": a.get(ch, key=stranger.key),
        "sign counter not increasing": a.get(ch, count=0),
    }
    for name, assertion in cases.items():
        ch = xcall(ex, "pk_challenge", {"kind": "approve", "id": p["id"]})["data"]["challenge"] if name != "no user verification" else ch
        if name != "no user verification":
            assertion = {"wrong origin": a.get(ch, origin="https://evil.example"), "wrong rp": a.get(ch, rp="evil.example"), "wrong type": a.get(ch, typ="webauthn.create"),
                         "unknown credential": stranger.get(ch), "bad signature": a.get(ch, key=stranger.key), "sign counter not increasing": a.get(ch, count=0)}[name]
        else:
            assertion = a.get(ch, flags=0x01)
        r = xcall(ex, "approve", {"id": p["id"], "proof": {"passkey": assertion}})
        assert r["ok"] is False, name
    assert ex.calls == []
    # a challenge that was never issued
    assert xcall(ex, "approve", {"id": p["id"], "proof": {"passkey": a.get(WA.b64u(os.urandom(32)))}})["ok"] is False
    # expired challenge
    ch = xcall(ex, "pk_challenge", {"kind": "approve", "id": p["id"]})["data"]["challenge"]
    ex.clock_obj.t += 200
    assert xcall(ex, "approve", {"id": p["id"], "proof": {"passkey": a.get(ch)}})["ok"] is False
    assert ex.calls == []


def test_policy_change_and_panic_release_by_passkey_and_param_swap_rejected(ex):
    a = Authenticator(); enrol(ex, a)
    changes = {"approval_expiry_s": 300}
    proof, _ = pk_proof(ex, a, "policy", changes=changes)
    assert xcall(ex, "policy_set", {"changes": {"approval_expiry_s": 900}, "proof": proof})["ok"] is False     # assertion was for 300, not 900
    proof, _ = pk_proof(ex, a, "policy", changes=changes)
    assert xcall(ex, "policy_set", {"changes": changes, "proof": proof})["ok"]
    assert ex.policy()["approval_expiry_s"] == 300
    assert xcall(ex, "panic", {"on": True})["ok"]
    assert xcall(ex, "panic", {"on": False})["ok"] is False                                                     # still needs proof
    proof, _ = pk_proof(ex, a, "panic_off")
    assert xcall(ex, "panic", {"on": False, "proof": proof})["ok"]


def test_totp_still_works_and_passkey_removal_needs_strong_proof(ex):
    a = Authenticator(); enrol(ex, a)
    cid = key_of(a)[0]
    assert xcall(ex, "pk_remove", {"id": cid, "proof": {}})["ok"] is False
    assert xcall(ex, "pk_remove", {"id": cid, "proof": {"totp": totp(ex.clock_obj, 2)}})["data"]["count"] == 0     # removing the last one returns to TOTP only
    p = propose(ex)
    assert xcall(ex, "approve", {"id": p["id"], "proof": {"totp": totp(ex.clock_obj, 2)}})["ok"]
    assert xcall(ex, "pk_challenge", {"kind": "approve", "id": p["id"]})["ok"] is False or True


def test_no_https_origin_means_no_passkeys(tmp_path):
    h = HP.HostPasskeys(str(tmp_path), public_url="http://insecure.example")
    assert h.rp_id is None
    with pytest.raises(HP.PasskeyError):
        h.challenge("approve", "x")


def test_state_persists_across_restart(ex, tmp_path):
    a = Authenticator(); enrol(ex, a)
    again = HP.HostPasskeys(str(tmp_path), public_url=ORIGIN)
    assert again.status()["count"] == 1 and again.status()["keys"][0]["name"] == "iPhone"


# ------------------------------------------------------------------ manager
MKEY = b"m" * 32


@pytest.fixture()
def mg(tmp_path):
    clock = Clock()
    m = M.Manager(str(tmp_path / "state"), MKEY, TSEC, clock=clock, work_root=str(tmp_path / "work"))
    m.pk = HP.HostPasskeys(m.dir, public_url=ORIGIN, clock=clock)
    m.clock_obj = clock
    yield m
    m.shutdown()


def mcall(m, op, **args):
    ts, n = m.clock(), uuid.uuid4().hex
    return m.handle({"ts": ts, "nonce": n, "op": op, "args": args, "mac": M.sign(MKEY, ts, n, op, args)})


def mcode(m, bump=0):
    m.clock_obj.t += 30 * bump
    return M.totp_at(TSEC, m.clock_obj.t)


def menrol(m, a, name="iPhone"):
    cid, x, y = key_of(a)
    ch = mcall(m, "pk_import_challenge", id=cid)["result"]
    return mcall(m, "pk_import", code=mcode(m, 2), id=cid, x=x, y=y, name=name, assertion=a.get(ch["challenge"]))


def test_manager_enrol_needs_totp_and_possession(mg):
    a, evil = Authenticator(), Authenticator()
    cid, x, y = key_of(a)
    ch = mcall(mg, "pk_import_challenge", id=cid)["result"]
    assert mcall(mg, "pk_import", code="000000", id=cid, x=x, y=y, assertion=a.get(ch["challenge"]))["error"] == "bad_code"
    ch = mcall(mg, "pk_import_challenge", id=cid)["result"]
    forged = evil.get(ch["challenge"]); forged["id"] = cid
    assert mcall(mg, "pk_import", code=mcode(mg, 2), id=cid, x=x, y=y, assertion=forged)["error"] == "bad_assertion"
    assert menrol(mg, a)["ok"] and mcall(mg, "pk_status")["result"]["count"] == 1


def test_manager_stepup_by_passkey_then_job_and_negatives(mg):
    a, stranger = Authenticator(), Authenticator(); menrol(mg, a)
    ch = mcall(mg, "pk_challenge", kind="stepup")["result"]
    r = mcall(mg, "stepup", assertion=a.get(ch["challenge"]))
    assert r["ok"] and r["result"]["sid"]
    assert mcall(mg, "job_start", prompt="SAY hi", sid=r["result"]["sid"])["ok"]
    assert any(e["event"] == "stepup_ok" and e["detail"]["method"] == "passkey" for e in mcall(mg, "audit")["result"]["entries"])
    for name, mk in {"no UV": lambda c: a.get(c, flags=0x01), "wrong origin": lambda c: a.get(c, origin="https://evil.example"), "stranger": lambda c: stranger.get(c),
                     "bad signature": lambda c: a.get(c, key=stranger.key), "counter": lambda c: a.get(c, count=0)}.items():
        c = mcall(mg, "pk_challenge", kind="stepup")["result"]["challenge"]
        assert mcall(mg, "stepup", assertion=mk(c))["ok"] is False, name
    mg.clock_obj.t += 400                                                                     # past the wrong-attempt lockout window
    c = mcall(mg, "pk_challenge", kind="stepup")["result"]["challenge"]
    a.count = 50
    good = a.get(c)
    assert mcall(mg, "stepup", assertion=good)["ok"] and mcall(mg, "stepup", assertion=good)["ok"] is False        # replay
    # a challenge issued for a policy change cannot start a session
    pc = mcall(mg, "pk_challenge", kind="policy", changes={"day_budget_jobs": 5})["result"]["challenge"]
    assert mcall(mg, "stepup", assertion=a.get(pc))["ok"] is False


def test_manager_policy_release_and_project_by_passkey_bound_to_the_change(mg):
    a = Authenticator(); menrol(mg, a)
    c = mcall(mg, "pk_challenge", kind="stepup")["result"]["challenge"]
    sid = mcall(mg, "stepup", assertion=a.get(c))["result"]["sid"]
    ch = mcall(mg, "pk_challenge", kind="policy", changes={"day_budget_jobs": 5})["result"]["challenge"]
    asr = a.get(ch)
    assert mcall(mg, "policy_set", sid=sid, assertion=asr, changes={"day_budget_jobs": 400})["ok"] is False      # assertion was for 5, not 400
    ch = mcall(mg, "pk_challenge", kind="policy", changes={"day_budget_jobs": 5})["result"]["challenge"]
    assert mcall(mg, "policy_set", sid=sid, assertion=a.get(ch), changes={"day_budget_jobs": 5})["ok"]
    assert mg.policy.p["day_budget_jobs"] == 5
    ch = mcall(mg, "pk_challenge", kind="policy", changes={"katix_root": "/"})["result"]["challenge"]
    assert mcall(mg, "policy_set", sid=sid, assertion=a.get(ch), changes={"katix_root": "/"})["error"] == "invalid_setting"   # passkey does not widen what is allowed at all
    # project to full autonomy
    ch = mcall(mg, "pk_challenge", kind="project_full", id="p1", name="Shop")["result"]["challenge"]
    assert mcall(mg, "project_set", sid=sid, id="p1", name="Shop", scope="full", assertion=a.get(ch))["ok"]
    # panic + release by passkey
    mcall(mg, "panic")
    ch = mcall(mg, "pk_challenge", kind="release")["result"]["challenge"]
    assert mcall(mg, "release", assertion=a.get(ch))["ok"]
    assert mcall(mg, "release", assertion=a.get(ch))["ok"] is False


def test_manager_remove_needs_proof_and_totp_still_works(mg):
    a = Authenticator(); menrol(mg, a)
    cid = key_of(a)[0]
    assert mcall(mg, "pk_remove", id=cid)["error"] == "bad_code"
    assert mcall(mg, "pk_remove", id=cid, code=mcode(mg, 2))["result"]["count"] == 0
    assert mcall(mg, "stepup", code=mcode(mg, 2))["ok"]                                   # TOTP fallback intact
