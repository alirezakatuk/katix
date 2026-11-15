-- REQ-001: settings system. `settings` (key,value) already exists; secrets are stored as 'enc:<fernet>'.
CREATE TABLE settings_history (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  key TEXT NOT NULL,
  old_value TEXT,              -- NULL = was default; secrets are never stored here ('(secret)')
  new_value TEXT,
  actor TEXT NOT NULL,         -- owner|import|revert|wizard|model-proposal
  reverted INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_settings_history_key ON settings_history(key, id);
CREATE TABLE setting_proposals (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  key TEXT NOT NULL,
  value TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected'))
);
CREATE TABLE memories (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'owner' CHECK (source IN ('owner','katix')),
  pinned INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE scheduled_prompts (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  prompt TEXT NOT NULL,
  weekday INTEGER,             -- 0=Saturday..6=Friday (Iranian week); NULL = every day
  at_time TEXT NOT NULL,       -- HH:MM Tehran
  enabled INTEGER NOT NULL DEFAULT 1,
  last_run_key TEXT
);
CREATE TABLE kv_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT INTO kv_state SELECT key, value FROM settings WHERE key = 'tg_offset';
DELETE FROM settings WHERE key = 'tg_offset';
UPDATE settings SET key='brain.hourly_limit' WHERE key='brain_hourly_limit';
UPDATE settings SET key='brain.daily_limit' WHERE key='brain_daily_limit';
UPDATE settings SET key='reports.morning_time' WHERE key='report_time_morning';
UPDATE settings SET key='reports.night_time' WHERE key='report_time_night';
UPDATE settings SET key='reports.weekly_time' WHERE key='report_time_weekly';
