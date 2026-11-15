CREATE TABLE goals (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  description TEXT NOT NULL DEFAULT '',
  target_date TEXT,                -- YYYY-MM-DD (Gregorian, displayed Jalali)
  status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','done','dropped')),
  progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  created_at TEXT NOT NULL
);
CREATE TABLE tasks (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL,
  notes TEXT NOT NULL DEFAULT '',
  due_at TEXT,                     -- UTC ISO
  priority INTEGER NOT NULL DEFAULT 2 CHECK (priority BETWEEN 1 AND 3),   -- 1 high
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','done','dropped')),
  goal_id INTEGER REFERENCES goals(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  done_at TEXT
);
CREATE INDEX idx_tasks_status_due ON tasks(status, due_at);
CREATE TABLE notes (
  id INTEGER PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  body TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, tags, content='notes', content_rowid='id', tokenize='unicode61');
CREATE TRIGGER notes_ai AFTER INSERT ON notes BEGIN
  INSERT INTO notes_fts(rowid,title,body,tags) VALUES (new.id,new.title,new.body,new.tags);
END;
CREATE TRIGGER notes_ad AFTER DELETE ON notes BEGIN
  INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES ('delete',old.id,old.title,old.body,old.tags);
END;
CREATE TRIGGER notes_au AFTER UPDATE ON notes BEGIN
  INSERT INTO notes_fts(notes_fts,rowid,title,body,tags) VALUES ('delete',old.id,old.title,old.body,old.tags);
  INSERT INTO notes_fts(rowid,title,body,tags) VALUES (new.id,new.title,new.body,new.tags);
END;
CREATE TABLE reminders (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  fire_at TEXT NOT NULL,           -- UTC ISO
  repeat TEXT NOT NULL DEFAULT '' CHECK (repeat IN ('','daily','weekly')),
  sent_at TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX idx_reminders_fire ON reminders(sent_at, fire_at);
