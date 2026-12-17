#!/bin/sh
# 証明書が無ければ自己署名証明書を生成する（nginx公式イメージの /docker-entrypoint.d から実行される）
set -e

case "$(echo "${ENABLE_SSL:-true}" | tr '[:upper:]' '[:lower:]')" in
    false|0|no|off)
        echo "generate-cert.sh: ENABLE_SSL=${ENABLE_SSL} のため証明書の確認をスキップします"
        exit 0
        ;;
esac

CERT_DIR=/etc/nginx/certs
CRT="$CERT_DIR/server.crt"
KEY="$CERT_DIR/server.key"

if [ -f "$CRT" ] && [ -f "$KEY" ]; then
    echo "generate-cert.sh: 既存の証明書を使用します ($CRT)"
    exit 0
fi

mkdir -p "$CERT_DIR"

# SSL_HOSTNAMES（カンマ区切り）をSANに設定する
SAN=""
for name in $(echo "${SSL_HOSTNAMES:-localhost}" | tr ',' ' '); do
    case "$name" in
        *[!0-9.]*) SAN="${SAN:+$SAN,}DNS:$name" ;;
        *)         SAN="${SAN:+$SAN,}IP:$name" ;;
    esac
done
SAN="$SAN,IP:127.0.0.1"
CN=$(echo "${SSL_HOSTNAMES:-localhost}" | cut -d, -f1)

echo "generate-cert.sh: 自己署名証明書を生成します (CN=$CN, SAN=$SAN)"
openssl req -x509 -nodes -newkey rsa:2048 -days 3650 \
    -keyout "$KEY" -out "$CRT" \
    -subj "/CN=$CN" \
    -addext "subjectAltName=$SAN"
chmod 600 "$KEY"
