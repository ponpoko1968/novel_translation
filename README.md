# 概要

私的英文翻訳・出版システムについての使用方法

## 必要環境

  - Docker

## 構成

- **翻訳 サーバー** : ポート8000でAPIを提供
- **API サーバー** : ポート5000でAPIを提供
- **フロントエンド** : ポート3000でWebUIを提供
- **タスクランナー** : バックグラウンドでタスクを実行

## 事前準備

1. 環境変数ファイルをコピー:

   ```bash
   cp .env.example .env
   ```

1. 必要に応じて `.env` ファイルを編集してください。

1. データベースを初期化:

   ```bash
   # 初期化スクリプトを実行
   chmod +x init-db.sh
   ./init-db.sh
   ```

1. Gmail APIの設定

ePubファイルをKindleに送信するにはGmailの設定が必要です。
詳細は[こちら](https://developers.google.com/workspace/gmail/api/auth/web-server?hl=ja)を参照。

上記で作成した`client_secret.json`を`api/.sender/`に置いてください。

client_

1. 翻訳サーバー（localhost:8000）が起動していることを確認してください。

翻訳サーバーの起動については[こちら](translation_server/Readme.md)を参照。

## 起動方法

```bash
# すべてのサービスを起動
docker compose up -d

# ログを確認
docker compose logs -f

# 特定のサービスのログを確認
docker compose logs -f api
docker compose logs -f frontend  
docker compose logs -f task_runner
```

## アクセス

- **フロントエンド**: <https://localhost:3443>（<http://localhost:3000> はHTTPSへリダイレクト。証明書は `certs/server.crt`・`certs/server.key` を置けばそれを使い、無ければ `SSL_HOSTNAMES` 向けの自己署名証明書を自動生成）
- **API**: <http://localhost:5001>

フロントエンドからAPIへのアクセスは、Nginxのプロキシ経由で `/api/` パスを使用します。

## 外部依存関係

task_runnerは外部の翻訳サーバー（localhost:8000）に接続します。

### 接続方法の選択

1. **Host Networkモード (推奨)**:
   - `network_mode: host` でホストネットワークを直接使用
   - localhost:8000に直接アクセス可能

2. **Bridge Networkモード**:
   - `host.docker.internal:8000` を使用
   - 環境変数で `TRANSLATE_SERVER_HOST=host.docker.internal:8000` を設定

### トラブルシューティング

**Connection Refused エラーが発生する場合**:

1. ホスト側で翻訳サーバーが起動しているか確認:

   ```bash
   curl http://localhost:8000/translate-raw
   ```

2. `.env` ファイルで接続先を設定:

   ```bash
   cp .env.example .env
   # .envファイルでTRANSLATE_SERVER_HOSTを適切に設定
   ```

3. macOS/Windows の場合:

   ```bash
   # .env ファイル内
   TRANSLATE_SERVER_HOST=host.docker.internal:8000
   ```

4. Linux の場合:

   ```bash
   # .env ファイル内 (ホストのIPアドレスを確認して設定)
   TRANSLATE_SERVER_HOST=192.168.1.100:8000
   ```

## データベース

SQLiteデータベースとJSONデータベースは、ホスト側の `data/` ディレクトリにマウントされて保存されます。

初回起動時にデータベースが作成されていない場合は、手動で初期化が必要です:

```bash
# データディレクトリでSQLiteデータベースを初期化
cd data
sqlite3 database.db < ../api/task_ddl.sql
cd ..

```bash
# APIコンテナ内でSQLを実行
docker compose exec api sqlite3 /app/data/database.db < task_ddl.sql
```

## 停止方法

```bash
# サービスを停止
docker compose down

# ボリュームも削除する場合（注意：ホストマウントなので実際にはデータは削除されません）
docker compose down -v
```

## 開発時

コードを変更した場合は、該当するサービスを再ビルドしてください:

```bash
# 特定のサービスを再ビルド
docker compose build api
docker compose build frontend
docker compose build task_runner

# 再起動
docker compose up -d
```
