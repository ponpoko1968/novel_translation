#!/bin/sh
# ENABLE_SSL に応じて使うNginx設定テンプレートを選ぶ（nginx公式イメージの /docker-entrypoint.d から実行される）
# 選んだテンプレートは、この後の 20-envsubst-on-templates.sh で conf.d/default.conf に展開される
set -e

case "$(echo "${ENABLE_SSL:-true}" | tr '[:upper:]' '[:lower:]')" in
    false|0|no|off) variant=plain ;;
    *)              variant=ssl ;;
esac

mkdir -p /etc/nginx/templates
cp "/etc/nginx/conf-variants/$variant.conf.template" /etc/nginx/templates/default.conf.template
echo "select-nginx-conf.sh: ${variant} の設定を使用します (ENABLE_SSL=${ENABLE_SSL:-true})"
