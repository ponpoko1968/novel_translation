CREATE TABLE task_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_order INTEGER not null,
  task_id  TEXT NOT NULL,     -- UUID
  nickname TEXT NOT NULL,
  status INTEGER NOT NULL,
  scrape_method  INTEGER NOT NULL default 0,
  story_id TEXT,
  title TEXT,
  author TEXT,
  url text,
  progress INTEGER,
  total INTEGER,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  "updated_at"  DATETIME NOT NULL  DEFAULT CURRENT_TIMESTAMP,
  error TEXT,
  CHECK(status = 0             --処理待ち
        or status = 100             --処理中
        or status = 200              --完了
        or status = 201              --中断
        or status = 202              --中止
        or status = 500              --エラーによる終了
  )

);
ALTER TABLE task_queue ADD COLUMN content TEXT;
ALTER TABLE task_queue ADD COLUMN synopsis TEXT;
ALTER TABLE task_queue ADD COLUMN external_key TEXT;
