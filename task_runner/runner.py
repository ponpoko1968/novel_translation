import re
import sqlite3
import logging
from time import sleep, monotonic
from urllib.parse import urlparse
from logging import getLogger
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple
import httpx
import json
from tinydb import TinyDB, Query
import traceback
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
import nltk
from nltk.tokenize import word_tokenize
from nltk.tokenize.punkt import PunktTokenizer
from readability import Document
from bs4 import BeautifulSoup
import openai
from openai import OpenAI

nltk.download('punkt', quiet=True)
nltk.download('punkt_tab', quiet=True)

# 長すぎる段落を文単位で分割するための文分割器（元のテキスト上の位置を得るために使う）
_punkt_tokenizer = PunktTokenizer('english')

# 段落の区切り（空白文字だけの行も空行として扱う）
PARAGRAPH_SEPARATOR = re.compile(r'\r?\n(?:[ \t]*\r?\n)+')

# 外部のLLMプロバイダー（OpenAI API互換）のAPIキー。翻訳・要約の両方のリクエストに付ける
# （ローカルのvLLM・SGLangはキーを検証しないため、付けても影響はない）
LLM_PROVIDER_API_KEY = os.getenv('LLM_PROVIDER_API_KEY') or None

# 翻訳に使うOpenAI API互換サーバーのURL（例: https://api.router.hello.ai/v1）。
# 指定するとchat completions APIで翻訳する。未指定ならローカルの plamo-translate サービスを使う
TRANSLATE_API_URL = (os.getenv('TRANSLATE_API_URL') or '').rstrip('/') or None
TRANSLATE_MODEL = os.getenv('TRANSLATE_MODEL') or 'plamo-3-translate'
# repetition_penalty はOpenAI APIの標準パラメータではないため、受け付けるプロバイダーでのみ送る
TRANSLATE_USE_REPETITION_PENALTY = (os.getenv('TRANSLATE_USE_REPETITION_PENALTY') or '').lower() in ('1', 'true', 'yes')

# 環境変数から翻訳サーバーのホストを取得（ローカルの plamo-translate を使う場合）
TRANSLATE_SERVER_HOST = os.getenv('TRANSLATE_SERVER_HOST', 'localhost:8000')
# 'openai': 外部プロバイダー（chat completions）、'plamo-translate': ローカルの plamo-translate サービス（vLLM, Responses API）
TRANSLATE_PROTOCOL = 'openai' if TRANSLATE_API_URL else 'plamo-translate'

MAX_TOKENS = 500 # チャンクの最大トークン数（モデルのコンテキストサイズに合わせて調整）

# チャンクの同時翻訳数（vLLM系はサーバー側でバッチ処理できるため並列化する）
# サーバー側の --max-num-seqs 以上にしても待たされるだけなので揃えておく
TRANSLATE_CONCURRENCY = max(1, int(os.getenv('TRANSLATE_CONCURRENCY') or '4'))

# あらすじ生成用のOpenAI API互換サーバー
SUMMARY_SERVER_URL = os.getenv('SUMMARY_SERVER_URL', 'http://localhost:8003/v1')
SUMMARY_MODEL = os.getenv('SUMMARY_MODEL') or None  # 未指定時はサーバーの先頭のモデルを使う
SUMMARY_MAX_INPUT_CHARS = int(os.getenv('SUMMARY_MAX_INPUT_CHARS') or '30000')  # 要約に渡す本文の最大文字数
# 思考型モデルに渡す reasoning_effort（none/minimal/low/medium/high/xhigh）。
# 指定すると chat_template_kwargs による thinking の無効化（Qwen系向け）の代わりにこちらを送る
SUMMARY_REASONING_EFFORT = os.getenv('SUMMARY_REASONING_EFFORT') or None
SUMMARY_API_KEY = LLM_PROVIDER_API_KEY or os.getenv('SUMMARY_API_KEY') or 'dummy'

# あらすじ生成に失敗したタスク（毎秒リトライし続けないよう記録しておく）
_synopsis_failed_tasks: set[str] = set()

