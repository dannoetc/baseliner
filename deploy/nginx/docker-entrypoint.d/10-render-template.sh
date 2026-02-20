#!/bin/sh
set -eu

: "${BASELINER_UI_DOMAIN:?Missing BASELINER_UI_DOMAIN}"
: "${BASELINER_DOMAIN:?Missing BASELINER_DOMAIN}"
KEYCLOAK_DOMAIN="${KEYCLOAK_DOMAIN:-keycloak.invalid}"
FEED_DOMAIN="${FEED_DOMAIN:-feed.${BASELINER_UI_DOMAIN}}"
BASELINER_API_UPSTREAM="${BASELINER_API_UPSTREAM:-api:8000}"
BASELINER_UI_UPSTREAM="${BASELINER_UI_UPSTREAM:-ui:8080}"
BASELINER_TENANT_UPSTREAM="${BASELINER_TENANT_UPSTREAM:-host.docker.internal:31558}"
KEYCLOAK_UPSTREAM="${KEYCLOAK_UPSTREAM:-keycloak:8080}"
if [ "${KEYCLOAK_DOMAIN}" = "keycloak.invalid" ]; then
  KEYCLOAK_UPSTREAM="127.0.0.1:65535"
fi

TEMPLATE="/etc/baseliner-nginx/templates/baseliner.conf.template"
OUT="/etc/nginx/conf.d/baseliner.conf"

# Remove the packaged default to avoid stale configs
rm -f /etc/nginx/conf.d/default.conf

LE_DIR="/etc/letsencrypt/live/${BASELINER_UI_DOMAIN}"
LE_CERT="${LE_DIR}/fullchain.pem"
LE_KEY="${LE_DIR}/privkey.pem"

BOOT_DIR="/etc/nginx/bootstrap-certs/${BASELINER_UI_DOMAIN}"
BOOT_CERT="${BOOT_DIR}/fullchain.pem"
BOOT_KEY="${BOOT_DIR}/privkey.pem"

mkdir -p /var/www/certbot/.well-known/acme-challenge || true

if [ -f "$LE_CERT" ] && [ -f "$LE_KEY" ]; then
  SSL_CERT_PATH="$LE_CERT"
  SSL_KEY_PATH="$LE_KEY"
  echo "[OK] Using Let's Encrypt cert for ${BASELINER_UI_DOMAIN}"
else
  mkdir -p "$BOOT_DIR"
  if [ ! -f "$BOOT_CERT" ] || [ ! -f "$BOOT_KEY" ]; then
    echo "[INFO] Generating bootstrap self-signed cert for ${BASELINER_UI_DOMAIN}"
    openssl req       -x509 -nodes -newkey rsa:2048 -days 7       -subj "/CN=${BASELINER_UI_DOMAIN}"       -keyout "$BOOT_KEY" -out "$BOOT_CERT"
  fi
  SSL_CERT_PATH="$BOOT_CERT"
  SSL_KEY_PATH="$BOOT_KEY"
  echo "[WARN] Let's Encrypt cert not found yet; using bootstrap self-signed cert for ${BASELINER_UI_DOMAIN}"
fi

ENABLE_HSTS="${ENABLE_HSTS:-false}"
HSTS_HEADER=""
if [ "$ENABLE_HSTS" = "true" ] || [ "$ENABLE_HSTS" = "1" ]; then
  HSTS_HEADER="add_header Strict-Transport-Security \"max-age=31536000; includeSubDomains\" always;"
fi

# Render nginx config with concrete file paths (not nginx variables)
BASELINER_DOMAIN="$BASELINER_DOMAIN" BASELINER_UI_DOMAIN="$BASELINER_UI_DOMAIN" KEYCLOAK_DOMAIN="$KEYCLOAK_DOMAIN" FEED_DOMAIN="$FEED_DOMAIN" BASELINER_API_UPSTREAM="$BASELINER_API_UPSTREAM" BASELINER_UI_UPSTREAM="$BASELINER_UI_UPSTREAM" BASELINER_TENANT_UPSTREAM="$BASELINER_TENANT_UPSTREAM" KEYCLOAK_UPSTREAM="$KEYCLOAK_UPSTREAM" SSL_CERT_PATH="$SSL_CERT_PATH" SSL_KEY_PATH="$SSL_KEY_PATH" HSTS_HEADER="$HSTS_HEADER" envsubst '${BASELINER_DOMAIN} ${BASELINER_UI_DOMAIN} ${KEYCLOAK_DOMAIN} ${FEED_DOMAIN} ${BASELINER_API_UPSTREAM} ${BASELINER_UI_UPSTREAM} ${BASELINER_TENANT_UPSTREAM} ${KEYCLOAK_UPSTREAM} ${SSL_CERT_PATH} ${SSL_KEY_PATH} ${HSTS_HEADER}' < "$TEMPLATE" > "$OUT"

echo "[OK] Rendered nginx site config for BASELINER_DOMAIN=${BASELINER_DOMAIN} BASELINER_UI_DOMAIN=${BASELINER_UI_DOMAIN} KEYCLOAK_DOMAIN=${KEYCLOAK_DOMAIN} FEED_DOMAIN=${FEED_DOMAIN} BASELINER_API_UPSTREAM=${BASELINER_API_UPSTREAM} BASELINER_UI_UPSTREAM=${BASELINER_UI_UPSTREAM} BASELINER_TENANT_UPSTREAM=${BASELINER_TENANT_UPSTREAM} KEYCLOAK_UPSTREAM=${KEYCLOAK_UPSTREAM}"
