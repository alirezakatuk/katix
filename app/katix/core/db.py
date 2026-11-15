import glob
import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

_lock = threading.Lock()


def utcnow() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class _Result:
    """Rows are fetched while the connection lock is held, so a result can be used freely from any thread afterwards."""

    def __init__(self, rows, lastrowid, rowcount):
        self._rows, self._i, self.lastrowid, self.rowcount = rows, 0, lastrowid, rowcount

    def fetchone(self):
        if self._i < len(self._rows):
            self._i += 1
            return self._rows[self._i - 1]
        return None

    def fetchall(self):
        r, self._i = self._rows[self._i:], len(self._rows)
        return r

    def __iter__(self):
        return iter(self.fetchall())


class Conn:
    """Thread-safe wrapper around ONE sqlite3 connection. FastAPI runs sync handlers in a thread pool; sqlite3 connections are not
    safe for concurrent use ("bad parameter or other API misuse"), so every statement runs under a re-entrant lock."""

    def __init__(self, raw):
        self.raw, self.lock = raw, threading.RLock()

    def execute(self, sql, params=()):
        with self.lock:
            cur = self.raw.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
            return _Result(rows, cur.lastrowid, cur.rowcount)

    def executemany(self, sql, seq):
        with self.lock:
            self.raw.executemany(sql, seq)

    def executescript(self, sql):
        with self.lock:
            return self.raw.executescript(sql)

    def backup(self, target):
        with self.lock:
            return self.raw.backup(target)

    def close(self):
        with self.lock:
            self.raw.close()

    @property
    def row_factory(self):
        return self.raw.row_factory


def connect(path: str) -> Conn:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    raw = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA journal_mode=WAL")
    raw.execute("PRAGMA foreign_keys=ON")
    return Conn(raw)


def migrate(con, migrations_dir: str) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS schema_version (name TEXT PRIMARY KEY)")
    done = {r[0] for r in con.execute("SELECT name FROM schema_version")}
    for f in sorted(glob.glob(os.path.join(migrations_dir, "*.sql"))):
        name = os.path.basename(f)
        if name in done:
            continue
        with open(f, encoding="utf-8") as fh:
            sql = fh.read()
        con.executescript("BEGIN;\n" + sql + "\nINSERT INTO schema_version(name) VALUES ('%s');\nCOMMIT;" % name)


def audit(con, actor: str, event: str, detail: dict | None = None) -> None:
    """Append-only, hash-chained audit entry."""
    detail_s = json.dumps(detail or {}, sort_keys=True, ensure_ascii=False)
    with _lock:
        row = con.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev = row[0] if row else "0" * 64
        ts = utcnow()
        h = hashlib.sha256(f"{prev}|{ts}|{actor}|{event}|{detail_s}".encode()).hexdigest()
        con.execute(
            "INSERT INTO audit_log(ts,actor,event,detail,prev_hash,hash) VALUES (?,?,?,?,?,?)",
            (ts, actor, event, detail_s, prev, h),
        )


def verify_audit_chain(con) -> bool:
    prev = "0" * 64
    for r in con.execute("SELECT * FROM audit_log ORDER BY id"):
        h = hashlib.sha256(f"{prev}|{r['ts']}|{r['actor']}|{r['event']}|{r['detail']}".encode()).hexdigest()
        if r["prev_hash"] != prev or r["hash"] != h:
            return False
        prev = h
    return True
