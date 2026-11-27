import re
from typing import Any, Dict, List, Tuple

from pydantic import BaseModel

# --- モデル識別子 ---
MODEL_PLAMO = "plamo"
MODEL_TRANSLATEGEMMA = "translategemma"

# --- デフォルトモデル名 ---
PLAMO_DEFAULT_MODEL_NAME = "pfnet/plamo-3-translate"
TRANSLATEGEMMA_DEFAULT_MODEL_NAME = "Infomaniak-AI/vllm-translategemma-12b-it"

# --- plamoプロンプトテンプレート ---
PLAMO_PROMPT_TEMPLATE = r'''<|plamo:op|>dataset
translation
<|plamo:op|>input lang=English
{text}
<|plamo:op|>output lang=Japanese
'''

# 後方互換
PROMPT_TEMPLATE = PLAMO_PROMPT_TEMPLATE

# --- 生成 + 段階リトライのステージ設定 ---
PLAMO_STAGES = [
    dict(temp=0.5, top_p=0.9, rep=1.05, rep_ctx=128),
    dict(temp=0.4, top_p=0.8, rep=1.12, rep_ctx=256),
    dict(temp=0.3, top_p=0.7, rep=1.20, rep_ctx=512),
]

# 後方互換
STAGES = PLAMO_STAGES

TRANSLATEGEMMA_STAGES = [
    dict(temp=0.1, top_p=0.9, rep=1.0, rep_ctx=128),
    dict(temp=0.3, top_p=0.85, rep=1.05, rep_ctx=256),
    dict(temp=0.5, top_p=0.8, rep=1.10, rep_ctx=512),
]

# --- 繰り返し検知（軽量） ---
_sentence_splitter = re.compile(r'(?<=[.!?。！？])\s+')


class TranslateTextRequest(BaseModel):
    text: str
    temp: float = 0.5
    top_p: float = 0.9
    rep: float = 1.05
    rep_ctx: int = 128
    max_tokens: int = 4096


def build_translategemma_messages(text: str) -> List[Dict]:
    """TranslateGemmaのapply_chat_template用メッセージを構築する"""
    return [
        {
            "role": "user",
            "content": f"<<<source>>>en<<<target>>>ja<<<text>>>{text}"
        }
    ]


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