# --- 生成 + 段階リトライのステージ設定 ---
# plamo_rep: plamo-translate(vLLM)に渡す repetition_penalty。
#   plamo-3-translate-8b は "Pleeeease!" のような原文で「ぃぃぃ…」を出力上限まで繰り返すことがある。
#   1.2で暴走は1割程度に減り、1.3では発生しなかった（1.3以上は言い回しが変わり始めるため初回は1.2にする）
STAGES = [
    dict(temp=0.5, top_p=0.9, rep=1.05, rep_ctx=128, plamo_rep=1.2),
    dict(temp=0.4, top_p=0.8, rep=1.12, rep_ctx=256, plamo_rep=1.3),
    dict(temp=0.3, top_p=0.7, rep=1.20, rep_ctx=512, plamo_rep=1.4),
]
# 1チャンク(最大500トークン)の訳文はこれで足りる。暴走時に早く打ち切るための上限
PLAMO_MAX_OUTPUT_TOKENS = int(os.getenv('PLAMO_MAX_OUTPUT_TOKENS') or '2000')

# タスクごとの用語集テーブル（api/task_ddl.sql と同じ定義）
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

USER_AGENT="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"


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


def _group_spans(text: str, spans, max_token_len: int) -> List[str]:
    """text 上の連続する区間 spans を、トークン長が max_token_len を超えないようにまとめて切り出す"""
    pieces = []
    start = end = None
    current_len = 0
    for span_start, span_end in spans:
        token_len = len(word_tokenize(text[span_start:span_end]))
        if start is not None and current_len + token_len > max_token_len:
            pieces.append(text[start:end])
            start = None
            current_len = 0
        if start is None:
            start = span_start
        end = span_end
        current_len += token_len
    if start is not None:
        pieces.append(text[start:end])
    return pieces


def split_long_paragraph(paragraph: str, max_token_len: int) -> List[str]:
    """max_token_len を超える段落を文の区切りで分割する（1文で超える場合は語の区切りで分割する）"""
    pieces = []
    for piece in _group_spans(paragraph, _punkt_tokenizer.span_tokenize(paragraph), max_token_len):
        if len(word_tokenize(piece)) > max_token_len:
            word_spans = [m.span() for m in re.finditer(r'\S+', piece)]
            pieces.extend(_group_spans(piece, word_spans, max_token_len))
        else:
            pieces.append(piece)
    return pieces


def integrate_string(str_list: List[str], max_token_len: int) -> List[List[str]]:
    """
    トークン長が max_token_len を超えないように、
    str_list を順番にまとめてリストのリストとして返す。
    1段落で max_token_len を超える場合は、文の区切りで分割してからまとめる。
    """
    integrated = []
    current_group: List[str] = []
    current_len = 0

    for paragraph in str_list:
        paragraph_len = len(word_tokenize(paragraph))
        if paragraph_len > max_token_len:
            pieces = [(p, len(word_tokenize(p))) for p in split_long_paragraph(paragraph, max_token_len)]
        else:
            pieces = [(paragraph, paragraph_len)]

        for s, token_len in pieces:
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


def load_glossary(database_path: str, task_id: str) -> List[Dict[str, str]]:
    """タスクに指定された用語集を指定順で読み込む"""
    conn = sqlite3.connect(database_path)
    try:
        conn.executescript(GLOSSARY_DDL)  # 古いデータベースではテーブルが無いことがある
        rows = conn.execute(
            'SELECT source, target FROM task_glossary WHERE task_id=? ORDER BY sort_order, id',
            (task_id,)).fetchall()
    finally:
        conn.close()
    return [{"source": source, "target": target} for source, target in rows]


def ensure_skip_translation_column(database_path: str):
    """既存のデータベースに skip_translation 列が無ければ追加する（api/task_ddl.sql と同じ定義）"""
    conn = sqlite3.connect(database_path)
    try:
        columns = [row[1] for row in conn.execute("PRAGMA table_info(task_queue)")]
        if columns and 'skip_translation' not in columns:
            conn.execute("ALTER TABLE task_queue ADD COLUMN skip_translation INTEGER NOT NULL DEFAULT 0")
            conn.commit()
    finally:
        conn.close()


