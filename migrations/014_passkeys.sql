CREATE TABLE passkeys (
  id INTEGER PRIMARY KEY,
  cred_id TEXT NOT NULL UNIQUE,
  pub_x TEXT NOT NULL,
  pub_y TEXT NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  last_used TEXT
);
CREATE TABLE webauthn_challenges (
  challenge TEXT PRIMARY KEY,
  purpose TEXT NOT NULL,
  session_id INTEGER,
  ts REAL NOT NULL
);
ALTER TABLE sessions ADD COLUMN locked INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sessions ADD COLUMN last_active REAL;
