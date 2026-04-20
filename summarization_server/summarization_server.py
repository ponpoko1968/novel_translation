import uvicorn
from logging import getLogger, basicConfig
from fastapi import FastAPI, Request

from mlx_lm import load, generate

app = FastAPI()
app.state.model = None

llm_name = "google/gemma-4-E4B-it"

SYSTEM_PROMPT = "あなたは文章要約の専門家です。入力されたテキストを簡潔に日本語で要約してください。"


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
    global model
    global tokenizer
    FORMAT = '%(asctime)s %(message)s'
    basicConfig(format=FORMAT)
    logger = getLogger("uvicorn.app")
    logger.info(f"start up: {llm_name}")
    model, tokenizer = load(llm_name)


@app.post("/summarize-raw")
async def summarize_raw(request: Request):
    global model
    global tokenizer

    plain_text = await request.body()
    text_content = plain_text.decode('unicode_escape')

    prompt = build_prompt(text_content)
    summary = generate(
        model,
        tokenizer,
        prompt=prompt,
        max_tokens=2048,
        verbose=False,
    ).strip()

    return {"original": text_content, "summary": summary, "llm": llm_name}


def main():
    uvicorn.run("summarization_server:app",
                host="0.0.0.0",
                port=8001,
                reload=False)


if __name__ == "__main__":
    main()
