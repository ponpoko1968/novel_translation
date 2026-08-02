import re
import sqlite3
import logging
from time import sleep
from logging import getLogger
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import httpx
import json
from tinydb import TinyDB, Query
import traceback
import os
import nltk
from nltk.tokenize import word_tokenize
from readability import Document
from bs4 import BeautifulSoup
import sender as sender_module

nltk.download('punkt', quiet=True)
nltk.download('punkt_tab', quiet=True)

# 環境変数から翻訳サーバーのホストを取得
TRANSLATE_SERVER_HOST = os.getenv('TRANSLATE_SERVER_HOST', 'localhost:8000')
TRANSLATE_PROTOCOL = os.getenv('COMPOSE_PROFILES','translation_server')  # 'openai' or 'translation_server'

if TRANSLATE_PROTOCOL == 'gemma4-26b':
    MAX_TOKENS = 8192 # Gemma 4 26Bのコンテキストサイズに合わせる
else:
    MAX_TOKENS = 500 # チャンクの最大トークン数（モデルのコンテキストサイズに合わせて調整）

# 翻訳完了後のメール送信先
MAIL_TO = os.getenv('MAIL', None)
MAIL_FROM = os.getenv('FROM', 'sender@example.com')

# --- 生成 + 段階リトライのステージ設定 ---
STAGES = [
    dict(temp=0.5, top_p=0.9, rep=1.05, rep_ctx=128),
    dict(temp=0.4, top_p=0.8, rep=1.12, rep_ctx=256),
    dict(temp=0.3, top_p=0.7, rep=1.20, rep_ctx=512),
]

# --- 繰り返し検知（軽量） ---
_sentence_splitter = re.compile(r'(?<=[.!?。！？])\s+')


def detect_repetition(
        text: str,
        max_dup_sent_ratio: float = 0.3,
        max_top_trigram_ratio: float = 0.06,
        min_type_token_ratio: float = 0.25) -> Tuple[bool, Dict[str, Any]]:
    sents = [s.strip() for s in _sentence_splitter.split(text) if s.strip()]
    dup_ratio = 0.0 if not sents else 1.0 - (len(set(sents)) / len(sents))

    toks = text.split()
    ttr = len(set(toks)) / max(1, len(toks))

    has_run = re.search(r'(.{8,}?)\1{2,}', text) is not None  # 8文字以上の塊×3連続

    bad = (dup_ratio >= max_dup_sent_ratio
           or ttr < min_type_token_ratio or has_run)
    return bad, {
        "dup_sentence_ratio": round(dup_ratio, 3),
        "type_token_ratio": round(ttr, 3),
        "has_consecutive_run": has_run,
    }


def integrate_string(str_list: List[str], max_token_len: int) -> List[List[str]]:
    """
    トークン長が max_token_len を超えないように、
    str_list を順番にまとめてリストのリストとして返す。
    """
    integrated = []
    current_group: List[str] = []
    current_len = 0

    for s in str_list:
        token_len = len(word_tokenize(s))
        if current_len + token_len > max_token_len and current_group:
            integrated.append(current_group)
            current_group = [s + '\n\n']
            current_len = token_len
        else:
            current_group.append(s + '\n\n')
            current_len += token_len

    if current_group:
        integrated.append(current_group)

    return integrated


