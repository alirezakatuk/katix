ALTER TABLE messages ADD COLUMN tools TEXT;                       -- JSON list of tool chips shown under an assistant message
ALTER TABLE notes ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN position INTEGER NOT NULL DEFAULT 0;
