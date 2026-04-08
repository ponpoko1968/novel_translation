# Task Runner Dockerfile
# NVIDIA GPU (Linux) 用
# ベースイメージ: vllm公式イメージ (CUDA・vllm同梱)
FROM vllm/vllm-openai:latest-cu130
#FROM vllm/vllm-openai:v0.14.1-cu130
WORKDIR /app

# Pythonの出力バッファリングを無効化
ENV PYTHONUNBUFFERED=1

# 追加依存パッケージをインストール
RUN pip install --no-cache-dir \
    nltk \
    tinydb \
    httpx

RUN pip install --upgrade vllm
# NLTKデータを事前ダウンロード
RUN python3 -c "import nltk; nltk.download('punkt', quiet=True); nltk.download('punkt_tab', quiet=True)"

# アプリケーションのソースコードをコピー
COPY task_runner/ /app/
COPY translation_task/ /app/translation_task/

# データディレクトリを作成
RUN mkdir -p /app/data

# タスクランナーを実行
ENTRYPOINT ["python3"]
CMD ["runner.py", "/app/data/database.db", "/app/data/database.json"]