def translate_chunk_with_retry(database_path: str, chunk_text: str) -> tuple[str|None, Dict[str, Any]|None]:
    """1チャンクをリトライしながら翻訳する"""
    logger = getLogger("runner")
    last_translation = ""
    for i, stage in enumerate(STAGES, start=1):
        if TRANSLATE_PROTOCOL == 'gemma4-26b': 
            response = httpx.post(
                f'http://{TRANSLATE_SERVER_HOST}/v1/responses',
                headers={"Content-Type": "application/json",
                         #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                         },
                json={
                    "model": "gemma4-26b-a4b-nvfp4",
                    "input": f"あなたは優秀な英日翻訳者・編集者です。\n以下の英文小説を日本語に翻訳してください。\n---\n{chunk_text}",
                    "background": True,
                    "temperature": stage["temp"],
                    #"top_p": stage["top_p"],
                    #"frequency_penalty": stage["rep"],
                    #"presence_penalty": stage["rep"],
                    "max_completion_tokens": 32768,
                },
                timeout=1200.0,
            )
            while True:
                sleep(5) # ポーリング間隔
                update_queue(database_path)  # キューのURL更新をチェック
                result_response = httpx.get(
                    f'http://{TRANSLATE_SERVER_HOST}/v1/responses/{response.json()["id"]}',
                    headers={"Content-Type": "application/json",
                             #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                             },
                    timeout=1200.0,
                )
                if result_response.status_code != 200:
                    logger.error(f"翻訳サーバーエラー: {result_response.status_code} {result_response.text}")
                    break
                if result_response.is_error:
                    logger.error(f"翻訳サーバーエラー: {result_response.status_code} {result_response.text}")
                    break
                logger.debug(f"Checking response: {json.dumps(result_response.json().get("status"), ensure_ascii=False, indent=2)}")
                if result_response.json().get("status") == "completed":
                    break
                if result_response.json().get("status") == "incomplete":
                    return last_translation, {"Error": "Incomplete response from translation server"}
            last_translation = result_response.json()["output"][0]["content"][0]["text"]
            bad, metrics = detect_repetition(last_translation)
            if not bad:
                return last_translation, None
            logger.warning(f"繰り返し検知 ステージ{i}, リトライ: {metrics}")
        elif TRANSLATE_PROTOCOL == 'plamo-translate':
            response = httpx.post(
                f'http://{TRANSLATE_SERVER_HOST}/v1/responses',
                headers={"Content-Type": "application/json",
                         #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                         },
                json={
                    "model": "plamo-2-translate",
                    "input": f"<|plamo:op|>dataset\ntranslation\n<|plamo:op|>input lang=English\n{chunk_text}\n<|plamo:op|>output lang=Japanese",
                    "background": True,
                    "temperature": stage["temp"],
                    "stop": ["<|plamo:op|>"],
                    #"top_p": stage["top_p"],
                    #"frequency_penalty": stage["rep"],
                    #"presence_penalty": stage["rep"],
                },
                timeout=1200.0,
            )
            while True:
                sleep(5) # ポーリング間隔
                update_queue(database_path)  # キューのURL更新をチェック
                result_response = httpx.get(
                    f'http://{TRANSLATE_SERVER_HOST}/v1/responses/{response.json()["id"]}',
                    headers={"Content-Type": "application/json",
                             #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                             },
                    timeout=1200.0,
                )
                if result_response.status_code != 200:
                    logger.error(f"翻訳サーバーエラー: {result_response.status_code} {result_response.text}")
                    break
                if result_response.is_error:
                    logger.error(f"翻訳サーバーエラー: {result_response.status_code} {result_response.text}")
                    break
                logger.debug(f"Checking response: {json.dumps(result_response.json().get("status"), ensure_ascii=False, indent=2)}")
                if result_response.json().get("status") == "completed":
                    break
                if result_response.json().get("status") == "incomplete":
                    return last_translation, {"Error": "Incomplete response from translation server"}
            last_translation = result_response.json()["output"][0]["content"][0]["text"]
            bad, metrics = detect_repetition(last_translation)
            if not bad:
                return last_translation, None
            logger.warning(f"繰り返し検知 ステージ{i}, リトライ: {metrics}")

        else:   
            response = httpx.post(
                f'http://{TRANSLATE_SERVER_HOST}/translate-text',
                json={
                    "text": chunk_text,
                    "temp": stage["temp"],
                    "top_p": stage["top_p"],
                    "rep": stage["rep"],
                    "rep_ctx": stage["rep_ctx"],
                },
                timeout=1200.0,
            )
            last_translation = response.json()["translation"]
            bad, metrics = detect_repetition(last_translation)
            if not bad:
                return last_translation, None
            logger.info(f"繰り返し検知 ステージ{i}, リトライ: {metrics}")
    return last_translation, None  # 全段階NGでも最後の結果を返す


def test_connection():
    """翻訳サーバーへの接続をテストする"""
    logger = getLogger("runner")
    try:
        test_url = f'http://{TRANSLATE_SERVER_HOST}/translate-raw'
        logger.info(f"Testing connection to {test_url}")
        response = httpx.post(test_url,
                              content="test".encode('utf-8'),
                              headers={"Content-Type": "text/plain"},
                              timeout=10.0)
        logger.info(f"Connection test successful: {response.status_code}")
        return True
    except Exception as e:
        logger.error(f"Connection test failed: {e}")
        return False


def translate_from_url(database_path: str, url: str):
    logger = getLogger("runner")
    logger.debug(f"url={url}")
    result = httpx.get(url)
    response = httpx.get(url, follow_redirects=True)
    content_type = response.headers.get('content-type', '')

    if 'text/html' in content_type:
        doc = Document(response.text)
        summary_html = doc.summary()
        soup = BeautifulSoup(summary_html, 'html.parser')
        text = soup.get_text(separator='\n\n')
        page_title = doc.title()
        logger.info(f"HTMLから本文を抽出しました: {page_title}")
    else:
        text = response.text
        page_title = None

    paragraphs = re.split(r'(?:\r?\n){2,}', text)
    chunks = integrate_string(paragraphs, MAX_TOKENS)
    total = len(chunks)
    logger.info(f"段落数: {len(paragraphs)}, チャンク数: {total}")

    yield (0, total, page_title)

    segments = []
    for i, group in enumerate(chunks):
        chunk_text = '\n\n'.join(group)
        translation, error = translate_chunk_with_retry(database_path, chunk_text)
        segments.append({"original": chunk_text, "translation": translation, "error": error})
        if error:
            logger.error(f"チャンク {i + 1}/{total} 翻訳エラー: {error}")
            raise Exception(f"翻訳サーバーからの不完全な応答が検出されました。チャンク {i + 1}/{total} の翻訳が不完全です。")
        logger.info(f"チャンク {i + 1}/{total} 翻訳完了")
        yield (i + 1, total, page_title)
    return segments


def translate(database_path: str, text: str):
    logger = getLogger("runner")
    paragraphs = re.split(r'(?:\r?\n){2,}', text)
    chunks = integrate_string(paragraphs, MAX_TOKENS) 
    total = len(chunks)
    logger.info(f"段落数: {len(paragraphs)}, チャンク数: {total}")

    segments = []
    for i, group in enumerate(chunks):
        chunk_text = '\n\n'.join(group)
        translation, error = translate_chunk_with_retry(database_path, chunk_text)
        segments.append({"original": chunk_text, "translation": translation, "error": error})
        if error:
            logger.error(f"チャンク {i + 1}/{total} 翻訳エラー: {error}")
            raise Exception(f"翻訳サーバーからの不完全な応答が検出されました。チャンク {i + 1}/{total} の翻訳が不完全です。")
        logger.info(f"チャンク {i + 1}/{total} 翻訳完了")
        yield (i + 1, total, None)
    return segments

def retrieve_from_url(url: str) -> tuple[str|None, str|None]:
    """指定されたURLからテキストを取得する"""
    logger = getLogger("runner")
    response = httpx.get(url, follow_redirects=True)
    content_type = response.headers.get('content-type', '')

    if 'text/html' in content_type:
        doc = Document(response.text)
        summary_html = doc.summary()
        soup = BeautifulSoup(summary_html, 'html.parser')
        text = soup.get_text(separator='\n\n')
        page_title = doc.title()
        logger.info(f"HTMLから本文を抽出しました: {page_title}")
    else:
        text = response.text
        page_title = None

    return (page_title, text)

def update_queue(database_path: str):
    """URLから内容を取得してキューを更新する"""
    conn = sqlite3.connect(database_path)
    cursor = conn.cursor()
    cursor.execute('SELECT task_id, url FROM task_queue WHERE status=0 AND content IS NULL AND url IS NOT NULL AND scrape_method = 0 ORDER BY task_order ASC')
    row = cursor.fetchone()
    task_id = row[0] if row is not None else None
    url = row[1] if row is not None else None
    cursor.close()
    conn.close()
    if task_id is not None and url is not None:
        page_title, content = retrieve_from_url(url)
        conn = sqlite3.connect(database_path)
        conn.execute(
            'UPDATE task_queue SET content=?, title=?, updated_at=current_timestamp WHERE task_id=?', (content, page_title, task_id))
        conn.commit()
        conn.close()
        logger = getLogger("runner")
        logger.info(f"Task {task_id} content updated from URL: {url}")

def check_queue(database_path: str, tinydb_path: str):
    logger = getLogger("runner")
    conn = sqlite3.connect(database_path)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT task_id,url,nickname,title, content, scrape_method FROM task_queue WHERE status=0 AND content IS NOT NULL order by task_order asc')
    row = cursor.fetchone()

    cursor.close()
    conn.close()
    conn = None
    if row is None:
        return
    else:
        task_id = row[0] if row is not None else None
        url = row[1] if row is not None else None
        nickname = row[2] if row is not None else None
        title = row[3] if row is not None else None
        content = row[4] if row is not None else None
        scrape_method = row[5] if row is not None else None
        logger.info(f"Task found: {nickname} - {title} ({url})")
        conn = sqlite3.connect(database_path)
        conn.execute(
            'UPDATE task_queue SET status=100, updated_at=current_timestamp WHERE task_id=?', (task_id,))
        conn.commit()
        conn.close()
        conn = None

        try:
            if content is not None:
                g = translate(database_path, content)

            try:
                while True:
                    conn = sqlite3.connect(database_path)
                    progress, total, page_title = next(g)
                    if page_title:
                        conn.execute(
                            'UPDATE task_queue SET status=100, progress=?, total=?, title=?, updated_at=current_timestamp WHERE task_id=?',
                            (progress, total, page_title, task_id))
                    else:
                        conn.execute(
                            'UPDATE task_queue SET status=100, progress=?, total=?, updated_at=current_timestamp WHERE task_id=?',
                            (progress, total, task_id))
                    conn.commit()
                    conn.close()

            except StopIteration as e:
                if conn is not None:
                    conn.close()
                conn = sqlite3.connect(database_path)
                logger.info(f"Translation completed: {len(e.value)} segments.")
                result = e.value
                jsondb = TinyDB(tinydb_path)
                jsondb.insert({'url': url, 'nickname': nickname, 'task_id': task_id, 'title': title, 'translations': result, 'created_at': datetime.now(timezone.utc).isoformat()})
                jsondb.close()
                conn.execute(
                    'UPDATE task_queue SET status=200, updated_at=current_timestamp WHERE task_id=?', (task_id,))
                conn.commit()
                conn.close()

                if MAIL_TO:
                    try:
                        from epub_builder import generate_and_send_epub
                        generate_and_send_epub(task_id, database_path, tinydb_path, MAIL_TO, MAIL_FROM)
                    except Exception as epub_err:
                        logger.error(f"ePub生成・メール送信エラー: {epub_err}")

        except Exception as e:
            logger.error(f"Error processing task {row[2]}: {e}")
            traceback.print_exc()
            if conn is not None:
                conn.close()
            conn = sqlite3.connect(database_path)
            conn.execute(
                    'UPDATE task_queue SET status=500, updated_at=current_timestamp, error = ? WHERE task_id=?', (str(e), row[0]))
            conn.commit()
            conn.close()
            return
        if conn is not None:
            conn.close()
        logger.info(f"Task {row[2]} completed.")


def main_loop(database_path: str, tinydb_path: str):
    logger = getLogger("runner")
    try:
        while True:
            sleep(1)
            _ = sender_module.get_credential()  # 認証情報の更新をチェック
            update_queue(database_path)  # キューのURL更新をチェック
            check_queue(database_path, tinydb_path)
    except KeyboardInterrupt:
        logger.info('exit by KeyboardInterrupt')
        return 0
    except Exception as e:
        logger.error(f'exit by {e.__class__.__name__}: {e} {traceback.format_exc()}')
        return -1


def parse_args():
    import argparse
    parser = argparse.ArgumentParser(description='Task Queue Runner')
    parser.add_argument('db_path', type=str, default='database.db',
                        help='Path to the SQLite database file')
    parser.add_argument('json_db_path', type=str, default='database.json',
                        help='Path to the TinyDB database file')
    return parser.parse_args()


def main():
    logger = getLogger("runner")
    logger.setLevel(os.getenv('LOG_LEVEL', 'INFO').upper())
    # ハンドラーの追加
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        '%(asctime)s %(levelname)s %(name)s %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.info('started.')
    logger.info(f"Using translation server at: {TRANSLATE_SERVER_HOST} with protocol: {TRANSLATE_PROTOCOL}")
    # 翻訳サーバーへの接続をテスト
    if not test_connection():
        logger.warning("翻訳サーバーへの接続に失敗しました。サーバーが起動しているか確認してください。")
        logger.warning(f"接続先: http://{TRANSLATE_SERVER_HOST}")
    else:
        logger.info("翻訳サーバーへの接続に成功しました。")

    args = parse_args()
    main_loop(args.db_path, args.json_db_path)
    logger.info('finished.')


if __name__ == '__main__':
    main()
