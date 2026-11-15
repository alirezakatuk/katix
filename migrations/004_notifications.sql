CREATE TABLE notifications (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  kind TEXT NOT NULL,          -- reminder|report|alert|approval|info
  text TEXT NOT NULL,
  read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_notifications_ts ON notifications(ts);
