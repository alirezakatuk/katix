import asyncio, gzip, json, os, shutil, sqlite3
from datetime import datetime, timedelta, timezone
import pytest
from conftest import authed, env, login, fresh_totp, xenv  # noqa
from katix.modules import backup as BK, productivity as P
from katix.core import db as dbm


def T(h, m=0, day=10):
    from katix.core.jalali import tz
    return datetime(2026, 11, day, h, m, tzinfo=tz()).astimezone(timezone.utc)


def test_backup_create_verify_and_secrets_stay_encrypted(env):
    app, c = authed(env)
    app.state.settings.apply({"brain.claude_token": "sk-backup-secret-token-1234"}, totp_ok=True)
    P.add_task(app.state.db, "کار مهم"); P.add_note(app.state.db, "یادداشت مهم")
    meta = c.post("/api/system/backups").json()
    assert meta["integrity_ok"] and meta["audit_chain_ok"] and meta["rows"]["tasks"] == 1 and meta["rows"]["notes"] == 1
    v = c.post(f"/api/system/backups/{meta['name']}/verify").json()
    assert v["restorable"] is True and v["sha_ok"] is True
    raw = gzip.open(BK.path_of(app, meta["name"]), "rb").read()
    assert b"sk-backup-secret-token-1234" not in raw and b"enc:" in raw                      # secret is only present encrypted
    assert [b["name"] for b in c.get("/api/system/backups").json()] == [meta["name"]]


def test_name_traversal_and_unknown_names_rejected(env):
    app, c = authed(env)
    for bad in ("../../etc/passwd", "katix-1.db.gz", "..%2f..%2fkatix.db", "katix-20260101-000000.db.gz/../x"):
        assert c.post(f"/api/system/backups/{bad}/verify").status_code in (404, 405, 422), bad
    assert c.post("/api/system/backups/katix-20260101-000000.db.gz/verify").status_code == 404


def test_download_needs_totp_and_is_audited(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    name = c.post("/api/system/backups").json()["name"]
    assert c.post(f"/api/system/backups/{name}/download", json={}).status_code == 403
    r = c.post(f"/api/system/backups/{name}/download", json={"totp": fresh_totp(secret)})
    assert r.status_code == 200 and r.content[:2] == b"\x1f\x8b"
    assert any(e["event"] == "backup_downloaded" for e in c.get("/api/security/audit").json()["entries"])


def test_retention_keeps_only_n(env):
    app, c = authed(env)
    app.state.settings.apply({"data.backup_keep": 3})
    base = datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc)
    for i in range(6):
        BK.create(app, base + timedelta(days=i))
    assert len(BK.listing(app)) == 3 and BK.listing(app)[0]["name"].startswith("katix-20261106")
    assert len([n for n in os.listdir(BK.backup_dir(app.state.cfg)) if n.endswith(".json")]) == 3


def test_scheduled_backup_once_per_day_at_time_and_during_panic(env):
    app, c = authed(env)
    app.state.settings.apply({"data.backup_time": "03:30", "system.panic": True})            # panic must not stop local backups
    assert asyncio.run(BK.backup_job(app, T(3, 0))) is None                                  # before the time
    assert asyncio.run(BK.backup_job(app, T(3, 31)))["name"]
    assert asyncio.run(BK.backup_job(app, T(4, 0))) is None                                  # already done today
    assert asyncio.run(BK.backup_job(app, T(14, 0, day=11))) is None                         # too late in the day: skip, next night
    app.state.settings.apply({"data.backup_enabled": False})
    assert asyncio.run(BK.backup_job(app, T(3, 40, day=12))) is None


def test_restore_roundtrip_offline(env, tmp_path):
    app, c = authed(env)
    P.add_task(app.state.db, "قبل از پشتیبان")
    meta = BK.create(app)
    P.add_task(app.state.db, "بعد از پشتیبان")
    assert len(c.get("/api/tasks").json()) == 2
    target = str(tmp_path / "restored.db")
    app.state.db.execute("PRAGMA wal_checkpoint(FULL)")
    shutil.copy(app.state.cfg.db_path, target)                                               # pretend this is the live DB of a stopped app
    info = BK.restore_file(BK.path_of(app, meta["name"]), target)
    assert info["integrity_ok"] and os.path.exists(target + ".pre-restore")
    con = sqlite3.connect(target)
    assert [r[0] for r in con.execute("SELECT title FROM tasks")] == ["قبل از پشتیبان"]
    con2 = sqlite3.connect(target + ".pre-restore")
    assert con2.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 2                      # the previous state is kept


