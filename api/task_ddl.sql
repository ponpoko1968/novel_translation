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
-- 要約LLMで生成した日本語のあらすじ（task_runner が書き込む）
ALTER TABLE task_queue ADD COLUMN translated_synopsis TEXT;
-- 1なら翻訳せず、要約だけ行って原文を保持する（0: 翻訳する）
ALTER TABLE task_queue ADD COLUMN skip_translation INTEGER NOT NULL DEFAULT 0;

-- タスクごとの用語集（翻訳時に原語→訳語の対応を翻訳モデルへ渡す）
CREATE TABLE IF NOT EXISTS task_glossary (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,       -- task_queue.task_id
  sort_order INTEGER NOT NULL, -- 指定された順序
  source TEXT NOT NULL,        -- 原語
  target TEXT NOT NULL,        -- 訳語
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_task_glossary_task_id ON task_glossary(task_id);
