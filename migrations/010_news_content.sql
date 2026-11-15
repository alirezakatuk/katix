CREATE TABLE news_sources (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('rss','telegram')),
  url TEXT NOT NULL UNIQUE,
  title TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  category TEXT NOT NULL DEFAULT '',
  priority INTEGER NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),
  include_kw TEXT NOT NULL DEFAULT '',
  mute_kw TEXT NOT NULL DEFAULT '',
  enabled INTEGER NOT NULL DEFAULT 1,
  last_fetch TEXT,
  last_error TEXT,
  error_count INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE news_items (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES news_sources(id) ON DELETE CASCADE,
  guid TEXT NOT NULL UNIQUE,
  url TEXT NOT NULL DEFAULT '',
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL DEFAULT '',
  published TEXT,
  fetched_at TEXT NOT NULL
);
CREATE INDEX idx_news_items_fetched ON news_items(fetched_at);
CREATE TABLE news_digests (
  id INTEGER PRIMARY KEY,
  period_key TEXT NOT NULL UNIQUE,
  body TEXT NOT NULL,
  item_count INTEGER NOT NULL DEFAULT 0,
  source TEXT NOT NULL DEFAULT 'model',
  created_at TEXT NOT NULL
);
CREATE TABLE content_channels (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN ('telegram','instagram')),
  handle TEXT NOT NULL,
  title TEXT NOT NULL DEFAULT '',
  mine INTEGER NOT NULL DEFAULT 1,
  enabled INTEGER NOT NULL DEFAULT 1,
  UNIQUE (kind, handle)
);
CREATE TABLE content_drafts (
  id INTEGER PRIMARY KEY,
  channel_id INTEGER NOT NULL REFERENCES content_channels(id) ON DELETE CASCADE,
  body TEXT NOT NULL,
  topic TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','published','failed','rejected')),
  scheduled_for TEXT,                 -- UTC ISO; NULL = as soon as allowed after approval
  approved_at TEXT,
  approved_hash TEXT,                 -- sha256 of the body the owner approved; publishing refuses any other body
  published_at TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE content_log (
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  draft_id INTEGER NOT NULL,
  event TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
