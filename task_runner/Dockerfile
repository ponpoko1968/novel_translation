# Task Runner Dockerfile
FROM python:3.13-slim

WORKDIR /root
#RUN mkdir -p .sender
#COPY .sender .sender

WORKDIR /app

# システムの依存関係をインストール
RUN apt-get update && apt-get install -y \
    sqlite3 pandoc \
    libxml2-dev \
    libxslt1-dev \
    && rm -rf /var/lib/apt/lists/*

# Pythonの依存関係をコピーしてインストール
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# アプリケーションのソースコードをコピー
COPY . .

# データディレクトリを作成
RUN mkdir -p /app/data

# タスクランナーを実行
CMD ["python", "runner.py", "/app/data/database.db", "/app/data/database.json"]
