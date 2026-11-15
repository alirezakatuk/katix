CREATE TABLE reports (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('morning','night','weekly')),
  period_key TEXT NOT NULL,          -- Tehran date (Saturday for weekly)
  body TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'model' CHECK (source IN ('model','fallback')),
  created_at TEXT NOT NULL,
  delivered INTEGER NOT NULL DEFAULT 0,
  UNIQUE (kind, period_key)
);
