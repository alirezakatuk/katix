-- First-run owner onboarding: single-use, short-lived setup tokens (only the hash is stored)
CREATE TABLE setup_tokens (
  token_hash TEXT PRIMARY KEY,
  created_at REAL NOT NULL,
  expires_at REAL NOT NULL,
  used_at REAL,
  pending_secret TEXT          -- TOTP secret generated when the link is opened; becomes owner.totp_secret on finish
);
