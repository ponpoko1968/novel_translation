# API Dockerfile
FROM python:3.13-slim

WORKDIR /root
RUN mkdir .sender
COPY .sender .sender

WORKDIR /app

# システムの依存関係をインストール
RUN apt-get update && apt-get install -y \
    sqlite3 pandoc\
    && rm -rf /var/lib/apt/lists/*

# Pythonの依存関係をコピーしてインストール
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# アプリケーションのソースコードをコピー
COPY . .

# データディレクトリを作成
RUN mkdir -p /app/data

# ポート5000を公開
EXPOSE 5000

# Flaskサーバーを実行
CMD ["python", "server.py"]