def keep_original(text: str) -> List[Dict[str, Any]]:
    """翻訳しないタスク用に、翻訳時と同じ単位で本文を区切り、訳文の代わりに原文を入れた結果を返す。
    Web UI・EPUB・Markdown は translation を本文として表示するため、原文をそのまま入れておく"""
    paragraphs = PARAGRAPH_SEPARATOR.split(text)
    chunks = integrate_string(paragraphs, MAX_TOKENS)
    texts = ['\n\n'.join(group) for group in chunks]
    return [{"original": t, "translation": t, "error": None} for t in texts]


def glossary_for_chunk(glossary: List[Dict[str, str]], chunk_text: str) -> List[Dict[str, str]]:
    """チャンクに原語が出現する用語だけに絞り込む（大文字小文字は区別しない）。
    無関係な用語を渡さないことで、入力トークンを節約し誤適用を防ぐ。"""
    lowered = chunk_text.casefold()
    return [entry for entry in glossary if entry["source"].casefold() in lowered]


def translate_chunk_with_retry(database_path: str, chunk_text: str,
                               glossary: List[Dict[str, str]]|None = None) -> tuple[str|None, Dict[str, Any]|None]:
    """1チャンクをリトライしながら翻訳する。glossary は plamo-translate の用語集として渡す"""
    logger = getLogger("runner")
    chunk_glossary = glossary_for_chunk(glossary or [], chunk_text)
    chat_template_kwargs: Dict[str, Any] = {"source_lang": "en", "target_lang": "ja"}
    if chunk_glossary:
        chat_template_kwargs["glossary"] = chunk_glossary
    last_translation = ""
    incomplete = False
    if not chunk_text.strip():
        return "", None  # 空白のみの入力はplamo-3のチャットテンプレートがエラーにするため翻訳しない
    for i, stage in enumerate(STAGES, start=1):
        if TRANSLATE_PROTOCOL == 'plamo-translate':
            response = httpx.post(
                f'http://{TRANSLATE_SERVER_HOST}/v1/responses',
                headers={"Content-Type": "application/json",
                         #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                         },
                json={
                    "model": "plamo-3-translate",
                    "input": chunk_text,
                    "chat_template_kwargs": chat_template_kwargs,
                    "background": True,
                    "temperature": stage["temp"],
                    "repetition_penalty": stage["plamo_rep"],
                    "max_output_tokens": PLAMO_MAX_OUTPUT_TOKENS,
                    "stop": ["<|plamo:tag|>", "<|plamo:bos|>"],
                    #"top_p": stage["top_p"],
                    #"frequency_penalty": stage["rep"],
                    #"presence_penalty": stage["rep"],
                },
                timeout=1200.0,
            )
            while True:
                sleep(5) # ポーリング間隔
                if 'id' not in response.json():
                    logger.error(f"翻訳サーバーエラー: id not in response {response.status_code} {response.text} {len(chunk_text)}")
                    return last_translation, {"Error": "Invalid response from translation server"}
                result_response = httpx.get(
                    f'http://{TRANSLATE_SERVER_HOST}/v1/responses/{response.json()["id"]}',
                    headers={"Content-Type": "application/json",
                             #"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY', '')}"
                             },
                    timeout=1200.0,
                )
                if result_response.status_code != 200:
                    logger.error(f"翻訳サーバーエラー: status code not 200 {result_response.status_code} {result_response.text}")
                    break
                if result_response.is_error:
                    logger.error(f"翻訳サーバーエラー: is error {result_response.status_code} {result_response.text}")
                    break
                logger.debug(f"Checking response: {json.dumps(result_response.json().get("status"), ensure_ascii=False, indent=2)}")
                if result_response.json().get("status") == "completed":
                    break
                if result_response.json().get("status") == "incomplete":
                    break
            result = result_response.json()
            incomplete = result.get("status") == "incomplete"
            output = result.get("output") or []
            last_translation = output[0]["content"][0]["text"] if output else ""
            if incomplete:
                # 出力上限まで生成した＝繰り返しの暴走とみなし、ペナルティを強めて再試行する
                logger.warning(f"出力が上限に達しました ステージ{i}, リトライ: "
                               f"{result.get('incomplete_details')} 末尾={last_translation[-50:]!r}")
                continue
            bad, metrics = detect_repetition(last_translation)
            if not bad:
                return last_translation, None
            logger.warning(f"繰り返し検知 ステージ{i}, リトライ: {metrics}")

        elif TRANSLATE_PROTOCOL == 'openai':
            extra_body: Dict[str, Any] = {"chat_template_kwargs": chat_template_kwargs}
            if TRANSLATE_USE_REPETITION_PENALTY:
                extra_body["repetition_penalty"] = stage["plamo_rep"]
            try:
                completion = translate_client().chat.completions.create(
                    model=TRANSLATE_MODEL,
                    messages=[{"role": "user", "content": chunk_text}],
                    temperature=stage["temp"],
                    max_tokens=PLAMO_MAX_OUTPUT_TOKENS,
                    extra_body=extra_body,
                )
            except openai.APIError as e:
                logger.error(f"翻訳APIエラー: {e}")
                return last_translation, {"Error": f"翻訳APIエラー: {e}"}
            choice = completion.choices[0]
            last_translation = choice.message.content or ""
            incomplete = choice.finish_reason == "length"
            if incomplete:
                # 出力上限まで生成した＝繰り返しの暴走とみなし、温度を下げて再試行する
                logger.warning(f"出力が上限に達しました ステージ{i}, リトライ: 末尾={last_translation[-50:]!r}")
                continue
            bad, metrics = detect_repetition(last_translation)
            if not bad:
                return last_translation, None
            logger.warning(f"繰り返し検知 ステージ{i}, リトライ: {metrics}")

    if incomplete:
        logger.error(f"全ステージで出力が上限に達しました: {chunk_text[:100]!r}")
        return last_translation, {"Error": "Incomplete response from translation server"}
    return last_translation, None  # 全段階NGでも最後の結果を返す


_translate_client: OpenAI|None = None


def translate_client() -> OpenAI:
    """外部プロバイダーで翻訳するためのクライアント（スレッド間で共有する）"""
    global _translate_client
    if _translate_client is None:
        # 429や5xxはSDKが指数バックオフで再試行する
        _translate_client = OpenAI(base_url=TRANSLATE_API_URL, api_key=LLM_PROVIDER_API_KEY or 'dummy',
                                   timeout=600.0, max_retries=5)
    return _translate_client


def _auth_headers(api_key: str|None) -> Dict[str, str]:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def translate_server_url() -> str:
    """ログ表示用の翻訳サーバーのURL"""
    return TRANSLATE_API_URL or f'http://{TRANSLATE_SERVER_HOST}'


def check_translate_server() -> Tuple[bool, str]:
    """翻訳サーバーが使えるかを調べ、(稼働中か, 状態の説明) を返す"""
    try:
        if TRANSLATE_PROTOCOL == 'openai':
            # OpenAI API互換なのでモデル一覧の取得で稼働とAPIキーを確認する
            response = httpx.get(f'{TRANSLATE_API_URL}/models',
                                 headers=_auth_headers(LLM_PROVIDER_API_KEY), timeout=10.0)
        else:
            response = httpx.get(f'http://{TRANSLATE_SERVER_HOST}/health', timeout=5.0)
    except httpx.HTTPError as e:
        return False, f'{e.__class__.__name__}: {e}'
    return response.status_code == 200, f'HTTP {response.status_code}'


def check_summary_server() -> Tuple[bool, str]:
    """要約サーバーが使えるかを調べ、(稼働中か, 状態の説明) を返す"""
    try:
        # OpenAI API互換サーバーなのでモデル一覧の取得で稼働を確認する
        response = httpx.get(f'{SUMMARY_SERVER_URL.rstrip("/")}/models',
                             headers=_auth_headers(SUMMARY_API_KEY), timeout=10.0)
    except httpx.HTTPError as e:
        return False, f'{e.__class__.__name__}: {e}'
    return response.status_code == 200, f'HTTP {response.status_code}'


def test_connection():
    """翻訳サーバーへの接続をテストする"""
    logger = getLogger("runner")
    ok, detail = check_translate_server()
    if ok:
        logger.info(f"Connection test successful: {translate_server_url()}")
    else:
        logger.error(f"Connection test failed: {translate_server_url()} ({detail})")
    return ok


# サーバーが落ちているときにヘルスチェックを再試行する間隔（秒）
HEALTH_RETRY_INTERVAL = float(os.getenv('HEALTH_RETRY_INTERVAL') or '10')
# 外部プロバイダーのヘルスチェック間隔（秒）。メインループは毎秒ヘルスチェックするため、
# 外部プロバイダーにはこの間隔でだけ問い合わせ、それ以外は直前の結果を使う
EXTERNAL_HEALTH_CHECK_INTERVAL = float(os.getenv('EXTERNAL_HEALTH_CHECK_INTERVAL') or '60')
# 直前のヘルスチェック結果（状態が変わったときだけログを出すために保持する）
_last_server_health: Dict[str, bool] = {}
# サーバー名→(確認した時刻, ヘルスチェック結果)
_health_cache: Dict[str, Tuple[float, Tuple[bool, str]]] = {}


def is_external_url(url: str|None) -> bool:
    """同じホスト上のサーバー（localhost）以外を外部プロバイダーとみなす"""
    if not url:
        return False
    return urlparse(url).hostname not in ('localhost', '127.0.0.1', '::1')


def _check_with_cache(name: str, external: bool, check, force: bool) -> Tuple[bool, str]:
    """外部プロバイダーは EXTERNAL_HEALTH_CHECK_INTERVAL 秒ごとにだけ確認し、間は前回の結果を返す"""
    now = monotonic()
    cached = _health_cache.get(name)
    if external and not force and cached and now - cached[0] < EXTERNAL_HEALTH_CHECK_INTERVAL:
        return cached[1]
    result = check()
    _health_cache[name] = (now, result)
    return result


def check_server_health(force: bool = False) -> Dict[str, Tuple[bool, str]]:
    """翻訳サーバーと要約サーバーのヘルスチェックを行い、サーバー名→(稼働中か, 状態の説明) を返す。
    force=True なら外部プロバイダーも前回の結果を使わずに確認する"""
    health: Dict[str, Tuple[bool, str]] = {
        '翻訳サーバー': _check_with_cache('翻訳サーバー', is_external_url(TRANSLATE_API_URL),
                                      check_translate_server, force)}
    if SUMMARY_SERVER_URL:
        health['要約サーバー'] = _check_with_cache('要約サーバー', is_external_url(SUMMARY_SERVER_URL),
                                              check_summary_server, force)
    return health


def servers_available(force: bool = False) -> bool:
    """翻訳サーバー・要約サーバーがすべて稼働中ならTrue。状態が変わったときだけログを出す。
    処理の失敗がサーバー停止によるものかを判断するときは force=True で最新の状態を確認する"""
    logger = getLogger("runner")
    health = check_server_health(force)
    for name, (ok, detail) in health.items():
        if _last_server_health.get(name) != ok:
            if ok:
                logger.info(f"{name}が稼働中です")
            else:
                # サーバー停止やURLの誤りが考えられる（401/403ならAPIキーの誤り。
                # ただし /models をキーなしで返すプロバイダーもあり、その場合キーの誤りはここでは検出できない）
                logger.warning(f"{name}に接続できません（{detail}）。復旧するまでタスクの処理を保留します")
            _last_server_health[name] = ok
    return all(ok for ok, _ in health.values())


def translate_chunks(database_path: str, chunks: List[List[str]], page_title: str|None,
                     glossary: List[Dict[str, str]]|None = None):
    """チャンクを TRANSLATE_CONCURRENCY 並列で翻訳し、完了するたびに進捗をyieldする。
    結果は元のチャンク順で返す。"""
    logger = getLogger("runner")
    total = len(chunks)
    texts = ['\n\n'.join(group) for group in chunks]
    segments: List[Dict[str, Any]|None] = [None] * total
    executor = ThreadPoolExecutor(max_workers=TRANSLATE_CONCURRENCY)
    try:
        futures = {executor.submit(translate_chunk_with_retry, database_path, text, glossary): i
                   for i, text in enumerate(texts)}
        done = 0
        for future in as_completed(futures):
            i = futures[future]
            translation, error = future.result()
            segments[i] = {"original": texts[i], "translation": translation, "error": error}
            if error:
                logger.error(f"チャンク {i + 1}/{total} 翻訳エラー: {error}")
                raise Exception(f"翻訳サーバーからの不完全な応答が検出されました。チャンク {i + 1}/{total} の翻訳が不完全です。")
            done += 1
            logger.info(f"チャンク {i + 1}/{total} 翻訳完了 ({done}/{total})")
            yield (done, total, page_title)
    finally:
        # エラー時は未着手のチャンクを取り消す（実行中のものは完了を待たずに抜ける）
        executor.shutdown(wait=False, cancel_futures=True)
    return segments


def translate_from_url(database_path: str, url: str, glossary: List[Dict[str, str]]|None = None):
    logger = getLogger("runner")
    logger.debug(f"url={url}")
    headers = {"User-Agent": USER_AGENT}
    response = httpx.get(url, headers=headers, follow_redirects=True, )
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

    paragraphs = PARAGRAPH_SEPARATOR.split(text)
    chunks = integrate_string(paragraphs, MAX_TOKENS)
    total = len(chunks)
    logger.info(f"段落数: {len(paragraphs)}, チャンク数: {total}")

    yield (0, total, page_title)

    segments = yield from translate_chunks(database_path, chunks, page_title, glossary)
    return segments


def translate(database_path: str, text: str, glossary: List[Dict[str, str]]|None = None):
    logger = getLogger("runner")
    paragraphs = PARAGRAPH_SEPARATOR.split(text)
    chunks = integrate_string(paragraphs, MAX_TOKENS) 
    total = len(chunks)
    logger.info(f"段落数: {len(paragraphs)}, チャンク数: {total}")

    segments = yield from translate_chunks(database_path, chunks, None, glossary)
    return segments

def retrieve_from_url(url: str) -> tuple[str|None, str|None]:
    """指定されたURLからテキストを取得する"""
    logger = getLogger("runner")
    headers = {"User-Agent": USER_AGENT}
    response = httpx.get(url, headers=headers, follow_redirects=True, timeout=60.0)
    response.raise_for_status()  # エラーページを本文として翻訳しないようにする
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

def generate_synopsis(text: str) -> str:
    """OpenAI API互換サーバーで本文の要約（400字前後の日本語）を生成する"""
    client = OpenAI(base_url=SUMMARY_SERVER_URL,
                    api_key=SUMMARY_API_KEY,
                    timeout=600.0, max_retries=5)
    model = SUMMARY_MODEL or client.models.list().data[0].id
    if SUMMARY_REASONING_EFFORT:
        thinking_args: Dict[str, Any] = {"reasoning_effort": SUMMARY_REASONING_EFFORT}
    else:
        # 要約に思考過程は不要なので、Qwen系のthinkingを無効化して応答を速くする
        thinking_args = {"extra_body": {"chat_template_kwargs": {"enable_thinking": False}}}
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system",
             "content": "あなたは小説の編集者です。与えられた英語の小説本文を読み、日本語で400字前後のあらすじを書いてください。"
                        "あらすじ本文のみを出力し、見出しや前置き・補足は付けないでください。"},
            {"role": "user", "content": text[:SUMMARY_MAX_INPUT_CHARS]},
        ],
        temperature=0.3,
        **thinking_args,
    )
    content = response.choices[0].message.content or ''
    # 思考過程が本文に含まれて返るプロバイダーもあるため取り除く
    # （チャットテンプレートが <think> を付けて始める場合は </think> だけが出力される）
    if '</think>' in content:
        content = content.rsplit('</think>', 1)[1]
    return content.strip()


