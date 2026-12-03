# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Dockerfile multi-stage productivo no-root multi-arch para SPA Vue 3 + Nginx endurecido (Estándar QA 11X).

FROM --platform=$BUILDPLATFORM sinfallas/base-node-ionic:26@sha256:275f3d8bbfef87f4e836e4f77d92c0d199821154079b050eaef53ce33ae6de60 AS builder

ENV HOME=/tmp \
    pnpm_config_store_dir=/tmp/pnpm-store

WORKDIR /tmp/build

COPY --chown=10001:10001 .npmrc package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile --ignore-scripts

COPY --chown=10001:10001 index.html tsconfig.json vite.config.ts ./
COPY --chown=10001:10001 src ./src
RUN pnpm run build

FROM nginx:1.30-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3 AS runtime

ARG BUILD_DATE="unknown"
ARG APP_VERSION="1.3.1"

LABEL org.opencontainers.image.title="Condominio App Frontend (Vue 3 + Nginx No-Root)" \
      org.opencontainers.image.description="Interfaz Mobile-First Vue 3 servida por Nginx 1.30 no-root para Condominio App (QA 11X)" \
      org.opencontainers.image.authors="Jesús Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)" \
      org.opencontainers.image.licenses="MIT" \
      org.opencontainers.image.source="https://github.com/tecno-consultores/condominio-app" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.created="${BUILD_DATE}"

RUN apk upgrade --no-cache \
    && rm -rf /etc/nginx/conf.d/default.conf /docker-entrypoint.d/* \
    && sed -i 's|/var/run/nginx.pid|/tmp/nginx.pid|g; s|/run/nginx.pid|/tmp/nginx.pid|g' /etc/nginx/nginx.conf \
    && sed -i '/^user /d' /etc/nginx/nginx.conf \
    && mkdir -p /var/cache/nginx /var/log/nginx /tmp/nginx_client_temp /tmp/nginx_proxy_temp /tmp/nginx_fastcgi_temp /tmp/nginx_uwsgi_temp /tmp/nginx_scgi_temp \
    && chown -R 101:101 /var/cache/nginx /var/log/nginx /etc/nginx/conf.d /usr/share/nginx/html /tmp/nginx_client_temp /tmp/nginx_proxy_temp /tmp/nginx_fastcgi_temp /tmp/nginx_uwsgi_temp /tmp/nginx_scgi_temp

COPY --chown=101:101 nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder --chown=101:101 /tmp/build/dist /usr/share/nginx/html

USER 101:101

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/nginx-health"]

CMD ["sh", "-c", "mkdir -p /tmp/nginx_client_temp /tmp/nginx_proxy_temp /tmp/nginx_fastcgi_temp /tmp/nginx_uwsgi_temp /tmp/nginx_scgi_temp && exec nginx -g 'daemon off;'"]
