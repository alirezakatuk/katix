CREATE TABLE checks (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  kind TEXT NOT NULL,
  params TEXT NOT NULL DEFAULT '{}',
  interval_s INTEGER NOT NULL DEFAULT 60,
  failures_before_alert INTEGER NOT NULL DEFAULT 2,
  enabled INTEGER NOT NULL DEFAULT 1,
  silence_until TEXT,                 -- per-check maintenance (UTC ISO)
  consecutive_fail INTEGER NOT NULL DEFAULT 0,
  state TEXT NOT NULL DEFAULT 'unknown' CHECK (state IN ('ok','fail','unknown')),
  last_run TEXT,
  last_detail TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE check_results (
  id INTEGER PRIMARY KEY,
  check_id INTEGER NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  ok INTEGER,                         -- 1 ok, 0 fail, NULL unknown/suppressed
  detail TEXT NOT NULL DEFAULT '',
  ms INTEGER
);
CREATE INDEX idx_results_check_ts ON check_results(check_id, ts);
CREATE TABLE alerts (
  id INTEGER PRIMARY KEY,
  check_id INTEGER NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
  opened_at TEXT NOT NULL,
  resolved_at TEXT,
  last_notified_at TEXT,
  notify_count INTEGER NOT NULL DEFAULT 0,
  summary TEXT NOT NULL DEFAULT '',
  explanation TEXT
);
CREATE INDEX idx_alerts_open ON alerts(resolved_at);
CREATE TABLE maintenance_windows (
  id INTEGER PRIMARY KEY,
  starts_at TEXT NOT NULL,
  ends_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
CREATE TABLE events (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  type TEXT NOT NULL,
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_events_ts ON events(ts);
CREATE TABLE automations (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  event_type TEXT NOT NULL,
  cond_field TEXT,
  cond_op TEXT,
  cond_value TEXT,
  action TEXT NOT NULL CHECK (action IN ('notify','create_task','run_prompt','propose_action')),
  action_params TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE TABLE automation_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  automation_id INTEGER NOT NULL,
  event_id INTEGER,
  outcome TEXT NOT NULL,              -- done|skipped|rate_limited|error|dry_run
  detail TEXT NOT NULL DEFAULT ''
);