def update_synopsis(database_path: str):
    """translated_synopsisが未設定のタスクのあらすじを生成して書き込む。
    URL指定のタスクは翻訳開始時に本文を取得するため、完了済みのタスクも対象にする"""
    logger = getLogger("runner")
    conn = sqlite3.connect(database_path)
    rows = conn.execute(
        'SELECT task_id, content FROM task_queue WHERE status IN (0, 200) AND content IS NOT NULL AND translated_synopsis IS NULL ORDER BY task_order ASC').fetchall()
    conn.close()
    row = next((r for r in rows if r[0] not in _synopsis_failed_tasks), None)
    if row is None:
        return
    task_id, content = row
    try:
        logger.info(f"Task {task_id} のあらすじを生成します")
        synopsis = generate_synopsis(content)
    except Exception as e:
        if not servers_available(force=True):
            # サーバーが落ちた場合は復旧後に再試行する
            logger.warning(f"Task {task_id} のあらすじ生成を中断しました（サーバー停止）: {e}")
            return
        logger.error(f"Task {task_id} のあらすじ生成エラー: {e}")
        _synopsis_failed_tasks.add(task_id)
        return
    if not synopsis:
        logger.warning(f"Task {task_id} のあらすじが空でした")
        _synopsis_failed_tasks.add(task_id)
        return
    conn = sqlite3.connect(database_path)
    conn.execute(
        'UPDATE task_queue SET translated_synopsis=?, updated_at=current_timestamp WHERE task_id=? AND translated_synopsis IS NULL', (synopsis, task_id))
    conn.commit()
    conn.close()
    logger.info(f"Task {task_id} のあらすじを更新しました（{len(synopsis)}字）")


