CREATE TABLE approvals (          -- app-side mirror; the executor is the source of truth
  id TEXT PRIMARY KEY,            -- executor approval id
  action TEXT NOT NULL,
  params TEXT NOT NULL,
  risk TEXT NOT NULL,
  status TEXT NOT NULL,
  hash TEXT NOT NULL,
  preview TEXT NOT NULL,
  reason TEXT NOT NULL DEFAULT '',
  requested_by TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  expires_at TEXT,
  decided_via TEXT,
  result TEXT
);
