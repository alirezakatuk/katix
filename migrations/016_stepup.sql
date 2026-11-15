-- REQ-005: per-session step-up window (a passkey or TOTP proof is valid for a short time) and which factor opened the session
ALTER TABLE sessions ADD COLUMN stepup_until REAL;
ALTER TABLE sessions ADD COLUMN factor TEXT;