def check_queue(database_path: str, tinydb_path: str):
    logger = getLogger("runner")
    conn = sqlite3.connect(database_path)
    cursor = conn.cursor()
    # 本文があるタスクに加え、本文未取得のURL指定タスク（scrape_method=0）も対象にする。
    # 外部サイトへのアクセスはタスクの処理開始時に1件ずつ行い、連続アクセスを避ける
    cursor.execute(
        'SELECT task_id,url,nickname,title, content, scrape_method, skip_translation FROM task_queue '
        'WHERE status=0 AND (content IS NOT NULL OR (url IS NOT NULL AND scrape_method = 0)) '
        'order by task_order asc')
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
        skip_translation = bool(row[6])
        logger.info(f"Task found: {nickname} - {title} ({url})")
        conn = sqlite3.connect(database_path)
        conn.execute(
            'UPDATE task_queue SET status=100, updated_at=current_timestamp WHERE task_id=?', (task_id,))
        conn.commit()
        conn.close()
        conn = None

        try:
            if content is None:
                # URLから本文を取得する（取得に失敗した場合はエラーとしてタスクを終了する）
                logger.info(f"URLから本文を取得します: {url}")
                page_title, content = retrieve_from_url(url)
                if not content or not content.strip():
                    raise Exception(f"URLから本文を取得できませんでした: {url}")
                if page_title:
                    title = page_title
                conn = sqlite3.connect(database_path)
                conn.execute(
                    'UPDATE task_queue SET content=?, title=?, updated_at=current_timestamp WHERE task_id=?',
                    (content, title, task_id))
                conn.commit()
                conn.close()
                conn = None
                logger.info(f"Task {task_id} content updated from URL: {url}")

            if skip_translation:
                # 翻訳しないタスクは原文をそのまま結果として保存する（あらすじは update_synopsis で生成される）
                result = keep_original(content)
                jsondb = TinyDB(tinydb_path)
                jsondb.insert({'url': url, 'nickname': nickname, 'task_id': task_id, 'title': title,
                               'translations': result, 'skip_translation': True,
                               'created_at': datetime.now(timezone.utc).isoformat()})
                jsondb.close()
                conn = sqlite3.connect(database_path)
                conn.execute(
                    'UPDATE task_queue SET status=200, progress=?, total=?, updated_at=current_timestamp WHERE task_id=?',
                    (len(result), len(result), task_id))
                conn.commit()
                conn.close()
                conn = None
                logger.info(f"Task {nickname} は翻訳しない指定のため、原文を保存しました（{len(result)}チャンク）")
                return

            glossary = load_glossary(database_path, task_id)
            if glossary:
                logger.info(f"用語集 {len(glossary)}件を使用します: "
                            + ", ".join(f"{e['source']}→{e['target']}" for e in glossary))
            g = translate(database_path, content, glossary)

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

        except Exception as e:
            if conn is not None:
                conn.close()
                conn = None
            if not servers_available(force=True):
                # サーバーが落ちたことによる失敗はエラーにせず、処理待ちに戻して復旧後に再実行する
                # （URL指定のタスクは取得済みの本文を保存しているため、再取得はしない）
                logger.warning(f"サーバー停止のため Task {row[2]} を処理待ちに戻します: {e}")
                conn = sqlite3.connect(database_path)
                conn.execute(
                    'UPDATE task_queue SET status=0, progress=NULL, total=NULL, updated_at=current_timestamp WHERE task_id=?',
                    (task_id,))
                conn.commit()
                conn.close()
                return
            logger.error(f"Error processing task {row[2]}: {e}")
            traceback.print_exc()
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
            # 翻訳サーバー・要約サーバーのどちらかが落ちていたら、タスクには触れずに復旧を待つ
            if not servers_available():
                sleep(HEALTH_RETRY_INTERVAL)
                continue
            update_synopsis(database_path)  # あらすじ未設定のタスクを要約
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


