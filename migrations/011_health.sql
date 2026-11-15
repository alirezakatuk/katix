CREATE TABLE health_logs (
  id INTEGER PRIMARY KEY,
  day TEXT NOT NULL,                  -- Tehran-local date (YYYY-MM-DD)
  kind TEXT NOT NULL CHECK (kind IN ('workout','meal','sleep','water','weight','mood')),
  value TEXT NOT NULL DEFAULT '{}',   -- JSON, shape depends on kind
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX idx_health_day ON health_logs(day, kind);
