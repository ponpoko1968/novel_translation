# Task Runner Dockerfile
FROM python:3.13-slim

WORKDIR /app

# システムの依存関係をインストール
RUN apt-get update && apt-get install -y \
    sqlite3 \
    && rm -rf /var/lib/apt/lists/*

# Pythonの依存関係をコピーしてインストール
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# NLTKデータをダウンロード
RUN python -c "import nltk; nltk.download('punkt')"

# アプリケーションのソースコードをコピー
COPY . .

# データディレクトリを作成
RUN mkdir -p /app/data

# タスクランナーを実行
CMD ["python", "runner.py", "/app/data/database.db", "/app/data/database.json"]