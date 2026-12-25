import os
import sqlite3
import pickle
from typing import Optional
from flask import Flask, render_template, request, jsonify, g, Response, send_file, after_this_request
from flask_cors import CORS
import logging
import uuid
import coolname
import tinydb
import markdown
import tempfile
import shutil
import subprocess
import json
import requests
from urllib.parse import urlparse
import httpx
import zipfile

# ログメッセージに含める情報を指定します
log_format = '%(asctime)s - %(name)s - %(levelname)s - %(message)s'

# ハンドラーを作成し、フォーマッターを設定します
handler = logging.StreamHandler()
formatter = logging.Formatter(log_format)
handler.setFormatter(formatter)

# ロガーを作成し、ハンドラーを追加します
logger = logging.getLogger()
logger.addHandler(handler)
logger.setLevel(logging.DEBUG)

logging.basicConfig(level=logging.DEBUG)

# 環境変数からSQLiteファイルのパスを取得
DATABASE = os.getenv('DATABASE_PATH')

if not DATABASE:
    logger.error('specify DATABASE_PATH environment variable')
    exit(-1)

# 環境変数からSQLiteファイルのパスを取得
JSON_DATABASE = os.getenv('JSON_DATABASE_PATH', 'database.json')

# タスク一覧の1ページあたりの件数（環境変数 TASK_PAGE_SIZE で変更可）
try:
    TASK_PAGE_SIZE = max(1, int(os.getenv('TASK_PAGE_SIZE', '20')))
except ValueError:
    logger.warning('TASK_PAGE_SIZE が不正な値のため、20を使用します')
    TASK_PAGE_SIZE = 20
# per_page で指定できる最大件数
TASK_PAGE_SIZE_MAX = 200

# 1タスクに指定できる用語の最大数
GLOSSARY_MAX_ENTRIES = 100
# 用語1件（原語・訳語それぞれ）の最大文字数
GLOSSARY_MAX_TERM_LENGTH = 200

GLOSSARY_DDL = """
CREATE TABLE IF NOT EXISTS task_glossary (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  task_id TEXT NOT NULL,
  sort_order INTEGER NOT NULL,
  source TEXT NOT NULL,
  target TEXT NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_task_glossary_task_id ON task_glossary(task_id);
"""

# データベース接続を取得


def get_db():
    if 'db' not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row  # 結果を辞書形式で取得
    return g.db


def get_json_db():
    if 'json_db' not in g:
        g.json_db = tinydb.TinyDB(JSON_DATABASE)
    return g.json_db


def ensure_skip_translation_column(db):
    """既存のデータベースに skip_translation 列が無ければ追加する"""
    columns = [row[1] for row in db.execute("PRAGMA table_info(task_queue)")]
    if columns and 'skip_translation' not in columns:
        db.execute("ALTER TABLE task_queue ADD COLUMN skip_translation INTEGER NOT NULL DEFAULT 0")


def startup_event(app):
    db = get_db()
    # 既存のデータベースにも用語集テーブルを作成する
    db.executescript(GLOSSARY_DDL)
    ensure_skip_translation_column(db)
    db.commit()
    logging.debug("Database connection established")


def parse_glossary(data) -> list[dict]:
    """リクエストの glossary を検証し、[{"source", "target"}] のリストを返す。
    原語・訳語が両方空の行は無視する。不正な場合は ValueError を送出する。"""
    glossary = data.get('glossary') if isinstance(data, dict) else None
    if glossary is None:
        return []
    if not isinstance(glossary, list):
        raise ValueError('glossary must be a list of {"source": ..., "target": ...}')
    entries = []
    for i, item in enumerate(glossary):
        if not isinstance(item, dict):
            raise ValueError(f'glossary[{i}] must be an object with "source" and "target"')
        source = item.get('source') or ''
        target = item.get('target') or ''
        if not isinstance(source, str) or not isinstance(target, str):
            raise ValueError(f'glossary[{i}].source and target must be strings')
        source, target = source.strip(), target.strip()
        if not source and not target:
            continue
        if not source or not target:
            raise ValueError(f'glossary[{i}] requires both "source" and "target"')
        if len(source) > GLOSSARY_MAX_TERM_LENGTH or len(target) > GLOSSARY_MAX_TERM_LENGTH:
            raise ValueError(f'glossary[{i}] term is too long (max {GLOSSARY_MAX_TERM_LENGTH} characters)')
        entries.append({'source': source, 'target': target})
    if len(entries) > GLOSSARY_MAX_ENTRIES:
        raise ValueError(f'glossary has too many entries (max {GLOSSARY_MAX_ENTRIES})')
    return entries


