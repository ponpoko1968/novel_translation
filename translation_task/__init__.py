import re
from typing import Dict, Any, Tuple, List, Callable

import nltk
from nltk.tokenize import word_tokenize

nltk.download('punkt', quiet=True)
nltk.download('punkt_tab', quiet=True)

# モデルタイプ定数
MODEL_PLAMO = "plamo"
MODEL_TRANSLATEGEMMA = "translategemma"

# モデルタイプ → HuggingFaceモデル名
MODEL_NAMES = {
    MODEL_PLAMO: "pfnet/plamo-2-translate",
#    MODEL_TRANSLATEGEMMA: "google/translategemma-12b-it",
    MODEL_TRANSLATEGEMMA: "Infomaniak-AI/vllm-translategemma-27b-it",
}

# モデルタイプ → trust_remote_code設定
MODEL_TRUST_REMOTE_CODE = {
    MODEL_PLAMO: True,
    MODEL_TRANSLATEGEMMA: False,
}

# --- plamo プロンプト ---
_plamo_prompt = r'''<|plamo:op|>dataset
translation
<|plamo:op|>input lang=English
{text}
<|plamo:op|>output lang=Japanese
'''

# --- translategemma プロンプト ---
_translategemma_prompt = '''<start_of_turn>user
Translate the following text from English to Japanese.

{text}<end_of_turn>
<start_of_turn>model
'''

_PROMPT_TEMPLATES = {
    MODEL_PLAMO: _plamo_prompt,
    MODEL_TRANSLATEGEMMA: _translategemma_prompt,
}

_STOP_TOKENS = {
    MODEL_PLAMO: ["<|plamo:op|>"],
    MODEL_TRANSLATEGEMMA: ["<end_of_turn>"],
}

# --- 生成 + 段階リトライ設定 ---
STAGES = [
    # 温度/Top-pを下げ、反復ペナルティを段階的に強く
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


def create_translator(model_type: str, llm, logger=None) -> Callable[[str], Dict[str, Any]]:
    """
    モデルタイプに応じた翻訳関数を生成して返す。
    返り値: (src_text: str) -> Dict[str, Any]  ※'text'キーに翻訳結果
    """
    from vllm import SamplingParams

    if model_type not in _PROMPT_TEMPLATES:
        raise ValueError(f"未知のモデルタイプ: {model_type}。使用可能: {list(_PROMPT_TEMPLATES.keys())}")

    prompt_template = _PROMPT_TEMPLATES[model_type]
    stop_tokens = _STOP_TOKENS[model_type]

    def translate_with_retry(src_text: str, max_tokens: int = 4096) -> Dict[str, Any]:
        _prompt = prompt_template.format(text=src_text)
        last = {"text": "", "metrics": {}}

        for i, s in enumerate(STAGES, start=1):
            sampling_params = SamplingParams(
                temperature=s["temp"],
                top_p=s["top_p"],
                repetition_penalty=s["rep"],
                max_tokens=max_tokens,
                stop=stop_tokens,
            )
            outputs = llm.generate([_prompt], sampling_params)
            text = outputs[0].outputs[0].text.strip()

            bad, metrics = detect_repetition(text)
            last = {"text": text, "stage": str(i), "params": s, "metrics": metrics}
            if not bad:
                return last
            if logger:
                logger.info(f'retry {i}')

        return last

    return translate_with_retry


def split_and_translate(text: str, translate_fn, logger=None) -> List[Dict[str, Any]]:
    """
    テキストを段落分割・チャンキングし、translate_fn で各チャンクを翻訳して返す。
    translate_fn: (src_text: str) -> Dict[str, Any]  ※'text'キーに翻訳結果
    """
    paragraphs = re.split(r'(?:\r?\n){2,}', text)
    integrated = integrate_string(paragraphs, 500)
    if logger:
        logger.info(f"段落数: {len(paragraphs)}, チャンク数: {len(integrated)}")

    segments = []
    for i, group in enumerate(integrated):
        para = '\n\n'.join(group)
        result = translate_fn(para)
        segments.append({"original": para, "translation": result['text']})
        if logger:
            logger.info(f"チャンク {i + 1}/{len(integrated)} 翻訳完了")

    return segments
