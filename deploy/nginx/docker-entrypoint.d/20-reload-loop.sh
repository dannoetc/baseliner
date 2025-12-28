#!/bin/sh
set -eu

: "${BASELINER_UI_DOMAIN:=}"

CONF="/etc/nginx/conf.d/baseliner.conf"
LE_CERT="/etc/letsencrypt/live/${BASELINER_UI_DOMAIN}/fullchain.pem"

INTERVAL=60
RELOAD_EVERY=21600  # 6 hours

reload_loop() {
  elapsed=0
  while true; do
    sleep "${INTERVAL}"
    elapsed=$((elapsed + INTERVAL))

    # If LE cert exists and config still points at bootstrap certs, re-render + reload once.
    if [ -n "${BASELINER_UI_DOMAIN}" ] && [ -f "${LE_CERT}" ]; then
      if [ -f "${CONF}" ] && grep -q "/etc/nginx/bootstrap-certs" "${CONF}"; then
        echo "[INFO] Let's Encrypt cert detected; switching from bootstrap cert"
        /docker-entrypoint.d/10-render-template.sh || true
        nginx -s reload || true
        elapsed=0
      fi
    fi

    # Periodic reload for renewed certs.
    if [ "${elapsed}" -ge "${RELOAD_EVERY}" ]; then
      nginx -s reload || true
      elapsed=0
    fi
  done
}

echo "[INFO] Starting nginx reload loop in background."
reload_loop &
exit 0
