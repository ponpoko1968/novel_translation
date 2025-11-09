# Frontend Dockerfile
FROM node:20-alpine as build

WORKDIR /app

# package.jsonとpackage-lock.jsonをコピー
COPY package*.json ./

# 依存関係をインストール
RUN npm ci

# ソースコードをコピー
COPY . .

# アプリケーションをビルド
RUN npm run build

# Nginxを使用してビルドしたアプリを配信
FROM nginx:alpine

# Nginxの設定ファイルを削除
RUN rm /etc/nginx/conf.d/default.conf

# カスタムNginx設定を追加
COPY nginx.conf /etc/nginx/conf.d/

# ビルドしたアプリをNginxのhtmlディレクトリにコピー
COPY --from=build /app/dist /usr/share/nginx/html

# ポート3000を公開
EXPOSE 3000

# Nginxを起動
CMD ["nginx", "-g", "daemon off;"]