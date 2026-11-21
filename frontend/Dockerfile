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

# カスタムNginx設定を追加（起動時に環境変数を展開して conf.d/default.conf を生成）
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
ENV NGINX_ENVSUBST_FILTER=^HTTPS_PORT$
ENV HTTPS_PORT=3443

# 証明書が無ければ起動時に自己署名証明書を生成
COPY generate-cert.sh /docker-entrypoint.d/15-generate-cert.sh

# ビルドしたアプリをNginxのhtmlディレクトリにコピー
COPY --from=build /app/dist /usr/share/nginx/html

# ポート3000(HTTP→HTTPSリダイレクト)と3443(HTTPS)を公開
EXPOSE 3000 3443

# Nginxを起動
CMD ["nginx", "-g", "daemon off;"]