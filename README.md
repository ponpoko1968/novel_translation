# 概要

英文の小説（Webページまたはテキスト）を日本語に翻訳し、Web UIで読んだり EPUB / Markdown として書き出したりする私的な翻訳・出版システムです。
すべてのサービスを Docker Compose で起動します。

## 動作環境

以下の環境で動かしています。

| 項目 | 内容 |
|------|------|
| ハードウェア | NVIDIA DGX Spark（GB10, aarch64, CPU/GPU 共有メモリ 128GB） |
| OS | Ubuntu 24.04 LTS |
| Docker | Docker Engine 29 / Docker Compose v5（`docker compose` コマンド） |
| GPU ランタイム | NVIDIA Container Toolkit（コンテナから GPU を使うため） |

LLM（翻訳・要約）もコンテナ内の vLLM / SGLang で動かすため、ホストに Python や Node.js を入れる必要はありません。

## 構成

| サービス | ポート | 役割 | 起動条件 |
|----------|--------|------|----------|
| `plamo-translate` | 8099 | 翻訳LLM。vLLM で `pfnet/plamo-3-translate-8b-NVFP4` を OpenAI 互換 API（Responses API）として提供 | profile `plamo-translate` |
| `summary-llm` | 8003 | 要約LLM。SGLang で `RadixArk/Qwen4-35B-A3B-NVFP4` を提供（あらすじ・登場人物情報の生成） | profile `summary-llm` |
| `api` | 5001 (→5000) | Flask の REST API。タスク管理、EPUB / Markdown 生成（Pandoc） | 常に |
| `frontend` | 3443 (HTTPS), 3000 (→HTTPSへリダイレクト) | Vue 3 + Vuetify の Web UI を Nginx で配信。`/api/` を API へプロキシ | 常に |
| `task_runner` | — | SQLite のタスクキューを1秒ごとに確認し、本文を最大500トークンのチャンクに分けて翻訳サーバーへ送る。`network_mode: host` | 常に |

### 処理の流れ

1. Web UI・Chrome 拡張・CLI クライアントから URL または本文を送ると、API が SQLite にタスクを登録する（status=0）
2. task_runner がタスクを取り出し（status=100）、チャンクごとに `plamo-translate` で翻訳して進捗を更新する。結果は TinyDB に保存する
3. 完了すると status=200（エラー時は 500）。あらすじが無ければ `summary-llm` で生成する
4. Web UI で訳文を読んだり、EPUB / Markdown をダウンロードしたりする

task_runner は起動時と処理前に翻訳サーバー・要約サーバーのヘルスチェックを行い、どちらかが落ちている間はタスクの処理を保留します。

## 事前準備

1. 環境変数ファイルを作成:

   ```bash
   cp .env.example .env
   ```

   `.env` に少なくとも以下を設定します（現在の設定値）:

   ```bash
   # Hugging Face のアクセストークン（モデルのダウンロードに使用）
   HF_TOKEN=hf_xxxxxxxx

   # task_runner はこの値が「plamo-translate」と完全一致するときに plamo-translate 用の通信を行う。
   # カンマ区切りで他の profile を足すと一致しなくなるので、この値のままにする
   COMPOSE_PROFILES=plamo-translate

   # 翻訳サーバー（task_runner は network_mode: host なので localhost で届く）
   TRANSLATE_SERVER_HOST=localhost:8099

   # 要約サーバー（OpenAI API 互換）
   SUMMARY_SERVER_URL=http://localhost:8003/v1

   TZ=Asia/Tokyo
   ```

   `.env.example` の主な任意項目:

   | 変数 | 内容 | 既定値 |
   |------|------|--------|
   | `TRANSLATE_CONCURRENCY` | チャンクの同時翻訳数（`plamo-translate` の `--max-num-seqs` と揃える） | plamo-translate 使用時 4 |
   | `SUMMARY_MODEL` | 要約に使うモデル名 | サーバーの先頭のモデル |
   | `SUMMARY_MAX_INPUT_CHARS` | 要約に渡す本文の最大文字数 | 30000 |
   | `TASK_PAGE_SIZE` | タスク一覧の1ページあたりの件数 | 20 |
   | `HTTPS_PORT` | フロントエンドの HTTPS 公開ポート | 3443 |
   | `SSL_HOSTNAMES` | 自己署名証明書に入れるホスト名 / IP（カンマ区切り） | localhost |
   | `LOG_LEVEL` | task_runner のログレベル | INFO |

2. データベースを初期化（`sqlite3` コマンドが必要）:

   ```bash
   chmod +x init-db.sh
   ./init-db.sh
   ```

   `data/database.db`（SQLite, タスクキュー）と `data/database.json`（TinyDB, 翻訳結果）が作られます。既にあれば何もしません。

3. EPUB に埋め込むフォントを置く（`api/fonts/` は git 管理外。イメージのビルド時にコピーされます）:

   ```
   api/fonts/NotoSerifJP-VariableFont_wght.ttf
   ```

   Google Fonts の Noto Serif JP から取得してください。

4. （任意）HTTPS の証明書を置く。`certs/server.crt` と `certs/server.key` があればそれを使い、無ければ起動時に `SSL_HOSTNAMES` 向けの自己署名証明書を生成して `certs/` に保存します。

## 起動方法

`.env` の `COMPOSE_PROFILES=plamo-translate` により、`docker compose up -d` で `plamo-translate` と本体（`api` / `frontend` / `task_runner`）が起動します。要約サーバーの `summary-llm` はサービス名を指定して起動します（サービス名を指定すれば、profile が有効でなくても起動します）。

**`summary-llm` を先に起動し、応答するようになってから残りを起動してください**（理由は「メモリについて」を参照）。

