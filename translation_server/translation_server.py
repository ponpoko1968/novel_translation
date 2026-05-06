import uvicorn
import ctypes
from logging import getLogger, basicConfig
from fastapi import FastAPI, Request

from mlx_lm import load, generate, stream_generate
from mlx_lm.sample_utils import make_sampler, make_logits_processors

from translation_common import (
    PROMPT_TEMPLATE,
    STAGES,
    TranslateTextRequest,
    detect_repetition,
)

app = FastAPI()
app.state.model = None

llm_name = "mlx-community/plamo-2-translate"


def translate_with_retry(src_text: str, max_tokens: int = 4096):
    global model
    global tokenizer
    logger = getLogger("uvicorn.app")
    _prompt = PROMPT_TEMPLATE.format(text=src_text)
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
    logger.info(f"start up: {llm_name}")
    model, tokenizer = load(llm_name,
                            tokenizer_config={"trust_remote_code": True})
    tokenizer.add_eos_token("<|plamo:op|>")


@app.post("/translate-raw")
async def translate_raw(request: Request):
    global model
    global tokenizer

    plain_text = await request.body()
    text_content = plain_text.decode('unicode_escape')
    result = translate_with_retry(text_content)
    return {"original": text_content, "translation": result['text'], "llm": llm_name}


@app.post("/translate-text")
async def translate_text(req: TranslateTextRequest):
    """テキストチャンクを受け取り、指定パラメーターで1回翻訳して結果を返す"""
    global model
    global tokenizer
    sampler = make_sampler(temp=req.temp, top_p=req.top_p)
    logits_processors = make_logits_processors(
        repetition_penalty=req.rep,
        repetition_context_size=int(req.rep_ctx),
    )
    _prompt = PROMPT_TEMPLATE.format(text=req.text)
    text = generate(
        model,
        tokenizer,
        prompt=_prompt,
        max_tokens=req.max_tokens,
        sampler=sampler,
        logits_processors=logits_processors,
        verbose=False,
    ).strip()
    return {"original": req.text, "translation": text, "llm": llm_name}


def main():
    uvicorn.run("translation_server:app",
                host="0.0.0.0",
                port=8000,
                reload=False)


if __name__ == "__main__":
    main()
