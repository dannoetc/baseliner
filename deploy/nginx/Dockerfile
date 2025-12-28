FROM nginx:1.27-alpine

# envsubst (gettext) for templating + openssl for bootstrap self-signed certs
RUN apk add --no-cache gettext openssl

# IMPORTANT:
# Do NOT place Baseliner templates in /etc/nginx/templates, because the stock nginx
# entrypoint will envsubst them again later (without SSL_CERT_PATH/SSL_KEY_PATH),
# which can corrupt the rendered config and prevent nginx from starting on 443.
COPY templates/ /etc/baseliner-nginx/templates/
COPY docker-entrypoint.d/ /docker-entrypoint.d/

# Ensure our scripts are executable (Windows checkouts can drop +x)
RUN chmod +x /docker-entrypoint.d/*.sh