def parse_skip_translation(data) -> int:
    """リクエストの skip_translation（翻訳しないなら true）を検証し、0/1 を返す。省略時は 0"""
    value = data.get('skip_translation') if isinstance(data, dict) else None
    if value is None:
        return 0
    if not isinstance(value, bool):
        raise ValueError('skip_translation must be a boolean')
    return 1 if value else 0


def insert_glossary(db, task_id: str, entries: list[dict]):
    """用語集をタスクに紐づけて登録する（コミットは呼び出し側で行う）"""
    db.executemany(
        'INSERT INTO task_glossary (task_id, sort_order, source, target) VALUES (?, ?, ?, ?)',
        [(task_id, i, e['source'], e['target']) for i, e in enumerate(entries)])


def create_app():
    app = Flask(__name__)

    with app.app_context():
        startup_event(app)
    CORS(app)
    return app


app = create_app()


@app.route('/', methods=['GET'])
def index():
    """各エンドポイントの使い方をplain textで返す"""
    usage = """Novel Translation API

ENDPOINTS

GET /
  このヘルプを表示します。

POST /enqueue
  URLを指定して翻訳タスクをキューに追加します。
  Body (JSON):
    url      : 翻訳対象のURL (任意)
    title    : タイトル (任意)
    author   : 著者名 (任意)
    synopsis : あらすじ (任意)
    external_key : 外部キー (任意)
    glossary : 用語集 (任意) [{"source": 原語, "target": 訳語}, ...]
    skip_translation : true なら翻訳せず、あらすじの生成だけ行う (任意, 既定 false)
  Response:
    task_id, nickname, external_key, message

POST /enqueue-raw
  テキストを直接指定して翻訳タスクをキューに追加します。
  Body (JSON):
    content  : 翻訳対象のテキスト (必須)
    title    : タイトル (必須)
    author   : 著者名 (必須)
    url      : 参照URL (任意)
    synopsis : あらすじ (任意)
    glossary : 用語集 (任意) [{"source": 原語, "target": 訳語}, ...]
    skip_translation : true なら翻訳せず、あらすじの生成だけ行う (任意, 既定 false)
  Response:
    task_id, nickname, message

GET /queue/tasks
  タスク一覧をページ単位で取得します。
  Query:
    page     : ページ番号 (1始まり, 既定 1)
    per_page : 1ページの件数 (既定は環境変数 TASK_PAGE_SIZE, 既定 20)
    status   : ステータスでの絞り込み (カンマ区切り, 例: 0,100)
    q        : タイトルの部分一致検索
  Response:
    tasks, total, page, per_page

DELETE /queue/tasks
  タスクを削除します。
  Body (JSON):
    task_ids : 削除するtask_idの配列 (必須)
  Response:
    deleted_task_ids, message

GET /result/<task_id>
  翻訳結果を取得します。
  Response: 翻訳結果オブジェクト (original/translated ペアの配列)

GET /download_epub/<task_id>
  翻訳結果をePubファイルとしてダウンロードします。

GET /download_md/<task_id>
  翻訳結果をMarkdownファイルとしてダウンロードします。

POST /translate-text
  テキストを翻訳します（単発翻訳用）。
  Body (JSON):
    text            : 翻訳するテキスト (必須)
    source_language : 翻訳元言語コード (任意, デフォルト: en)
    target_language : 翻訳先言語コード (任意, デフォルト: ja)
  Response:
    translated_text

STATUS CODES
  0   : 待機中 (pending)
  100 : 処理中 (processing)
  200 : 完了 (done)
  201 : 中断 (interrupted)
  202 : キャンセル (cancelled)
  500 : エラー (error)
"""
    return Response(usage, mimetype='text/plain')


