import uvicorn
from logging import getLogger, basicConfig

from fastapi import FastAPI, Request
from transformers import AutoTokenizer
from vllm import LLM, SamplingParams

app = FastAPI()

llm: LLM = None
tokenizer = None

llm_name = "google/gemma-4-E4B-it"

SYSTEM_PROMPT = "あなたは文章要約の専門家です。入力されたテキストを簡潔に日本語で要約してください。"
_stop_tokens = ["<end_of_turn>"]


def build_prompt(text: str) -> str:
    messages = [
        {"role": "user", "content": f"{SYSTEM_PROMPT}\n\n以下のテキストを要約してください:\n\n{text}"},
    ]
    return tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
    )


@app.on_event("startup")
def startup_event():
    global llm
    global tokenizer
    FORMAT = '%(asctime)s %(message)s'
    basicConfig(format=FORMAT)
    logger = getLogger("uvicorn.app")
    logger.info(f"start up: {llm_name}")
    tokenizer = AutoTokenizer.from_pretrained(llm_name)
    llm = LLM(
        model=llm_name,
        dtype="bfloat16",
    )
    logger.info("モデルのロード完了")


@app.post("/summarize-raw")
async def summarize_raw(request: Request):
    plain_text = await request.body()
    text_content = plain_text.decode('unicode_escape')

    prompt = build_prompt(text_content)
    sampling_params = SamplingParams(
        temperature=0.3,
        top_p=0.9,
        max_tokens=2048,
        stop=_stop_tokens,
    )
    outputs = llm.generate([prompt], sampling_params)
    summary = outputs[0].outputs[0].text.strip()

    return {"original": text_content, "summary": summary, "llm": llm_name}


def main():
    uvicorn.run("summarization_server_vllm:app",
                host="0.0.0.0",
                port=8001,
                reload=False)


if __name__ == "__main__":
    main()