class TimezoneFormatter(logging.Formatter):
    """タイムスタンプをタイムゾーン付きのISO 8601形式（例: 2026-10-30T18:42:55.123+09:00）で出力する"""
    def formatTime(self, record, datefmt=None):
        return datetime.fromtimestamp(record.created).astimezone().isoformat(timespec='milliseconds')


def main():
    logger = getLogger("runner")
    logger.setLevel(os.getenv('LOG_LEVEL', 'INFO').upper())
    getLogger("httpcore.http11").setLevel(logging.WARNING)
    getLogger("httpcore.connection").setLevel(logging.WARNING)
    # ハンドラーの追加
    handler = logging.StreamHandler()
    formatter = TimezoneFormatter(
        '%(asctime)s %(levelname)s %(name)s %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    # ルートロガーにも同じ書式を適用する（httpx等のログにタイムスタンプを付ける）
    logging.basicConfig(level=logging.DEBUG)
    for root_handler in logging.getLogger().handlers:
        root_handler.setFormatter(formatter)
    # runnerのログがルートロガー経由で二重に出力されないようにする
    logger.propagate = False
    logger.info('started.')
    logger.info(f"Using translation server at: {translate_server_url()} with protocol: {TRANSLATE_PROTOCOL}"
                + (f" model: {TRANSLATE_MODEL}" if TRANSLATE_PROTOCOL == 'openai' else ''))
    logger.info(f"Using summary server at: {SUMMARY_SERVER_URL}" + (f" model: {SUMMARY_MODEL}" if SUMMARY_MODEL else ''))
    logger.info(f"チャンク同時翻訳数: {TRANSLATE_CONCURRENCY}")
    if is_external_url(TRANSLATE_API_URL) or is_external_url(SUMMARY_SERVER_URL):
        logger.info(f"外部プロバイダーのヘルスチェック間隔: {EXTERNAL_HEALTH_CHECK_INTERVAL:g}秒")
    # 翻訳サーバーへの接続をテスト
    if not test_connection():
        logger.warning("翻訳サーバーへの接続に失敗しました。サーバーが起動しているか確認してください。")
        logger.warning(f"接続先: {translate_server_url()}")
    else:
        logger.info("翻訳サーバーへの接続に成功しました。")

    args = parse_args()
    ensure_skip_translation_column(args.db_path)
    main_loop(args.db_path, args.json_db_path)
    logger.info('finished.')


if __name__ == '__main__':
    main()
