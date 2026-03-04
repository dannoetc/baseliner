FROM squidfunk/mkdocs-material:9.6.20 AS build
WORKDIR /workspace
COPY mkdocs.yml /workspace/mkdocs.yml
COPY docs /workspace/docs
RUN mkdocs build --strict --site-dir /site

FROM nginx:1.27-alpine
COPY docs-site/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /site /usr/share/nginx/html
EXPOSE 8080
