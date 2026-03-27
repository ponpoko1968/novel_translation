import sqlite3
import logging
from time import sleep
from logging import getLogger
from datetime import datetime, timezone
import httpx
from tinydb import TinyDB, Query
import traceback
import os
from typing import Dict, Any

from vllm import LLM, SamplingParams
from translation_task import prompt, STAGES, detect_repetition, split_and_translate

# グローバルモデルインスタンス
llm: LLM = None
llm_name = "pfnet/plamo-2-translate"


def load_model():
    """vLLMモデルをロードする"""
    global llm
    logger = getLogger("runner")
    logger.info(f"モデルをロード中: {llm_name}")
    llm = LLM(
        model=llm_name,
        trust_remote_code=True,
        dtype="bfloat16",
    )
    logger.info("モデルのロード完了")


def translate_with_retry(src_text: str, max_tokens: int = 4096) -> Dict[str, Any]:
    """テキストを翻訳する（繰り返し検知によるリトライあり）"""
    global llm
    logger = getLogger("runner")
    _prompt = prompt.format(text=src_text)
    last = {"text": "", "metrics": {}}

    for i, s in enumerate(STAGES, start=1):
        sampling_params = SamplingParams(
            temperature=s["temp"],
            top_p=s["top_p"],
            repetition_penalty=s["rep"],
            max_tokens=max_tokens,
            stop=["<|plamo:op|>"],
        )
        outputs = llm.generate([_prompt], sampling_params)
        text = outputs[0].outputs[0].text.strip()

        bad, metrics = detect_repetition(text)
        last = {"text": text, "stage": str(i), "params": s, "metrics": metrics}
        if not bad:
            return last
        else:
            logger.info(f'retry {i}')

    return last


def translate_from_url(url: str):
    logger = getLogger("runner")
    result = httpx.get(url)
    if not result.is_redirect:
        logger.error(f"URL is not reachable: {url}")
        raise Exception(f"URL is not redirect: {url}")
    text = httpx.get(url, follow_redirects=True).text
    segments = split_and_translate(text, translate_with_retry, logger)
    yield (len(segments), len(segments))
    return segments


def translate(text: str):
    logger = getLogger("runner")
    segments = split_and_translate(text, translate_with_retry, logger)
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
                    progress, total = next(g)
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

    # vLLMモデルをロード
    load_model()

    args = parse_args()
    main_loop(args.db_path, args.json_db_path)
    logger.info('finished.')


if __name__ == '__main__':
    main()
