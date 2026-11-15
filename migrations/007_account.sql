CREATE TABLE recovery_codes (
  id INTEGER PRIMARY KEY,
  code_hash TEXT NOT NULL UNIQUE,
  used_at TEXT
);
