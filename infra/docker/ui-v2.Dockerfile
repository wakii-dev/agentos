# Base registry: harbor (company mirror of the official images) by default; the in-cluster
# EKS builder cannot reach harbor and passes BASE_REGISTRY=docker.io/library
# (scripts/lib/eks-builder.sh, spec dev-env-eks T-10).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/node:20-alpine AS build
# Giữ bố cục repo (services/ui-v2 + scripts/): `vite.config.ts` import
# ../../scripts/build-fe-i18n.mjs và `npm run build` chạy ../../scripts/check-fe-bundle-i18n.mjs
# (biên dịch catalog i18n lúc build + chặn bundle còn id/chữ nguồn — spec ui-i18n-en R-10, ADR-0100).
WORKDIR /repo/services/ui-v2
# Layer order: cài deps trước, COPY source sau — đổi code chỉ bust layer nhỏ.
COPY services/ui-v2/package.json services/ui-v2/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY scripts/build-fe-i18n.mjs scripts/check-fe-bundle-i18n.mjs /repo/scripts/
COPY contracts/generated/ts/openapi.ts /repo/contracts/generated/ts/openapi.ts
COPY services/ui-v2/ ./
RUN npm run build

# Văn phòng số / Living Enterprise (spec living-enterprise R-33): app riêng, bundle riêng, cùng image
# + cùng origin với portal để dùng chung cookie phiên BFF. `--mode portal` đặt Vite base
# /living-enterprise/ (apps/living-enterprise/vite.config.ts); BuildKit chạy stage này song song
# với stage trên. Node 24: camera-controls và vitest của app đòi Node >= 22 (engines).
FROM ${BASE_REGISTRY}/node:24-alpine AS build-living-enterprise
WORKDIR /repo/apps/living-enterprise
COPY apps/living-enterprise/package.json apps/living-enterprise/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/living-enterprise/ ./
RUN npm run build -- --mode portal

FROM ${BASE_REGISTRY}/nginx:1.30-alpine
# OS packages of the base tag lag behind Alpine's security fixes (curl, openssl, zlib, brotli …);
# take the patched ones at build time (spec prod-devops-alignment R-7, #2267).
RUN apk upgrade --no-cache
# Non-root on a read-only root filesystem (#2327 H-1): nginx runs as the image's own `nginx`
# user (uid 101). The master no longer starts as root, so the `user` directive goes and the pid
# file moves to /tmp (the chart mounts an emptyDir there; temp paths: ui-v2-nginx.conf). The
# grep fails the build if the base image's nginx.conf ever stops matching these two edits.
RUN sed -i -e '/^user /d' -e 's#^pid .*#pid /tmp/nginx.pid;#' /etc/nginx/nginx.conf \
    && grep -q '^pid /tmp/nginx.pid;$' /etc/nginx/nginx.conf \
    && ! grep -q '^user ' /etc/nginx/nginx.conf
COPY --from=build /repo/services/ui-v2/dist /usr/share/nginx/html
COPY --from=build-living-enterprise /repo/apps/living-enterprise/dist /usr/share/nginx/html/living-enterprise
COPY infra/docker/ui-v2-nginx.conf /etc/nginx/conf.d/default.conf
# Reuse entrypoint chung với v1 (generic — sinh /config.js runtime từ env).
COPY infra/docker/ui-entrypoint.sh /docker-entrypoint-config.sh
# CSP builder of the embed page, sourced by the entrypoint (kb-chat-mobile-embed §3c, #2849).
COPY infra/docker/embed-csp.sh /docker-embed-csp.sh
RUN chmod +x /docker-entrypoint-config.sh
# Numeric so the kubelet can verify runAsNonRoot; 8080 because an unprivileged process cannot
# bind 80 (the Service keeps port 80 → targetPort 8080).
USER 101
EXPOSE 8080
CMD ["/docker-entrypoint-config.sh"]
