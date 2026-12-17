# Frontend Dockerfile
FROM node:20-alpine as build

WORKDIR /app

# package.jsonとpackage-lock.jsonをコピー
COPY package*.json ./

# 依存関係をインストール（開発依存関係も含む）
RUN npm ci

# ソースコードをコピー
COPY . .

# TypeScriptエラーを無視してビルド
RUN npm run build

# Nginxを使用してビルドしたアプリを配信
FROM nginx:alpine

# Nginxの設定ファイルを削除
RUN rm /etc/nginx/conf.d/default.conf

# 自己署名証明書の生成に使う
RUN apk add --no-cache openssl

# カスタムNginx設定を追加
# 起動時に ENABLE_SSL に応じて ssl / plain のテンプレートを選び、環境変数を展開して conf.d/default.conf を生成する
COPY nginx/app-locations.conf /etc/nginx/snippets/app-locations.conf
COPY nginx/ssl.conf.template nginx/plain.conf.template /etc/nginx/conf-variants/
COPY select-nginx-conf.sh /docker-entrypoint.d/14-select-nginx-conf.sh
ENV NGINX_ENVSUBST_FILTER=^HTTPS_PORT$
ENV HTTPS_PORT=3443
ENV ENABLE_SSL=true

# 証明書が無ければ起動時に自己署名証明書を生成（ENABLE_SSL=false のときは何もしない）
COPY generate-cert.sh /docker-entrypoint.d/15-generate-cert.sh

# ビルドしたアプリをNginxのhtmlディレクトリにコピー
COPY --from=build /app/dist /usr/share/nginx/html

# ポート3000(HTTP。SSL有効時はHTTPSへリダイレクト)と3443(HTTPS)を公開
EXPOSE 3000 3443

# Nginxを起動
CMD ["nginx", "-g", "daemon off;"]