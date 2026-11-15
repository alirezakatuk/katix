-- REQ-006: bilingual UI. A fresh install defaults to English; an install that already has an owner keeps Persian (nothing changes in production).
INSERT OR IGNORE INTO settings(key,value) SELECT 'ui.language', '"fa"' WHERE EXISTS (SELECT 1 FROM owner);
