# データディレクトリ

このディレクトリは、SQLiteデータベースとJSONデータベースファイルを格納するためのものです。

## 含まれるファイル

- `database.db` - SQLiteデータベースファイル（APIとタスクランナーで共有）
- `database.json` - TinyDBのJSONファイル（タスクランナーで使用）

## 初期化

初回起動時にデータベースが存在しない場合、以下の手順で初期化してください：

```bash
# SQLiteデータベースを初期化（データディレクトリで実行）
sqlite3 database.db < ../api/task_ddl.sql
```

または、Docker Composeで起動後にAPIコンテナ内から実行：

```bash
docker-compose exec api sqlite3 /app/data/database.db < task_ddl.sql
```