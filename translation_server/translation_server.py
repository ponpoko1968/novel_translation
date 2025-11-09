import uvicorn
import ctypes
from logging import getLogger, basicConfig
from fastapi import FastAPI, Request
from typing import Dict, Any, Tuple

from pydantic import BaseModel
from mlx_lm import load, generate, stream_generate
from mlx_lm.sample_utils import make_sampler, make_logits_processors
import re

app = FastAPI()
app.state.model = None


def my_log_callback(level, message, user_data):
    logger = getLogger("uvicorn.app")
    logger.debug(message)


log_callback = ctypes.CFUNCTYPE(None, ctypes.c_int, ctypes.c_char_p,
                                ctypes.c_void_p)(my_log_callback)


class TranslateRequest(BaseModel):
    text: str


prompt = r'''<|plamo:op|>dataset
translation
<|plamo:op|>input lang=English
{text}
<|plamo:op|>output lang=Japanese
'''

llm_name = "mlx-community/plamo-2-translate"

# --- 生成 + 段階リトライ ---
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

    # trigrams = [' '.join(toks[i:i + 3]) for i in range(len(toks) - 2)]
    # top_tri_ratio = 0.0 if not trigrams else max(
    #     Counter(trigrams).values()) / max(1, len(toks))

    has_run = re.search(r'(.{8,}?)\1{2,}', text) is not None  # 8文字以上の塊×3連続

    bad = (dup_ratio >= max_dup_sent_ratio
           #or top_tri_ratio >= max_top_trigram_ratio
           or ttr < min_type_token_ratio or has_run)
    return bad, {
        "dup_sentence_ratio": round(dup_ratio, 3),
        #"top_trigram_ratio": round(top_tri_ratio, 3),
        "type_token_ratio": round(ttr, 3),
        "has_consecutive_run": has_run,
    }


def translate_with_retry(src_text: str,
                         target_lang="Japanese",
                         max_tokens=4096):
    global model
    global tokenizer
    logger = getLogger("uvicorn.app")
    _prompt, = prompt.format(text=src_text),
    last = {"text": "", "metrics": {}}
    for i, s in enumerate(STAGES, start=1):
        sampler = make_sampler(temp=s["temp"], top_p=s["top_p"])
        logits_processors = make_logits_processors(
            repetition_penalty=s["rep"],
            repetition_context_size=int(s["rep_ctx"]),
        )
        text = generate(
            model,
            tokenizer,
            prompt=_prompt,
            max_tokens=max_tokens,
            sampler=sampler,
            logits_processors=logits_processors,
            verbose=False,
        ).strip()

        bad, metrics = detect_repetition(text)
        last = {"text": text, "stage": str(i), "params": s, "metrics": metrics}
        if not bad:
            return last  # 成功
        else:
            logger.info(f'retry {i}')

    return last  # 全段階NGなら最後の出力を返す（呼び出し側で再処理）


@app.on_event("startup")
def startup_event():
    global model
    global tokenizer
    FORMAT = '%(asctime)s %(message)s'
    basicConfig(format=FORMAT)
    logger = getLogger("uvicorn.app")
    logger.setLevel("DEBUG")
    logger.info(f"start up: {llm_name}")
    model, tokenizer = load(llm_name,
                            tokenizer_config={"trust_remote_code": True})
    tokenizer.add_eos_token("<|plamo:op|>")


@app.post("/translate-raw")
async def translate_raw(request: Request):
    global model
    global tokenizer
    logger = getLogger("uvicorn.app")
    plain_text = await request.body()
    text_content = plain_text.decode('unicode_escape')
    result = translate_with_retry(text_content)
    return {"original": text_content, "translation": result['text'], "llm": llm_name}


def main():
    uvicorn.run("translation_server:app",
                host="0.0.0.0",
                port=8000,
                reload=False)


if __name__ == "__main__":
    main()