# アプリケーション終了時にデータベース接続を閉じる


@app.teardown_appcontext
def close_db(exception):
    db = g.pop('db', None)
    if db is not None:
        db.close()


def generate_epub(task_id: str, temp_dir: str, font_file: str = 'fonts/NotoSerifJP-VariableFont_wght.ttf') -> tuple:
    """
    task_idからePubファイルを生成する共通処理

    Args:
        task_id: タスクID
        temp_dir: 一時ディレクトリのパス
        font_file: 使用するフォントファイルのパス（デフォルト: NotoSerifJP-VariableFont_wght.ttf）

    Returns:
        (epub_path, title, author_name) のタプル

    Raises:
        ValueError: タスクが見つからない場合
        Exception: データベースエラーやePub生成エラー
    """
    jsondb = get_json_db()
    db = get_db()
    cursor = db.cursor()

    # タスクIDからタイトルと著者名を取得
    result = cursor.execute(
        "SELECT tq.title as title, tq.author AS author_name FROM task_queue tq WHERE tq.task_id = ?",
        (task_id, )).fetchone()

    if not result:
        cursor.close()
        raise ValueError("Task not found")

    title, author_name = result
    cursor.close()

    # テンポラリディレクトリにマークダウンファイルを出力
    file_path = markdown.write_markdown_from_translated(
        task_id, jsondb, output_dir=temp_dir)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    css_file = os.path.join(script_dir, 'epub.css')

    # カバー画像をダウンロード
    image_path = download_image('https://picsum.photos/768/1024', temp_dir)

    # pandocでePubに変換
    epub_path = os.path.join(temp_dir, f"{title}.epub")
    cmdline = [
        "pandoc",
        "-f", "markdown",
        file_path,
        "-o", epub_path,
        "--resource-path=.:fonts",
        "--embed-resources=true",
        f"--epub-embed-font={font_file}",
        "--split-level=1",
        "--metadata", f"title={title}",
        "--metadata", "lang=ja-JP",
        "--metadata", f"author={author_name}",
        "--metadata", "page-progression-direction=rtl",
        "--css", css_file
    ]
    if image_path:
        cmdline.extend(["--epub-cover-image", image_path])

    logging.debug(f"Running command: {' '.join(cmdline)}")
    subprocess.run(cmdline, check=True)
    logging.info(f"ePubファイルを生成しました: {epub_path}")

    patch_epub_writing_mode(epub_path)

    return epub_path, title, author_name


