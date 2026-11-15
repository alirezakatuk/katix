CREATE TABLE push_subscriptions (
  id INTEGER PRIMARY KEY,
  endpoint TEXT NOT NULL UNIQUE,
  p256dh TEXT NOT NULL,
  auth TEXT NOT NULL,
  name TEXT NOT NULL DEFAULT '',
  ua TEXT NOT NULL DEFAULT '',
  platform TEXT NOT NULL DEFAULT '',
  token_hash TEXT NOT NULL,           -- sha256 of the device token the service worker uses to re-subscribe
  created_at TEXT NOT NULL,
  last_seen TEXT,
  last_ok TEXT,
  fail_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE push_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  sub_id INTEGER,
  notif_id INTEGER,
  kind TEXT NOT NULL DEFAULT '',
  tag TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK (status IN ('sent','accepted','failed','gone','clicked','dismissed')),
  http_status INTEGER,
  detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX idx_push_log_ts ON push_log(ts);
CREATE TABLE escalations (
  id INTEGER PRIMARY KEY,
  notification_id INTEGER NOT NULL,
  channel TEXT NOT NULL,
  due_at TEXT NOT NULL,
  done INTEGER NOT NULL DEFAULT 0,
  text TEXT NOT NULL DEFAULT ''
);
CREATE TABLE push_queue (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  link TEXT NOT NULL DEFAULT ''
);
ALTER TABLE notifications ADD COLUMN link TEXT;
ALTER TABLE notifications ADD COLUMN tag TEXT;
ALTER TABLE notifications ADD COLUMN title TEXT;
CREATE TABLE client_ops (client_id TEXT PRIMARY KEY, ts TEXT NOT NULL);   -- idempotency keys for the offline queue
