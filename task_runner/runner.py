import sqlite3
import logging
from time import sleep
from logging import getLogger
from datetime import datetime,timezone
import httpx
import json
from tinydb import TinyDB, Query
import traceback
import os

# 環境変数から翻訳サーバーのホストを取得
TRANSLATE_SERVER_HOST = os.getenv('EXTERNAL_HOST', 'localhost:8000')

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



def translate_from_url(url: str):
    logger = getLogger("runner")
    result = httpx.get(url)
    if not result.is_redirect:
        logger.error(f"URL is not reachable: {url}")
        raise Exception(f"URL is not redirect: {url}")
    text = httpx.get(url, follow_redirects=True).text
    response = httpx.post(f'http://{TRANSLATE_SERVER_HOST}/translate-text',
                          content=text.encode('utf-8'),
                          headers={"Content-Type": "text/plain"},
                          timeout=600.0,
                          )
    segments = response.json()['segments']
    yield (len(segments), len(segments))
    return segments


def translate(text: str):
    response = httpx.post(f'http://{TRANSLATE_SERVER_HOST}/translate-text',
                          content=text.encode('utf-8'),
                          headers={"Content-Type": "text/plain"},
                          timeout=600.0,
                          )
    segments = response.json()['segments']
    yield (len(segments), len(segments))
    return segments


def check_queue(database_path: str, tinydb_path: str):
    logger = getLogger("runner")
    conn = sqlite3.connect(database_path)
    cursor = conn.cursor()
    cursor.execute(
        'SELECT task_id,url,nickname,title, content, scrape_method FROM task_queue WHERE status=0 order by task_order asc')
    row = cursor.fetchone()

    cursor.close()
    conn.close()
    conn = None
    if row is None:
        logger.debug("No tasks in the queue.")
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
            if scrape_method == 0:
                g = translate_from_url(url)
            elif scrape_method == 1:
                g = translate(content)
            else:
                raise Exception(f"Unknown scrape_method: {scrape_method}")
            try:
                while True:
                    conn = sqlite3.connect(database_path)
                    progress,total = next(g)
                    conn.execute(
                        'UPDATE task_queue SET status=100, progress=?, total=?, updated_at=current_timestamp WHERE task_id=?', (progress, total, task_id))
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
            check_queue(database_path, tinydb_path)
            pass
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
    parser.add_argument('--model', type=str, default=os.environ.get('MODEL_TYPE', MODEL_PLAMO),
                        choices=list(MODEL_NAMES.keys()),
                        help=f'使用するモデルタイプ (default: {MODEL_PLAMO})')
    return parser.parse_args()


def main():
    logger = getLogger("runner")
    logger.setLevel(logging.INFO)
    # ハンドラーの追加
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        '%(asctime)s %(levelname)s %(name)s %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.info('started.')

    # 翻訳サーバーへの接続をテスト
    if not test_connection():
        logger.error("翻訳サーバーへの接続に失敗しました。サーバーが起動しているか確認してください。")
        logger.error(f"接続先: http://{TRANSLATE_SERVER_HOST}")
        return -1
    else:
        logger.info("翻訳サーバーへの接続に成功しました。")

    args = parse_args()

    # vLLMモデルをロード（モデルタイプに応じた翻訳関数も初期化）
    load_model(args.model)

    main_loop(args.db_path, args.json_db_path)
    logger.info('finished.')


if __name__ == '__main__':
    main()