```bash
docker compose up -d summary-llm
# 数分待って応答を確認する
curl http://localhost:8003/v1/models
docker compose up -d
```

初回はイメージとモデルのダウンロードに時間がかかります。モデルは `~/.cache/huggingface` に保存され、vLLM / SGLang のコンパイル結果は named volume（`vllm_cache`, `sglang_cache`）にキャッシュされるため、2回目以降は速く起動します。

起動の確認:

```bash
docker compose ps

# 翻訳サーバー
curl http://localhost:8099/health
# 要約サーバー
curl http://localhost:8003/v1/models

# ログ
docker compose logs -f task_runner
docker compose logs -f plamo-translate
```

task_runner のログに「翻訳サーバーが稼働中です」「要約サーバーが稼働中です」が出れば、タスクの処理が始まります。

### メモリについて

GPU メモリは CPU と共有の 128GB です。`plamo-translate`（`--gpu-memory-utilization 0.30`）と `summary-llm`（`--mem-fraction-static 0.55`）を同時に動かす設定になっています。

SGLang の `--mem-fraction-static` は、起動時点で**空いているメモリ**に対する割合として扱われます。`plamo-translate`（約37GB）が先に動いていると、`summary-llm` に割り当てられる量がウェイト（約45GB）より小さくなり、`Not enough GPU memory for hybrid (mamba/linear-attention) state cache` で起動に失敗します。`summary-llm` だけを起動し直すときも、いったん `plamo-translate` を止めてから次の順で起動してください。

```bash
docker compose stop plamo-translate summary-llm
docker compose up -d summary-llm
# curl http://localhost:8003/v1/models が応答してから
docker compose up -d plamo-translate
```

モデルのファイルを読み込んだ直後などはページキャッシュが大きくなり、空きメモリが減ります。それでも足りない場合は `sudo sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'` でキャッシュを捨ててから起動してください。

## 使い方

### Web UI

- <https://localhost:3443>（または `SSL_HOSTNAMES` に設定したホスト名）
- <http://localhost:3000> は HTTPS へリダイレクトされます
- 自己署名証明書の場合はブラウザの警告を許可してください

URL または本文を入力して翻訳を依頼し、タスク一覧から訳文の閲覧・EPUB / Markdown のダウンロードができます。

### CLI クライアント

テキストファイルから翻訳を依頼できます（標準ライブラリのみで動作）。

```bash
python3 client/translate_client.py novel.txt --title "作品名" --author "著者名" \
  --term "Harry=ハリー" --glossary glossary.tsv \
  --api-url http://localhost:5001
```

- `--term '原語=訳語'`（複数可）や `--glossary FILE`（`.json` またはタブ区切り）で用語集を指定すると、各チャンクに含まれる語だけが plamo-3-translate に渡されます
- `-` を指定すると標準入力から読み込みます

### Chrome 拡張

`chrome_extension/` を Chrome の「パッケージ化されていない拡張機能を読み込む」で読み込むと、表示中のページから本文を抽出して API（`/enqueue-raw`）に送れます。ポップアップで API の URL を設定してください。

### API

API には `http://localhost:5001` で直接アクセスできます（Web UI からは Nginx 経由の `/api/`）。主なエンドポイント:

| メソッド | パス | 内容 |
|----------|------|------|
| POST | `/enqueue` | URL を指定して翻訳を依頼 |
| POST | `/enqueue-raw` | 本文を指定して翻訳を依頼 |
| GET / DELETE | `/queue/tasks` | タスク一覧の取得 / 削除 |
| GET | `/result/<task_id>` | 翻訳結果 |
| GET | `/download_epub/<task_id>` | EPUB をダウンロード |
| GET | `/download_md/<task_id>` | Markdown をダウンロード |

詳細は `api/openapi.yaml` を参照してください。

## データ

`./data` をコンテナにマウントしているため、データはホスト側に残ります。

- `data/database.db`: タスクキュー（スキーマは `api/task_ddl.sql`）。status は 0=待機, 100=処理中, 200=完了, 201=中断, 202=キャンセル, 500=エラー
- `data/database.json`: 原文と訳文の組（task_id ごと）

バックアップはこの2ファイルをコピーすれば十分です。

## 停止方法

```bash
# すべて停止
docker compose down

# LLM だけ止める（メモリを空けたいときなど）
docker compose stop summary-llm
```

`docker compose down -v` は named volume（モデルのコンパイルキャッシュ）を削除します。`data/` と `~/.cache/huggingface` はバインドマウントなので消えません。

## 開発時

コードを変更したら該当サービスを再ビルドして起動し直します。

```bash
docker compose build api && docker compose up -d api
docker compose build frontend && docker compose up -d frontend
docker compose build task_runner && docker compose up -d task_runner
```

## トラブルシューティング

- **タスクが待機のまま進まない**: `docker compose logs task_runner` でサーバーに接続できないという警告が出ていないか確認してください。`plamo-translate` や `summary-llm` は起動直後のモデル読み込み中は応答しません。
- **翻訳サーバーに接続できない**: `.env` が `TRANSLATE_SERVER_HOST=localhost:8099` と `COMPOSE_PROFILES=plamo-translate` になっているか確認してください。task_runner は `COMPOSE_PROFILES` が `plamo-translate` と完全一致するときだけ Responses API を使います。
- **要約サーバーに接続できない**: `SUMMARY_SERVER_URL` が実際に起動している要約サーバー（`summary-llm` なら `http://localhost:8003/v1`）を指しているか確認してください。
- **GPU メモリ不足で LLM が起動しない**: 同じ GPU を使う別のコンテナやプロセスが動いていないか、`docker ps` や `nvidia-smi` で確認してください。
