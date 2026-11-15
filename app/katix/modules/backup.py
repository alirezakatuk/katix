"""Backups of Katix's own data: consistent SQLite snapshots (online backup API), gzip, verified, with retention.
Secrets inside the snapshot are Fernet-encrypted; the key file (.secret.key) must be kept WITH the backup (see RUNBOOK)."""
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone

from ..core import db as dbm
from ..core import settings as ST

NAME = re.compile(r"^katix-\d{8}-\d{6}\.db\.gz$")
KEY_TABLES = ["owner", "tasks", "notes", "goals", "messages", "settings", "audit_log", "approvals", "reports"]


class BackupError(Exception):
    pass


def backup_dir(cfg):
    d = os.path.join(cfg.data_dir, "backups")
    os.makedirs(d, exist_ok=True)
    return d


def _inspect(db_path):
    """Open a snapshot read-only and report integrity facts."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        rows = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in KEY_TABLES if t in tables}
        applied = {r[0] for r in con.execute("SELECT name FROM schema_version")} if "schema_version" in tables else set()
        chain = dbm.verify_audit_chain(con) if "audit_log" in tables else True
        return {"integrity_ok": ok, "rows": rows, "migrations": len(applied), "audit_chain_ok": chain}
    finally:
        con.close()


def create(app, now=None):
    cfg, con = app.state.cfg, app.state.db
    now = now or datetime.now(timezone.utc)
    name = now.strftime("katix-%Y%m%d-%H%M%S.db.gz")
    d = backup_dir(cfg)
    with tempfile.TemporaryDirectory(dir=d) as tmp:
        snap = os.path.join(tmp, "snap.db")
        dst = sqlite3.connect(snap)
        try:
            con.backup(dst)            # consistent even while the app is writing
        finally:
            dst.close()
        info = _inspect(snap)
        if not info["integrity_ok"]:
            raise BackupError("snapshot failed integrity check")
        with open(snap, "rb") as f, gzip.open(os.path.join(d, name), "wb", compresslevel=6) as g:
            shutil.copyfileobj(f, g)
    sha = hashlib.sha256(open(os.path.join(d, name), "rb").read()).hexdigest()
    meta = {**info, "name": name, "sha256": sha, "bytes": os.path.getsize(os.path.join(d, name)), "created": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    json.dump(meta, open(os.path.join(d, name + ".json"), "w"))
    prune(app)
    dbm.audit(con, "system", "backup_created", {"name": name})
    return meta


def prune(app):
    keep = ST.current().get("data.backup_keep")
    d = backup_dir(app.state.cfg)
    names = sorted(n for n in os.listdir(d) if NAME.match(n))
    for n in names[:-keep] if keep else []:
        for f in (n, n + ".json"):
            try:
                os.remove(os.path.join(d, f))
            except OSError:
                pass


def listing(app):
    d = backup_dir(app.state.cfg)
    out = []
    for n in sorted((n for n in os.listdir(d) if NAME.match(n)), reverse=True):
        try:
            out.append(json.load(open(os.path.join(d, n + ".json"))))
        except (OSError, ValueError):
            out.append({"name": n, "bytes": os.path.getsize(os.path.join(d, n))})
    return out


def path_of(app, name):
    if not NAME.match(name or ""):
        raise BackupError("bad name")
    p = os.path.join(backup_dir(app.state.cfg), name)
    if not os.path.isfile(p):
        raise BackupError("not found")
    return p


def verify(app, name):
    """Restore test: decompress to a temp file, integrity check, schema and audit-chain check. Does not touch live data."""
    p = path_of(app, name)
    meta_p = p + ".json"
    with tempfile.TemporaryDirectory(dir=backup_dir(app.state.cfg)) as tmp:
        snap = os.path.join(tmp, "restore-test.db")
        with gzip.open(p, "rb") as g, open(snap, "wb") as f:
            shutil.copyfileobj(g, f)
        info = _inspect(snap)
    sha_ok = None
    if os.path.exists(meta_p):
        sha_ok = hashlib.sha256(open(p, "rb").read()).hexdigest() == json.load(open(meta_p)).get("sha256")
    return {**info, "sha_ok": sha_ok, "restorable": info["integrity_ok"] and info["audit_chain_ok"] and sha_ok is not False and info["rows"].get("owner", 0) >= 0}


def restore_file(archive, db_path):
    """OFFLINE restore (CLI, app stopped): keeps the previous DB as <db>.pre-restore."""
    with tempfile.TemporaryDirectory(dir=os.path.dirname(db_path)) as tmp:
        snap = os.path.join(tmp, "snap.db")
        with gzip.open(archive, "rb") as g, open(snap, "wb") as f:
            shutil.copyfileobj(g, f)
        info = _inspect(snap)
        if not info["integrity_ok"]:
            raise BackupError("archive is corrupt")
        if os.path.exists(db_path):
            shutil.copy2(db_path, db_path + ".pre-restore")
        for ext in ("-wal", "-shm"):
            try:
                os.remove(db_path + ext)
            except OSError:
                pass
        shutil.copy2(snap, db_path)
    return info


async def backup_job(app, now=None):
    S = ST.current()
    if not S.get("data.backup_enabled"):
        return None
    from ..core.jalali import tz
    now = now or datetime.now(timezone.utc)
    t = now.astimezone(tz())
    h, m = map(int, S.get("data.backup_time").split(":"))
    if (t.hour, t.minute) < (h, m) or (t.hour - h) >= 6:
        return None
    today = t.strftime("%Y%m%d")
    if any(n.startswith("katix-" + today) for n in os.listdir(backup_dir(app.state.cfg)) if NAME.match(n)):
        return None
    return create(app, now)


# ---- data controls
WIPE = {"tasks": ["tasks"], "notes": ["notes"], "goals": ["goals"], "reminders": ["reminders"], "reports": ["reports"],
        "chat": ["messages", "conversations"], "memories": ["memories"], "health": ["health_logs"],
        "news": ["news_items", "news_digests", "news_sources"], "monitoring": ["check_results", "alerts", "checks", "maintenance_windows"],
        "content": ["content_log", "content_drafts"], "events": ["events", "automation_log"], "notifications": ["notifications"]}


def wipe(con, module):
    if module not in WIPE:
        raise BackupError("unknown module")
    n = 0
    for t in WIPE[module]:
        n += con.execute(f"DELETE FROM {t}").rowcount        # table names come from the fixed WIPE map above, never from input
    return n


def retention_job(con):
    S = ST.current()
    from datetime import timedelta
    from ..core.jalali import fmt_utc
    for key, table, col in (("data.chat_retention_days", "conversations", "updated_at"), ("data.report_retention_days", "reports", "created_at"),
                            ("data.health_retention_days", "health_logs", "created_at")):
        days = S.get(key)
        if days:
            con.execute(f"DELETE FROM {table} WHERE {col}<?", (fmt_utc(datetime.now(timezone.utc) - timedelta(days=days)),))


def storage(app):
    import shutil as sh
    cfg, con = app.state.cfg, app.state.db
    d = backup_dir(cfg)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '%_fts%'")]
    models = os.environ.get("KATIX_MODELS_DIR", "/data/models")

    def size(p):
        t = 0
        for root, _, fs in os.walk(p):
            for f in fs:
                try:
                    t += os.path.getsize(os.path.join(root, f))
                except OSError:
                    pass
        return t
    du = sh.disk_usage(cfg.data_dir)
    return {"db_bytes": os.path.getsize(cfg.db_path), "backups_bytes": size(d), "models_bytes": size(models) if os.path.isdir(models) else 0,
            "data_free_bytes": du.free, "data_total_bytes": du.total,
            "rows": {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sorted(tables)}}
