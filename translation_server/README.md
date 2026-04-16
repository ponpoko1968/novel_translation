# 翻訳サーバ

## MLX版

### 動作環境

- Mac (Apple Silicon搭載機)


### 起動方法

```
uv venv
source venv-translation-server/bin/activate
# uv pip install -r requirements.txt # 必要に応じて
uvicorn translation_server:app --log-config  ./log_config.yaml
```

### 動作確認

```
❯ echo 'this is a pen' |curl -X POST http://127.0.0.1:8000/translate-raw -d @-
{"original":"this is a pen","translation":"これはペンです","llm":"mlx-community/plamo-2-translate"}
```

## vllm版

###  起動方法

##### イメージビルド

```
  docker build -f translation_server/Dockerfile.vllm -t translation-server-vllm translation_server/
```

#### コンテナ起動（NVIDIA GPU を渡す）

```
  docker run --gpus all -p 8000:8000 \
    -e HF_TOKEN=<your_token_if_needed> \
    translation-server-vllm
```
```
  docker run --gpus all -p 8000:8000 \
    -v ~/.cache/huggingface:/root/.cache/huggingface \
    translation-server-vllm
```
###  注意点

- pfnet/plamo-2-translate がHuggingFace上で公開されていることを前提にしています。アクセス制限がある場合は HF_TOKEN 環境変数が必要です。
- GPUメモリが不足する場合は LLM(...) に gpu_memory_utilization=0.8 などを追加してください。
- Docker Compose に組み込む場合は deploy.resources.reservations.devices でGPUを指定してください。