def test_corrupt_archive_refused_and_not_applied(env, tmp_path):
    app, c = authed(env)
    bad = tmp_path / "bad.db.gz"
    with gzip.open(bad, "wb") as g:
        g.write(b"this is not a sqlite database" * 100)
    live = tmp_path / "live.db"
    shutil.copy(app.state.cfg.db_path, live)
    before = live.read_bytes()
    with pytest.raises(Exception):
        BK.restore_file(str(bad), str(live))
    assert live.read_bytes() == before


def test_verify_flags_tampered_audit_chain_and_checksum(env):
    app, c = authed(env)
    app.state.db.execute("UPDATE audit_log SET event='tampered' WHERE id=(SELECT MIN(id) FROM audit_log)") if app.state.db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] else None
    dbm.audit(app.state.db, "x", "a", {}); dbm.audit(app.state.db, "x", "b", {})
    app.state.db.execute("UPDATE audit_log SET event='tampered' WHERE id=1")
    meta = BK.create(app)
    v = BK.verify(app, meta["name"])
    assert v["audit_chain_ok"] is False and v["restorable"] is False
    app.state.db.execute("UPDATE audit_log SET event='x'")   # irrelevant: now corrupt the file itself
    p = BK.path_of(app, meta["name"])
    open(p, "ab").write(b"junk")
    with pytest.raises(Exception):
        BK.verify(app, meta["name"])                          # gzip trailer garbage or checksum mismatch


def test_storage_and_wipe_need_confirmation_and_totp(env):
    app, c, secret = env
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    P.add_task(app.state.db, "x"); P.add_note(app.state.db, "y")
    st = c.get("/api/system/storage").json()
    assert st["rows"]["tasks"] == 1 and st["db_bytes"] > 0 and st["data_free_bytes"] > 0
    assert c.post("/api/system/wipe", json={"module": "tasks"}).status_code == 422                          # no confirmation
    assert c.post("/api/system/wipe", json={"module": "tasks", "confirm": "delete"}).status_code == 403    # no TOTP
    assert c.post("/api/system/wipe", json={"module": "bogus", "confirm": "delete", "totp": fresh_totp(secret)}).status_code == 422
    r = c.post("/api/system/wipe", json={"module": "tasks", "confirm": "delete", "totp": fresh_totp(secret)})
    assert r.status_code == 200 and r.json()["deleted_rows"] == 1
    assert c.get("/api/tasks").json() == [] and len(c.get("/api/notes").json()) == 1                         # only that module
    assert any(e["event"] == "data_wiped" for e in c.get("/api/security/audit").json()["entries"])


def test_every_wipe_target_is_a_real_table(env):
    app, c = authed(env)
    tables = {r[0] for r in app.state.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for mod, ts in BK.WIPE.items():
        assert set(ts) <= tables, mod
        BK.wipe(app.state.db, mod)                            # executes without FK or syntax errors on an empty-ish DB


def test_retention_job_deletes_old_chat_reports_health(env):
    app, c = authed(env)
    con = app.state.db
    old = (datetime.now(timezone.utc) - timedelta(days=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES ('old','web',?,?)", (old, old))
    con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES ('new','web',?,?)", (dbm.utcnow(), dbm.utcnow()))
    BK.retention_job(con)
    assert con.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 2           # 0 = keep forever
    app.state.settings.apply({"data.chat_retention_days": 30})
    BK.retention_job(con)
    assert [r[0] for r in con.execute("SELECT title FROM conversations")] == ["new"]


def test_system_status_and_logs(env):
    app, c = authed(env)
    st = c.get("/api/system/status").json()
    assert st["version"] and st["audit_chain_ok"] is True and st["executor"]["configured"] is False and "jobs" in st and st["db_bytes"] > 0
    import logging
    logging.getLogger("katix.test").warning("hello-from-test")
    assert any("hello-from-test" in l["msg"] for l in c.get("/api/system/logs").json())
    assert any(j["name"] == "backup" for j in st["jobs"])


def test_restart_is_only_an_approval_request(xenv):
    app, c, secret, x = xenv
    c.headers.update({"X-CSRF": login(c, secret).json()["csrf"]})
    r = c.post("/api/system/restart").json()
    assert r["status"] == "pending" and r["preview"].startswith("docker restart") and x.calls == []
    assert c.post(f"/api/approvals/{r['id']}/approve", json={}).json()["status"] == "executed" and x.calls[-1][:2] == ["docker", "restart"]


def test_backup_endpoints_require_login(env):
    app, c, secret = env
    assert c.get("/api/system/backups").status_code == 401 and c.post("/api/system/backups").status_code in (401, 403)
    assert c.get("/api/system/status").status_code == 401
