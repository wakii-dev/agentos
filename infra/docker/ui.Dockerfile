FROM harbor.frt.vn/frt/node:20-alpine AS build
WORKDIR /app
# Build-time feature flag: enable next-gen pages (Dashboard, Templates next,
# RunDetail next with MA-2/MA-5 components, Builder, Admin*). Vite reads
# VITE_* env vars at build time only.
ENV VITE_AGENTOPS_UI_NEXT=true
COPY services/ui/package.json services/ui/package-lock.json* services/ui/yarn.lock* ./
RUN npm install --no-audit --no-fund
COPY services/ui/ ./
RUN npm run build

FROM harbor.frt.vn/frt/nginx:1.28-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY infra/docker/ui-nginx.conf /etc/nginx/conf.d/default.conf
# Entrypoint regenerates /config.js (window.__APP_CONFIG__) from env at container
# start, then execs nginx — so one image serves any environment (runtime endpoint config).
COPY infra/docker/ui-entrypoint.sh /docker-entrypoint-config.sh
RUN chmod +x /docker-entrypoint-config.sh
EXPOSE 80
CMD ["/docker-entrypoint-config.sh"]
