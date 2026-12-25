# 概要

英文の小説（Webページまたはテキスト）を日本語に翻訳し、Web UIで読んだり EPUB / Markdown として書き出したりする私的な翻訳・出版システムです。
すべてのサービスを Docker Compose で起動します。

入力にはコンテンツのURLか、原文のプレーンテキストを用います。入力にコンテンツのURLを用いた場合は、翻訳システム側でURLが示すページのコンテンツをスクレイピングしたテキストを翻訳します。

## 特徴

時間のかかる長文翻訳を複数キューに登録し、進捗をまとめて管理できます。翻訳中に個々のタスクを見守る必要はありません。
ローカルLLMを用いるため、外に出せないような機密性の高い内容の翻訳にも適しています。

また、翻訳サービスを用いた場合より比較的低コストで翻訳が実現できます。

翻訳処理にはPreferred Network社の翻訳特化型LLM、[plamo-3-translate](https://www.preferred.jp/ja/blog/tech/plamo-3-translate-product-release)を用いており、固有名詞など、翻訳対象となる文章に固有となる単語への訳語の対応を事前に指定することができます。

翻訳・要約には、ローカル LLM の代わりに外部の OpenAI API 互換プロバイダーも利用できます。どちらか一方だけを外部に任せることもできます。外部利用時は本文がプロバイダーに送信され、利用量に応じて料金が発生します。外部プロバイダーとして別のマシンで動作するローカルLLMを用いることも出来ます。

会員制コンテンツなど、認証を必要とするWebページのコンテンツを翻訳する場合は、付属のChromeExtensionを用いてブラウザから翻訳依頼を送信することができます。

翻訳結果は縦書きのePub形式で書き出すことができるため、SendToKindleの機能を用いてKindle端末で読んだり、その他電子書籍ビューアで読むことができます。

## 動作環境

以下の環境で動作確認しています。

| 項目 | 内容 |
| ------ | ------ |
| ハードウェア | NVIDIA DGX Spark（GB10, aarch64, CPU/GPU 共有メモリ 128GB）およびそのOEM/互換機 |
| OS | Ubuntu 24.04 LTS |
| Docker | Docker Engine 29 / Docker Compose v5（`docker compose` コマンド） |
| 外部 LLM プロバイダー | OpenAI API 互換（`/models`・`/chat/completions` 対応）のエンドポイント、API キー、`task_runner` から接続できるネットワーク |
| GPU ランタイム | NVIDIA Container Toolkit（ローカル LLM を動かす場合に必要。外部プロバイダーのみを使う場合は不要） |

ローカル LLM はコンテナ内の vLLM / SGLang で動かすため、ホストに Python や Node.js を入れる必要はありません。外部プロバイダーだけを使う場合は LLM 用 GPU も不要です。翻訳・要約のどちらかをローカルで動かす場合は GPU が必要です。

## 構成

| サービス | ポート | 役割 | 起動条件 |
| ---------- | -------- | ------ | ---------- |
| `plamo-translate` | 8099 | 翻訳LLM。vLLM で `pfnet/plamo-3-translate-8b-NVFP4` を OpenAI 互換 API（Responses API）として提供 | profile `local-llm` / `plamo-translate` |
| `summary-llm` | 8003 | 要約LLM。SGLang で `RadixArk/Qwen4-35B-A3B-NVFP4` を提供（あらすじ・登場人物情報の生成） | profile `local-llm` / `summary-llm` |
| `api` | 5001 (→5000) | Flask の REST API。タスク管理、EPUB / Markdown 生成（Pandoc） | 常に |
| `frontend` | 3443 (HTTPS), 3000 (→HTTPSへリダイレクト。`ENABLE_SSL=false` なら HTTP で配信) | Vue 3 + Vuetify の Web UI を Nginx で配信。`/api/` を API へプロキシ | 常に |
| `task_runner` | — | SQLite のタスクキューを1秒ごとに確認し、本文を最大500トークンのチャンクに分けて翻訳サーバーへ送る。`network_mode: host` | 常に |

### 構成図

翻訳・要約に使う LLM は、ローカル（GPU 上のコンテナ）か外部プロバイダーかを選べます（「ローカル LLM の起動の切り替え」を参照）。どちらでも、クライアント・`frontend`・`api`・`task_runner` の構成は同じです。

**ローカルの LLM を使う場合**（`COMPOSE_PROFILES=local-llm`）

![ローカルの LLM を使う場合の構成図](images/architecture-local.svg)

**外部の LLM プロバイダーを使う場合**（`COMPOSE_PROFILES=` 空）

![外部の LLM プロバイダーを使う場合の構成図](images/architecture-external.svg)

翻訳だけ、または要約だけを外部プロバイダーにすることもできます。その場合は、ローカルに残した側の LLM だけが起動します。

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

   # 起動するローカル LLM（後述の「ローカル LLM の起動の切り替え」を参照）
   COMPOSE_PROFILES=local-llm

   # 翻訳サーバー（task_runner は network_mode: host なので localhost で届く）
   TRANSLATE_SERVER_HOST=localhost:8099

   # 要約サーバー（OpenAI API 互換）
   SUMMARY_SERVER_URL=http://localhost:8003/v1

   TZ=Asia/Tokyo
   ```

   `.env.example` の主な任意項目:

   | 変数 | 内容 | 既定値 |
   | ------ | ------ | -------- |
   | `TRANSLATE_CONCURRENCY` | チャンクの同時翻訳数（`plamo-translate` の `--max-num-seqs` と揃える） | plamo-translate・外部プロバイダー使用時 4 |
   | `SUMMARY_MODEL` | 要約に使うモデル名 | サーバーの先頭のモデル |
   | `SUMMARY_MAX_INPUT_CHARS` | 要約に渡す本文の最大文字数 | 30000 |
   | `TASK_PAGE_SIZE` | タスク一覧の1ページあたりの件数 | 20 |
   | `ENABLE_SSL` | Web UI を HTTPS で配信するか（`false` なら <http://localhost:3000> で HTTP 配信し、証明書は不要） | true |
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

4. （任意）HTTPS の証明書を置く（`ENABLE_SSL=false` なら不要）。`certs/server.crt` と `certs/server.key` があればそれを使い、無ければ起動時に `SSL_HOSTNAMES` 向けの自己署名証明書を生成して `certs/` に保存します。

## 起動方法

```bash
docker compose up -d
```

本体（`api` / `frontend` / `task_runner`）と、`.env` の `COMPOSE_PROFILES` で選んだローカル LLM が起動します。`local-llm` では、`summary-llm` のモデルの読み込みが終わって healthy になってから `plamo-translate` が起動するため、コマンドが終わるまで数分かかります（理由は「メモリについて」を参照）。

### ローカル LLM の起動の切り替え

翻訳・要約に外部の LLM プロバイダーを使う場合は、ローカルの LLM サービスを起動する必要はありません。`.env` の `COMPOSE_PROFILES` で切り替えます。

| `COMPOSE_PROFILES` | 起動するローカル LLM | 翻訳 | 要約 |
| -------------------- | ---------------------- | ------ | ------ |
| `local-llm` | `plamo-translate`, `summary-llm` | ローカル | ローカル |
| `plamo-translate` | `plamo-translate` | ローカル | 外部プロバイダー |
| `summary-llm` | `summary-llm` | 外部プロバイダー | ローカル |
| （空） | なし | 外部プロバイダー | 外部プロバイダー |

外部プロバイダー側の設定は「外部の LLM プロバイダーを使う」を参照してください。profile を変えて `docker compose up -d` しても、すでに動いているローカル LLM は止まりません。不要になったものは `docker compose stop plamo-translate summary-llm` で止めてください。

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

SGLang の `--mem-fraction-static` は、起動時点で**空いているメモリ**に対する割合として扱われます。`plamo-translate`（約37GB）が先に動いていると、`summary-llm` に割り当てられる量がウェイト（約45GB）より小さくなり、`Not enough GPU memory for hybrid (mamba/linear-attention) state cache` で起動に失敗します。`docker compose up -d` では `plamo-translate` の `depends_on` によってこの順序が守られます。ただし、`plamo-translate` が動いたまま `summary-llm` だけを作り直す（設定を変えて `up -d` するなど）と失敗するので、そのときは両方を止めてから起動してください。

```bash
docker compose stop plamo-translate summary-llm
docker compose up -d
```

モデルのファイルを読み込んだ直後などはページキャッシュが大きくなり、空きメモリが減ります。それでも足りない場合は `sudo sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'` でキャッシュを捨ててから起動してください。

### 外部の LLM プロバイダーを使う

翻訳・要約の一方または両方を、ローカルの LLM の代わりに外部の OpenAI API 互換プロバイダーで行えます。以下は ZDR Router（`https://api.router.hello.ai/v1`）で、翻訳に [plamo-3-translate](https://router.hello.ai/models/plamo-3-translate)、要約に [llm-jp-4.1-33b-thinking](https://router.hello.ai/models/llm-jp-4.1-33b-thinking) を使う設定例です。`.env` に次を書きます。

```bash
# APIキー（翻訳・要約の両方のリクエストに Bearer として付ける）
LLM_PROVIDER_API_KEY=hello_xxxxxxxx

# 翻訳
TRANSLATE_API_URL=https://api.router.hello.ai/v1
TRANSLATE_MODEL=plamo-3-translate

# 要約
SUMMARY_SERVER_URL=https://api.router.hello.ai/v1
SUMMARY_MODEL=llm-jp-4.1-33b-thinking
SUMMARY_REASONING_EFFORT=low

# ローカルの LLM サービスを起動しない（「ローカル LLM の起動の切り替え」を参照）
COMPOSE_PROFILES=
```

| 変数 | 内容 |
| ------ | ------ |
| `LLM_PROVIDER_API_KEY` | プロバイダーの API キー |
| `TRANSLATE_API_URL` | 翻訳に使う API のベース URL。指定すると `/chat/completions` で翻訳し、`TRANSLATE_SERVER_HOST` は使われなくなる |
| `TRANSLATE_MODEL` | 翻訳モデル名（既定 `plamo-3-translate`）。原文・訳文の言語と用語集は `chat_template_kwargs` で渡す |
| `TRANSLATE_USE_REPETITION_PENALTY` | `true` にすると、繰り返しの暴走を抑える `repetition_penalty` を送る。OpenAI API の標準外なので、受け付けるプロバイダーでのみ使う（既定 `false`） |
| `SUMMARY_SERVER_URL` / `SUMMARY_MODEL` | 要約に使う API のベース URL とモデル名 |
| `SUMMARY_REASONING_EFFORT` | 思考型モデルの `reasoning_effort`（`none` / `minimal` / `low` / `medium` / `high` / `xhigh`）。未指定なら、Qwen 系向けに `chat_template_kwargs` で thinking を無効にする |
| `EXTERNAL_HEALTH_CHECK_INTERVAL` | 外部プロバイダー（URL のホストが localhost 以外）へのヘルスチェックの間隔（秒、既定 60）。task_runner は毎秒ヘルスチェックするが、外部プロバイダーにはこの間隔でだけ `/models` を問い合わせる。処理に失敗したときは、サーバー停止が原因かを判断するためにその場で確認する |

設定を変えたら task_runner を起動し直します。

```bash
docker compose up -d task_runner
```

起動すると、task_runner のログに接続先とモデル名が出ます[^1]。

プロバイダーへの送信が 429（レート制限）や 5xx で失敗したときは、OpenAI SDK が間隔をあけて最大5回再試行します。外部プロバイダーでは本文がプロバイダーに送られ、トークン量に応じて料金がかかります。

翻訳だけ、または要約だけを外部プロバイダーにすることもできます。その場合は `COMPOSE_PROFILES` を、ローカルで使う側の LLM（`plamo-translate` または `summary-llm`）にしてください。

### Web UI の HTTPS / HTTP の切り替え

Web UI を HTTPS で配信するか、HTTP のまま配信するかを `.env` の `ENABLE_SSL` で選べます。

| `ENABLE_SSL` | 開く URL | 3000 番ポート | 証明書 |
| ------ | ------ | ------ | ------ |
| `true`（省略時） | <https://localhost:3443> | HTTPS へリダイレクト | 必要（`certs/` に無ければ自己署名証明書を生成） |
| `false` | <http://localhost:3000> | そのまま Web UI を配信 | 不要 |

```bash
# .env
ENABLE_SSL=false
```

LAN 内だけで使うなど、ブラウザの証明書警告を避けたいときは `false` が手軽です。ただし通信は暗号化されないので、外部のネットワークに公開する場合は `true` のまま使ってください。

設定を変えたら frontend を作り直します。

```bash
docker compose up -d frontend
```

frontend は起動時に `ENABLE_SSL` を見て、Nginx の設定を `frontend/nginx/ssl.conf.template`（HTTPS 用）と `frontend/nginx/plain.conf.template`（HTTP 用）のどちらにするか選びます。どちらの場合も、画面の配信と `/api/` のプロキシの設定は共通の `frontend/nginx/app-locations.conf` を使います。

## 使い方

### Web UI

- <https://localhost:3443>（または `SSL_HOSTNAMES` に設定したホスト名）
- <http://localhost:3000> は HTTPS へリダイレクトされます
- 自己署名証明書の場合はブラウザの警告を許可してください
- `ENABLE_SSL=false` にした場合は <http://localhost:3000> を開きます（「Web UI の HTTPS / HTTP の切り替え」を参照）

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

原文のURLだけを送り、ページの取得と翻訳をサーバー側に任せることもできます（Web UI の URL 指定と同じ `/enqueue` を使います）。この場合、`--title` と `--author` は省略できます。

```bash
python3 client/translate_client.py --fetch-url https://example.com/novel/1 \
  --term "Harry=ハリー"
```

### Chrome 拡張

`chrome_extension/` を Chrome の「パッケージ化されていない拡張機能を読み込む」で読み込むと、表示中のページから本文を抽出して API（`/enqueue-raw`）に送れます。ポップアップで API の URL を設定してください。

送信前に「翻訳しない」をオンにすると、翻訳せずにあらすじの生成だけを行います（「翻訳しないタスク」を参照）。このスイッチは毎回オフの状態で開きます。

<img src="images/chrome_extension.png" width="50%"></img>

### API

API には `http://localhost:5001` で直接アクセスできます（Web UI からは Nginx 経由の `/api/`）。主なエンドポイント:

| メソッド | パス | 内容 |
| ---------- | ------ | ------ |
| POST | `/enqueue` | URL を指定して翻訳を依頼 |
| POST | `/enqueue-raw` | 本文を指定して翻訳を依頼 |
| GET / DELETE | `/queue/tasks` | タスク一覧の取得 / 削除 |
| GET | `/result/<task_id>` | 翻訳結果 |
| GET | `/download_epub/<task_id>` | EPUB をダウンロード |
| GET | `/download_md/<task_id>` | Markdown をダウンロード |

詳細は `api/openapi.yaml` を参照してください。

### 翻訳しないタスク

`/enqueue` と `/enqueue-raw` で `"skip_translation": true` を指定すると、そのタスクは翻訳しません（省略時は `false` で、これまで通り翻訳します）。

- task_runner は本文を翻訳時と同じ単位に区切り、訳文の代わりに原文をそのまま結果として保存して、すぐに完了（status 200）にします
- あらすじ（`translated_synopsis`）は通常のタスクと同じく要約LLMで日本語で生成されます
- Web UI・EPUB・Markdown では本文が原文のまま表示されます
- 指定は SQLite の `task_queue.skip_translation`（0/1）に保存されます。既存のデータベースには、API または task_runner の起動時に列が自動で追加されます

```bash
curl -X POST http://localhost:5001/enqueue-raw -H 'Content-Type: application/json' \
  -d '{"title": "Title", "author": "Author", "content": "...", "skip_translation": true}'
```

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
- **翻訳サーバーに接続できない**: ローカルの `plamo-translate` を使う場合は、`.env` が `TRANSLATE_SERVER_HOST=localhost:8099` になっていて、`TRANSLATE_API_URL` が空か、`COMPOSE_PROFILES` に `local-llm` か `plamo-translate` が入っているかを確認してください。
- **要約サーバーに接続できない**: `SUMMARY_SERVER_URL` が実際に起動している要約サーバー（`summary-llm` なら `http://localhost:8003/v1`）を指しているか確認してください。
- **外部プロバイダーを使うタスクがエラーになる（ログに `Error code: 401` / `403`）**: API キーの誤りです。`.env` の `LLM_PROVIDER_API_KEY` を確認してください。ヘルスチェックはキーを確かめないため、キーが誤っていても「稼働中」と表示されます。`docker compose up -d task_runner` で起動し直さないと `.env` の変更は反映されません。
- **GPU メモリ不足で LLM が起動しない**: 同じ GPU を使う別のコンテナやプロセスが動いていないか、`docker ps` や `nvidia-smi` で確認してください。

[^1]: **注意：** API キーの誤りがすぐにはわからないケースがあります。 task_runner は、プロバイダーが動いているかを `/v1/models` への問い合わせで確かめています（ヘルスチェック）が、このAPIがAPIキーのチェックを行わないプロバイダーもあるためです。キーの誤りがわかるのは、実際に翻訳や要約を頼んだときです。プロバイダーが 401 エラーを返し、タスクはエラー（status 500）になります。タスクがエラーになったら、ログに「翻訳APIエラー: Error code: 401」のような行がないか確認してください。あれば、`.env` の `LLM_PROVIDER_API_KEY` が間違っています。

## ライセンス

このリポジトリのコードは [MIT License](LICENSE) で公開しています。ただし、次のものはこのライセンスの対象外で、それぞれの提供元のライセンスに従います。

- **フォント:** EPUB に埋め込む Noto Serif JP は、利用者が Google Fonts から取得して `api/fonts/` に置くものです。リポジトリには含まれていません（SIL Open Font License 1.1）。
- **LLM のモデル:** `plamo-3-translate`、`Qwen4` など、`docker compose` が Hugging Face から取得するモデルや、外部プロバイダー経由で使うモデルは、各モデルの提供元が定める利用条件に従います。
- **Docker イメージと依存パッケージ:** vLLM、SGLang などのイメージや、`requirements.txt` と `package.json` のパッケージは、それぞれのライセンスに従います。
- **翻訳する作品:** 翻訳する原文と、その訳文の著作権は、このライセンスとは関係なく原著作者などにあります。利用は私的な範囲にとどめ、掲載元の利用規約も守ってください。
