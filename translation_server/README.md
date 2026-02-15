# 翻訳サーバ

## 動作環境

- Mac (Apple Silicon搭載機)


## 起動方法

```
uv venv
source .venv/bin/activate
uv pip install -r requirements.txt
uvicorn translation_server:app --log-config  ./log_config.yaml
```

## 動作確認

```
❯ echo 'this is a pen' |curl -X POST http://127.0.0.1:8000/translate-raw -d @-
{"original":"this is a pen","translation":"これはペンです","llm":"mlx-community/plamo-2-translate"}
```
