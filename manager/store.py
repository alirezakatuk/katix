"""Manager state: SQLite (jobs, events, approvals, projects, step-ups) + a hash-chained audit log. stdlib only (host Python 3.10)."""
import hashlib
import json
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY, title TEXT NOT NULL, prompt TEXT NOT NULL, project TEXT NOT NULL DEFAULT '', kind TEXT NOT NULL DEFAULT 'task',
  role TEXT NOT NULL DEFAULT 'manager', parent_id TEXT, status TEXT NOT NULL, created_at REAL NOT NULL, started_at REAL, finished_at REAL,
  session_id TEXT, workspace TEXT NOT NULL DEFAULT '', report TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '', usage TEXT NOT NULL DEFAULT '{}',
  requested_by TEXT NOT NULL DEFAULT '', stepup TEXT NOT NULL DEFAULT '', paused INTEGER NOT NULL DEFAULT 0, resume_at REAL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, job_id TEXT NOT NULL, ts REAL NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS idx_events_job ON events(job_id, id);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL, kind TEXT NOT NULL, tool TEXT NOT NULL, target TEXT NOT NULL DEFAULT '', plan TEXT NOT NULL, diff TEXT NOT NULL DEFAULT '',
  risk TEXT NOT NULL DEFAULT '', rollback TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending', created REAL NOT NULL, decided REAL, decided_by TEXT, backup TEXT NOT NULL DEFAULT '', result TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, goal TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'active', last_report TEXT NOT NULL DEFAULT '', next_step TEXT NOT NULL DEFAULT '',
  schedule TEXT NOT NULL DEFAULT '', standing_prompt TEXT NOT NULL DEFAULT '', scope TEXT NOT NULL DEFAULT 'propose', enabled INTEGER NOT NULL DEFAULT 1, last_run TEXT NOT NULL DEFAULT '', created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS stepups (sid TEXT PRIMARY KEY, method TEXT NOT NULL, ts REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS used_steps (step INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, ts REAL NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL, prev TEXT NOT NULL, hash TEXT NOT NULL);
"""


class Store:
    def __init__(self, path, clock=time.time):
        self.clock = clock
        self.con = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.executescript(SCHEMA)
        try:
            self.con.execute("ALTER TABLE approvals ADD COLUMN plan_hash TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        self.lock = threading.RLock()

    def q(self, sql, params=()):
        with self.lock:
            cur = self.con.execute(sql, params)
            return cur.fetchall() if cur.description else cur

    def one(self, sql, params=()):
        r = self.q(sql, params)
        return r[0] if r else None

    # ---- audit (hash chain)
    def audit(self, event, **detail):
        with self.lock:
            last = self.con.execute("SELECT hash FROM audit ORDER BY id DESC LIMIT 1").fetchone()
            prev = last[0] if last else "0" * 64
            ts = round(self.clock(), 3)
            d = json.dumps(detail, sort_keys=True, ensure_ascii=False)
            h = hashlib.sha256(f"{prev}|{ts}|{event}|{d}".encode()).hexdigest()
            self.con.execute("INSERT INTO audit(ts,event,detail,prev,hash) VALUES (?,?,?,?,?)", (ts, event, d, prev, h))

    def audit_tail(self, n=100):
        rows = self.q("SELECT * FROM audit ORDER BY id")
        prev, ok = "0" * 64, True
        for r in rows:
            h = hashlib.sha256(f"{prev}|{r['ts']}|{r['event']}|{r['detail']}".encode()).hexdigest()
            if r["prev"] != prev or r["hash"] != h:
                ok = False
            prev = r["hash"]
        return {"chain_ok": ok, "entries": [dict(r) | {"detail": json.loads(r["detail"])} for r in rows[-n:]]}

    # ---- events
    def event(self, job_id, kind, **data):
        return self.q("INSERT INTO events(job_id,ts,kind,data) VALUES (?,?,?,?)", (job_id, self.clock(), kind, json.dumps(data, ensure_ascii=False))).lastrowid

    def events(self, job_id, after=0, limit=200):
        return [dict(r) | {"data": json.loads(r["data"])} for r in self.q("SELECT * FROM events WHERE job_id=? AND id>? ORDER BY id LIMIT ?", (job_id, after, limit))]

    def kv_get(self, k, default=None):
        r = self.one("SELECT value FROM kv WHERE key=?", (k,))
        return json.loads(r[0]) if r else default

    def kv_set(self, k, v):
        self.q("INSERT INTO kv(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))
