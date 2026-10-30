# Base registry: harbor (company mirror of the official images) by default; the in-cluster
# EKS builder cannot reach harbor and passes BASE_REGISTRY=docker.io/library
# (scripts/lib/eks-builder.sh, spec dev-env-eks T-10).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/node:20-alpine AS build
WORKDIR /app
# Layer order: cài deps trước, COPY source sau — đổi code chỉ bust layer nhỏ.
COPY services/ui-v2/package.json services/ui-v2/package-lock.json* ./
RUN npm install --no-audit --no-fund
COPY services/ui-v2/ ./
RUN npm run build

FROM ${BASE_REGISTRY}/nginx:1.28-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY infra/docker/ui-v2-nginx.conf /etc/nginx/conf.d/default.conf
# Reuse entrypoint chung với v1 (generic — sinh /config.js runtime từ env).
COPY infra/docker/ui-entrypoint.sh /docker-entrypoint-config.sh
RUN chmod +x /docker-entrypoint-config.sh
EXPOSE 80
CMD ["/docker-entrypoint-config.sh"]
