#!/bin/sh
set -eu

: "${BASELINER_UI_DOMAIN:=}"
: "${BASELINER_DOMAIN:=}"

(
  while true; do
    sleep 60

    if [ -n "${BASELINER_UI_DOMAIN}" ] && [ -f "/etc/letsencrypt/live/${BASELINER_UI_DOMAIN}/fullchain.pem" ]; then
      if grep -q "/etc/nginx/bootstrap-certs" /etc/nginx/conf.d/default.conf 2>/dev/null; then
        echo "[INFO] Let's Encrypt cert detected; switching from bootstrap cert"
        /docker-entrypoint.d/10-render-template.sh || true
        nginx -s reload || true
      fi
    fi

    # Periodic reload for renewed certs (every 6 hours)
    sleep 21540 || true
    nginx -s reload || true
  done
) &

exit 0
