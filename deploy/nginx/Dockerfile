FROM nginx:1.27-alpine

# envsubst (gettext) for templating + openssl for bootstrap self-signed certs
RUN apk add --no-cache gettext openssl

# Nginx template + entrypoint scripts (build context is deploy/nginx)
COPY templates/ /etc/nginx/templates/
COPY docker-entrypoint.d/ /docker-entrypoint.d/

# Ensure our scripts are executable (Windows checkouts can drop +x)
RUN chmod +x /docker-entrypoint.d/*.sh