@app.route('/download_epub/<string:task_id>', methods=['GET'])
def download_epub(task_id):
    """ePubファイルをダウンロードするエンドポイント"""
    temp_dir = tempfile.mkdtemp()

    try:
        epub_path, title, author_name = generate_epub(task_id, temp_dir)
        epub_filename = f"{title}.epub"

        # ファイルを送信後にテンポラリディレクトリを削除
        @after_this_request
        def cleanup(response):
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception as error:
                logging.error(f"Error removing temp directory: {error}")
            return response

        # ePubファイルをダウンロードとして送信
        return send_file(
            epub_path,
            mimetype='application/epub+zip',
            as_attachment=True,
            download_name=epub_filename
        )

    except ValueError as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        logging.error(f"Error generating ePub: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/download_md/<string:task_id>', methods=['GET'])
def download_md(task_id):
    """markdownファイルをダウンロードするエンドポイント"""
    jsondb = get_json_db()
    db = get_db()
    temp_dir = tempfile.mkdtemp()
    cursor = db.cursor()

    # タスクIDからタイトルを取得
    result = cursor.execute(
        "SELECT tq.title AS title FROM task_queue tq WHERE tq.task_id = ?",
        (task_id, )).fetchone()

    if not result:
        cursor.close()
        shutil.rmtree(temp_dir, ignore_errors=True)
        return jsonify({"error": "Task not found"}), 404

    title = result['title']
    cursor.close()

    try:
        # テンポラリディレクトリにマークダウンファイルを出力
        file_path = markdown.write_markdown_from_translated(
            task_id, jsondb, output_dir=temp_dir)
        script_dir = os.path.dirname(os.path.abspath(__file__))
        css_file = os.path.join(script_dir, 'epub.css')
        md_filename = f"{title}.md"

        # ファイルを送信後にテンポラリディレクトリを削除
        @after_this_request
        def cleanup(response):
            try:
                shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception as error:
                logging.error(f"Error removing temp directory: {error}")
            return response

        # ePubファイルをダウンロードとして送信
        return send_file(
            file_path,
            mimetype='text/markdown',
            as_attachment=True,
            download_name=md_filename
        )

    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        logging.error(f"Error generating ePub: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/result/<string:task_id>', methods=['GET'])
def task_result(task_id):
    db = get_json_db()
    db.table('_default')
    Task = tinydb.Query()
    result = db.search(Task.task_id == task_id)

    db = get_db()
    query = """SELECT tq.author as author
            FROM task_queue tq
            WHERE task_id = ?"""

    cursor = db.execute(query, (task_id,))
    rows = cursor.fetchall()
    cursor.close()
    db.close()

    db_result = dict(rows[0])
    result[0]['author'] = db_result['author']

    if result and len(result) > 0:
        # result = '\n'.join( [x['translated'] for x in result[0]['translated']])
        return result[0], 200
    else:
        return jsonify({"error": "Task not found"}), 404


@app.route("/enqueue", methods=["POST"])
def enqueue_task():
    db = get_db()
    text_url = request.json.get('url', None)
    external_key = request.json.get('external_key', None)
    title = request.json.get('title', None)
    author = request.json.get('author', None)
    synopsis = request.json.get('synopsis', None)
    try:
        glossary = parse_glossary(request.json)
        skip_translation = parse_skip_translation(request.json)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    # タスクをデータベースに挿入
    insert_query = """
    INSERT INTO task_queue (task_order, task_id, external_key, nickname, url, status, title, author, synopsis, scrape_method, skip_translation, created_at, updated_at, error)
    VALUES ((SELECT COALESCE(MAX(task_order), 0) + 1 FROM task_queue), -- task_order
        ?, -- task_id
        ?, -- external_key
        ?, -- nickname
        ?, -- url
        0, -- status
        ?, -- title
        ?, -- author
        ?, -- synopsis
        0, -- scrape_method
        ?, -- skip_translation
        CURRENT_TIMESTAMP, -- created_at
        CURRENT_TIMESTAMP, -- updated_at
        NULL -- error
    )
    """
    try:
        task_id = str(uuid.uuid4())
        nickname = "-".join(coolname.generate(2))
        db.execute(insert_query,
                   (task_id, external_key, nickname, text_url, title, author, synopsis, skip_translation))
        insert_glossary(db, task_id, glossary)
        db.commit()
        db.close()
        return jsonify({
            "message": "Task enqueued",
            "task_id": task_id,
            "external_key": external_key,
            "nickname": nickname
        }), 200
    except sqlite3.Error as e:
        logging.error(f"Database error: {e}")
        return jsonify({"error": "Failed to enqueue task"}), 500


@app.route('/enqueue-raw', methods=['POST'])
def enqueue_raw():
    content = request.json.get('content', None)
    title = request.json.get('title', None)
    author = request.json.get('author', None)
    url = request.json.get('url', None)
    synopsis = request.json.get('synopsis', None)
    if content is None or title is None or author is None:
        return jsonify({"error":
                        "content, title, and author are required"}), 400
    try:
        glossary = parse_glossary(request.json)
        skip_translation = parse_skip_translation(request.json)
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    # タスクをデータベースに挿入
    insert_query = """
    INSERT INTO task_queue (task_order, task_id, nickname, author, title, synopsis, url, content, status, created_at, updated_at, scrape_method, skip_translation, error)
    VALUES ((SELECT COALESCE(MAX(task_order), 0) + 1 FROM task_queue), -- task_order
        ?, -- task_id
        ?, -- nickname
        ?, -- author
        ?, -- title
        ?, -- synopsis
        ?, -- url
        ?, -- content
        0, -- status
        CURRENT_TIMESTAMP, -- created_at
        CURRENT_TIMESTAMP, -- updated_at
        1, -- scrape_method raw_text may be from book or other source
        ?, -- skip_translation
        NULL -- error
    )
    """
    try:
        db = get_db()
        task_id = str(uuid.uuid4())
        nickname = "-".join(coolname.generate(2))
        db.execute(insert_query, (task_id, nickname,
                   author, title, synopsis, url, content, skip_translation))
        insert_glossary(db, task_id, glossary)
        db.commit()
        db.close()
    except sqlite3.Error as e:
        logging.error(f"Database error: {e}")
        return jsonify({"error": "Failed to enqueue task"}), 500

    return jsonify({
        "message": "Raw Task enqueued",
        "task_id": task_id,
        "nickname": nickname
    }), 200


@app.route('/queue/tasks', methods=['GET'])
def get_queued_tasks():
    # ページング用パラメータ
    page = max(1, request.args.get('page', 1, type=int) or 1)
    per_page = request.args.get('per_page', TASK_PAGE_SIZE, type=int) or TASK_PAGE_SIZE
    per_page = min(max(1, per_page), TASK_PAGE_SIZE_MAX)

    # 絞り込み条件（status はカンマ区切り、q はタイトルの部分一致）
    conditions = []
    params = []
    status_param = request.args.get('status', '').strip()
    if status_param:
        try:
            statuses = [int(s) for s in status_param.split(',') if s.strip()]
        except ValueError:
            return jsonify({"error": "status must be comma-separated integers"}), 400
        if statuses:
            conditions.append(f"tq.status IN ({','.join('?' for _ in statuses)})")
            params.extend(statuses)
    q = request.args.get('q', '').strip()
    if q:
        conditions.append("tq.title LIKE ? ESCAPE '\\'")
        escaped = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        params.append(f"%{escaped}%")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    db = get_db()
    try:
        total = db.execute(f"SELECT COUNT(*) FROM task_queue tq {where}", params).fetchone()[0]
        query = f"""SELECT tq.*
                FROM task_queue tq
                {where}
                ORDER BY tq.task_order DESC
                LIMIT ? OFFSET ?"""
        rows = db.execute(query, params + [per_page, (page - 1) * per_page]).fetchall()
    finally:
        db.close()
    return jsonify({
        "tasks": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "per_page": per_page,
    }), 200


@app.route('/queue/tasks', methods=['OPTIONS'])
def queue_tasks_options():
    return jsonify({"message": "OK"}), 200


@app.route('/queue/tasks', methods=['DELETE'])
def delete_tasks():
    db = get_db()
    task_ids = request.json.get('task_ids', [])

    # task_idsが空の場合はエラーを返す
    if not task_ids or not isinstance(task_ids, list):
        return jsonify({"error": "task_ids must be a non-empty list"}), 400

    # プレースホルダーを生成してクエリを構築
    placeholders = ','.join('?' for _ in task_ids)
    delete_query = f"DELETE FROM task_queue WHERE task_id IN ({placeholders})"

    try:
        db.execute(delete_query, task_ids)
        db.execute(f"DELETE FROM task_glossary WHERE task_id IN ({placeholders})", task_ids)
        db.commit()
        db.close()
        return jsonify({
            "message": "Tasks deleted successfully",
            "deleted_task_ids": task_ids
        }), 200
    except sqlite3.Error as e:
        logging.error(f"Database error: {e}")
        db.close()
        return jsonify({"error": "Failed to delete tasks"}), 500


@app.route('/translate-text', methods=['POST'])
def translate_text():
    """テキストを翻訳するエンドポイント（plamo-3-translate を使用）"""
    data = request.json or {}
    text = data.get('text')
    target_language = data.get('target_language') or 'ja'
    source_language = data.get('source_language') or 'en'

    # 空白のみの入力はplamo-3のチャットテンプレートがエラーにするため受け付けない
    if not isinstance(text, str) or not text.strip():
        return jsonify({"error": "text is required"}), 400

    try:
        response = httpx.post(
            'http://plamo-translate:8099/v1/responses',
            headers={"Content-Type": "application/json"},
            json={
                "model": "plamo-3-translate",
                "input": text,
                # plamo-3-translate はチャットテンプレートでPFML3形式のプロンプトを組み立てる
                "chat_template_kwargs": {"source_lang": source_language, "target_lang": target_language},
                "background": False,
                "temperature": 0,
                "stop": ["<|plamo:tag|>", "<|plamo:bos|>"],
            },
            timeout=600.0,
        )
        response.raise_for_status()
        result = response.json()
        output = result.get("output") or []
        if not output:
            raise ValueError(f"翻訳結果が空です: status={result.get('status')}")
        translation = output[0]["content"][0]["text"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
        logging.error(f"Translation error: {e}")
        return jsonify({"error": "Failed to translate text"}), 502

    if result.get("status") == "incomplete":
        logging.warning(f"翻訳が出力上限で打ち切られました: {result.get('incomplete_details')}")
    return jsonify({"translated_text": translation}), 200


def patch_epub_writing_mode(epub_path: str) -> None:
    """EPUBのEPUB/content.opfにprimary-writing-modeメタタグを挿入する"""
    temp_epub_path = epub_path + '.tmp'
    opf_target = 'EPUB/content.opf'
    patched = False

    with zipfile.ZipFile(epub_path, 'r') as zin:
        names = zin.namelist()
        with zipfile.ZipFile(temp_epub_path, 'w') as zout:
            # mimetypeはEPUB仕様で最初かつ非圧縮で書き込む
            if 'mimetype' in names:
                zout.writestr(
                    zin.getinfo('mimetype'),
                    zin.read('mimetype'),
                    compress_type=zipfile.ZIP_STORED
                )
            for item in zin.infolist():
                if item.filename == 'mimetype':
                    continue
                data = zin.read(item.filename)
                if item.filename == opf_target:
                    content = data.decode('utf-8')
                    meta_tag = '<meta name="primary-writing-mode" content="horizontal-rl"/>'
                    content = content.replace(
                        '</metadata>', f'    {meta_tag}\n  </metadata>', 1)
                    data = content.encode('utf-8')
                    patched = True
                    logging.info(f"content.opfにprimary-writing-modeを挿入しました")
                zout.writestr(item, data)

    if not patched:
        logging.warning(f"{opf_target} が見つからなかったためパッチをスキップしました")

    os.replace(temp_epub_path, epub_path)


def download_image(image_url: str, temp_dir: str) -> Optional[str]:
    """指定URLから画像をダウンロードし、temp_dirに保存。保存したファイルパスを返す。"""
    # 画像を取得してtempdirに保存
    try:
        # 画像をダウンロード
        image_response = requests.get(image_url, timeout=30)
        image_response.raise_for_status()

        # URLから拡張子を推測（もしくはContent-Typeから）
        content_type = image_response.headers.get('content-type', '')
        if 'jpeg' in content_type or 'jpg' in content_type:
            extension = '.jpg'
        elif 'png' in content_type:
            extension = '.png'
        else:
            extension = '.jpg'  # デフォルト

        image_filename = f"random_image{extension}"
        image_path = os.path.join(temp_dir, image_filename)

        # ファイルに保存
        with open(image_path, 'wb') as f:
            f.write(image_response.content)

        logging.info(f"画像を保存しました: {image_path}")
        return image_path
    except requests.RequestException as e:
        logging.error(f"画像のダウンロードに失敗しました: {e}")
        return None
    except Exception as e:
        logging.error(f"画像の保存中にエラーが発生しました: {e}")
        return None


if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))  # 環境変数 PORT からポート番号を取得（デフォルトは5000）
    app.run(debug=True, host='0.0.0.0', port=port)
