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
import sender
import tempfile
import shutil
import subprocess
import json
import requests
from urllib.parse import urlparse
import httpx
from ebooklib import epub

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

MAIL_TO = os.getenv('MAIL', None)
MAIL_FROM = os.getenv('FROM', None)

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


def startup_event(app):
    db = get_db()
    logging.debug("Database connection established")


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
    external_key : 外部キー (任意)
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
  Response:
    task_id, nickname, message

GET /queue/tasks
  タスク一覧を取得します。
  Response: タスクオブジェクトの配列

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

POST /send_epub/<task_id>
  翻訳結果をePubに変換してKindleにメール送信します。
  Response:
    message

POST /translate-text
  テキストを翻訳します（単発翻訳用）。
  Body (JSON):
    text            : 翻訳するテキスト (必須)
    target_language : 翻訳先言語コード (任意, デフォルト: en)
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

    Returns:
        (epub_path, title, author_name) のタプル

    Raises:
        ValueError: タスクが見つからない場合
        Exception: データベースエラーやePub生成エラー
    """
    jsondb = get_json_db()
    db = get_db()
    cursor = db.cursor()

    result = cursor.execute(
        "SELECT tq.title as title, tq.author AS author_name FROM task_queue tq WHERE tq.task_id = ?",
        (task_id, )).fetchone()

    if not result:
        cursor.close()
        raise ValueError("Task not found")

    title, author_name = result
    cursor.close()

    # TinyDBから翻訳データを取得
    Task = tinydb.Query()
    tinydb_result = jsondb.get(Task.task_id == task_id)
    jsondb.close()
    if not tinydb_result or 'translations' not in tinydb_result:
        raise Exception(f"No translated data found for task_id={task_id}")

    translations = tinydb_result['translations']

    # CSSファイルを読み込む
    script_dir = os.path.dirname(os.path.abspath(__file__))
    css_path = os.path.join(script_dir, 'epub.css')
    with open(css_path, 'r', encoding='utf-8') as f:
        css_content = f.read()

    book = epub.EpubBook()
    book.set_identifier(task_id)
    book.set_title(title)
    book.set_language('ja')
    book.add_author(author_name)
    book.set_direction('rtl')

    # CSSを追加
    css_item = epub.EpubItem(
        uid='style',
        file_name='style/epub.css',
        media_type='text/css',
        content=css_content.encode('utf-8')
    )
    book.add_item(css_item)

    # フォントファイルが存在すれば埋め込む
    font_path = os.path.join(script_dir, font_file)
    if os.path.exists(font_path):
        with open(font_path, 'rb') as f:
            font_content = f.read()
        font_item = epub.EpubItem(
            uid='font-main',
            file_name=font_file,
            media_type='application/font-sfnt',
            content=font_content
        )
        book.add_item(font_item)

    # カバー画像をダウンロードして追加
    image_path = download_image('https://picsum.photos/768/1024', temp_dir)
    if image_path:
        with open(image_path, 'rb') as f:
            image_content = f.read()
        ext = os.path.splitext(image_path)[1].lower()
        book.set_cover(f'images/cover{ext}', image_content)

    # 翻訳テキストをHTMLに変換
    paragraphs = []
    for item in translations:
        translated = item.get('translation', '').lstrip() if isinstance(item, dict) else ''
        if translated:
            escaped = translated.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            paragraphs.append(f'<p>{escaped}</p>')

    title_escaped = title.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    chapter_html = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<!DOCTYPE html>'
        '<html xmlns="http://www.w3.org/1999/xhtml"'
        ' xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="ja">'
        #'<head><meta charset="utf-8"/>'
        '<head>'
        '<meta http-equiv="content-type" content="text/html; charset=UTF-8"/>'
        f'<title>{title_escaped}</title>'
        '<link rel="stylesheet" type="text/css" href="../style/epub.css"/>'
        '</head>'
        f'<body><h1>{title_escaped}</h1>'
        + ''.join(paragraphs)
        + '</body></html>'
    )

    chapter = epub.EpubHtml(title=title, file_name='chapter1.xhtml', lang='ja')
    chapter.content = chapter_html.encode('utf-8')
    chapter.add_item(css_item)
    book.add_item(chapter)

    book.toc = (epub.Link('chapter1.xhtml', title, 'chapter1'),)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ['nav', chapter]

    epub_path = os.path.join(temp_dir, f"{title}.epub")
    epub.write_epub(epub_path, book)
    logging.info(f"ePubファイルを生成しました: {epub_path}")

    return epub_path, title, author_name


@app.route('/send_epub/<string:task_id>', methods=['POST'])
def build_markdown(task_id):
    temp_dir = tempfile.mkdtemp()
    try:
        epub_path, title, author_name = generate_epub(task_id, temp_dir)
        sender.send_email(MAIL_TO, epub_path, MAIL_FROM)
        return jsonify({"message": "ePub file created"}), 200
    except ValueError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        logging.error(f"Error generating ePub: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        # テンポラリディレクトリごと削除
        shutil.rmtree(temp_dir, ignore_errors=True)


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
    # タスクをデータベースに挿入
    insert_query = """
    INSERT INTO task_queue (task_order, task_id, external_key, nickname, url, status, title, author, scrape_method, created_at, updated_at, error)
    VALUES ((SELECT COALESCE(MAX(task_order), 0) + 1 FROM task_queue), -- task_order
        ?, -- task_id
        ?, -- external_key
        ?, -- nickname
        ?, -- url
        0, -- status
        ?, -- title
        ?, -- author
        0, -- scrape_method
        CURRENT_TIMESTAMP, -- created_at
        CURRENT_TIMESTAMP, -- updated_at
        NULL -- error
    )
    """
    try:
        task_id = str(uuid.uuid4())
        nickname = "-".join(coolname.generate(2))
        db.execute(insert_query,
                   (task_id, external_key, nickname, text_url, title, author))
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

    # タスクをデータベースに挿入
    insert_query = """
    INSERT INTO task_queue (task_order, task_id, nickname, author, title, synopsis, url, content, status, created_at, updated_at, scrape_method, error)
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
        NULL -- error
    )
    """
    try:
        db = get_db()
        task_id = str(uuid.uuid4())
        nickname = "-".join(coolname.generate(2))
        db.execute(insert_query, (task_id, nickname, author, title, synopsis, url, content))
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
    db = get_db()
    query = """SELECT tq.*
            FROM task_queue tq
            ORDER BY tq.task_order DESC"""
    cursor = db.execute(query)
    rows = cursor.fetchall()
    cursor.close()
    db.close()
    return jsonify([dict(row) for row in rows]), 200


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
    """テキストを翻訳するエンドポイント"""
    data = request.json
    text = data.get('text')
    target_language = data.get('target_language', 'en')
    response = httpx.post(
        'http://localhost:8000/translate-raw',
        content=text,
        headers={"Content-Type": "text/plain"},
        timeout=600.0,
    )
    jsonresponse = json.loads(response.text)
    translation = jsonresponse['translation']
    return jsonify({"translated_text": translation}), 200

    if not text:
        return jsonify({"error": "text is required"}), 400

    try:
        translated_text = markdown.translate_text(text, target_language)
        return jsonify({"translated_text": translated_text}), 200
    except Exception as e:
        logging.error(f"Translation error: {e}")
        return jsonify({"error": "Failed to translate text"}), 500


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
