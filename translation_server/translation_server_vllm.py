import os
import uvicorn
from logging import getLogger, basicConfig
from typing import Dict, Any

from fastapi import FastAPI, Request
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams

from translation_common import (
    MODEL_PLAMO,
    MODEL_TRANSLATEGEMMA,
    PLAMO_DEFAULT_MODEL_NAME,
    TRANSLATEGEMMA_DEFAULT_MODEL_NAME,
    PLAMO_PROMPT_TEMPLATE,
    PLAMO_STAGES,
    TRANSLATEGEMMA_STAGES,
    TranslateTextRequest,
    build_translategemma_messages,
    detect_repetition,
)

app = FastAPI()

# グローバルモデルインスタンス
llm: LLM = None
tokenizer = None

# --- 環境変数からモデル種別とモデル名を決定 ---
_model_type = os.environ.get("TRANSLATION_MODEL", MODEL_PLAMO).lower()
if _model_type == MODEL_TRANSLATEGEMMA:
    llm_name = os.environ.get("TRANSLATION_MODEL_NAME", TRANSLATEGEMMA_DEFAULT_MODEL_NAME)
    STAGES = TRANSLATEGEMMA_STAGES
    _stop_tokens = ["<end_of_turn>"]
else:
    _model_type = MODEL_PLAMO
    llm_name = os.environ.get("TRANSLATION_MODEL_NAME", PLAMO_DEFAULT_MODEL_NAME)
    STAGES = PLAMO_STAGES
    _stop_tokens = ["<|plamo:op|>"]


def build_prompt(text: str) -> str:
    if _model_type == MODEL_TRANSLATEGEMMA:
        messages = build_translategemma_messages(text)
        return tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=False,
        )
    else:
        return PLAMO_PROMPT_TEMPLATE.format(text=text)


def translate_with_retry(src_text: str, max_tokens: int = 4096) -> Dict[str, Any]:
    global llm
    logger = getLogger("uvicorn.app")
    _prompt = build_prompt(src_text)
    logging.debug(f"_prompt={_prompt}")
    last = {"text": "", "metrics": {}}

    for i, s in enumerate(STAGES, start=1):
        sampling_params = SamplingParams(
            temperature=s["temp"],
            top_p=s["top_p"],
            repetition_penalty=s["rep"],
            max_tokens=max_tokens,
            stop=_stop_tokens,
        )
        outputs = llm.generate([_prompt], sampling_params)
        text = outputs[0].outputs[0].text.strip()

        bad, metrics = detect_repetition(text)
        last = {"text": text, "stage": str(i), "params": s, "metrics": metrics}
        if not bad:
            return last  # 成功
        else:
            logger.info(f'retry {i}')

    return last  # 全段階NGなら最後の出力を返す


@app.on_event("startup")
def startup_event():
    global llm
    global tokenizer
    FORMAT = '%(asctime)s %(message)s'
    basicConfig(format=FORMAT)
    logger = getLogger("uvicorn.app")
    logger.info(f"start up: {llm_name} (type={_model_type})")


    if _model_type == MODEL_TRANSLATEGEMMA:
        tokenizer = AutoTokenizer.from_pretrained(llm_name)
        llm = LLM(
            model=llm_name,
            dtype="bfloat16",
        )
    else:
        tokenizer = AutoTokenizer.from_pretrained(llm_name, trust_remote_code=True,)
        llm = LLM(
            model=llm_name,
            trust_remote_code=True,
            dtype="bfloat16",
            gpu_memory_utilization=0.6,
        )
    logger.info("モデルのロード完了")


@app.post("/translate-raw")
async def translate_raw(request: Request):
    plain_text = await request.body()
    text_content = plain_text.decode('unicode_escape')
    result = translate_with_retry(text_content)
    return {"original": text_content, "translation": result['text'], "llm": llm_name}


@app.post("/translate-text")
async def translate_text(req: TranslateTextRequest):
    """テキストチャンクを受け取り、指定パラメーターで1回翻訳して結果を返す"""
    sampling_params = SamplingParams(
        temperature=req.temp,
        top_p=req.top_p,
        repetition_penalty=req.rep,
        max_tokens=req.max_tokens,
        stop=_stop_tokens,
    )
    _prompt = build_prompt(req.text)
    outputs = llm.generate([_prompt], sampling_params)
    text = outputs[0].outputs[0].text.strip()
    return {"original": req.text, "translation": text, "llm": llm_name}


def main():
    uvicorn.run("translation_server_vllm:app",
                host="0.0.0.0",
                port=8000,
                reload=False)


if __name__ == "__main__":
    main()
