# Docker Compose セットアップ

このプロジェクトは、小説翻訳・出版システムのDocker Compose構成です。

## 構成

- **API サーバー** (Flask): ポート5000でAPIを提供
- **フロントエンド** (Vue.js + Vite): ポート3000でWebUIを提供
- **タスクランナー** (Python): バックグラウンドでタスクを実行

## 事前準備

1. 環境変数ファイルをコピー:
   ```bash
   cp .env.example .env
   ```

2. 必要に応じて `.env` ファイルを編集してください。

3. データベースを初期化:
   ```bash
   # 初期化スクリプトを実行
   chmod +x init-db.sh
   ./init-db.sh
   ```

## 起動方法

```bash
# すべてのサービスを起動
docker-compose up -d

# ログを確認
docker-compose logs -f

# 特定のサービスのログを確認
docker-compose logs -f api
docker-compose logs -f frontend  
docker-compose logs -f task_runner
```

## アクセス

- **フロントエンド**: <http://localhost:3000>
- **API**: <http://localhost:5000>

フロントエンドからAPIへのアクセスは、Nginxのプロキシ経由で `/api/` パスを使用します。

## データベース

SQLiteデータベースとJSONデータベースは、ホスト側の `data/` ディレクトリにマウントされて保存されます。

初回起動時にデータベースが作成されていない場合は、手動で初期化が必要です:

```bash
# データディレクトリでSQLiteデータベースを初期化
cd data
sqlite3 database.db < ../api/task_ddl.sql
cd ..

# または、Docker Compose起動後にAPIコンテナ内で実行
docker-compose exec api sqlite3 /app/data/database.db < task_ddl.sql
```

## 停止方法

```bash
# サービスを停止
docker-compose down

# ボリュームも削除する場合（注意：ホストマウントなので実際にはデータは削除されません）
docker-compose down -v
```

## 開発時

コードを変更した場合は、該当するサービスを再ビルドしてください:

```bash
# 特定のサービスを再ビルド
docker-compose build api
docker-compose build frontend
docker-compose build task_runner

# 再起動
docker-compose up -d
```