# AgentOS BFF (Fastify token handler / data-shaping tier — ADR-0068).
#
# Build context is the REPO ROOT (scripts/deploy-fast.sh and install-all.sh both
# pass "$REPO_ROOT"), so every COPY path below is repo-relative.
#
# Three stages on purpose:
#   deps    — production node_modules only (no typescript/eslint/vitest in the
#             runtime image: smaller surface, nothing to exploit at runtime)
#   build   — full dev deps, `tsc -p tsconfig.build.json` → dist/
#   runtime — Debian slim node + dist + prod deps, non-root, read-only-FS friendly
#
# `tsconfig.build.json` excludes src/contracts.ts (it only re-exports types, so
# it emits nothing), which is why this image does NOT need the contracts/ tree.
# Typecheck of that file happens in CI (`npm run check:ts`), not here.

# Base registry: harbor (company mirror of the official images) by default; the in-cluster
# EKS builder cannot reach harbor and passes BASE_REGISTRY=docker.io/library
# (scripts/lib/eks-builder.sh, spec dev-env-eks T-10).
ARG BASE_REGISTRY=harbor.frt.vn/frt
# Node 24 (LTS): Node 20 is end-of-life and its bundled OpenSSL 3.0.x no longer gets fixes
# (spec prod-devops-alignment R-7, #2267).
# Debian slim, not alpine (#2844): ECR enhanced scanning answered UNSUPPORTED_IMAGE for
# node:24-alpine (Alpine 3.25), so prod-images-ready could never see a scan result and the prod
# release stopped there. api/worker (python slim, Debian) scan fine. All three stages use the same
# base so the node_modules built in `deps` match the runtime libc.
FROM ${BASE_REGISTRY}/node:24-slim AS deps
WORKDIR /build
# package-lock.json is committed with exact pins (lockfileVersion 3) → `npm ci`
# is reproducible; `npm install` would be allowed to drift.
COPY services/bff/package.json services/bff/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

FROM ${BASE_REGISTRY}/node:24-slim AS build
WORKDIR /build
COPY services/bff/package.json services/bff/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY services/bff/tsconfig.json services/bff/tsconfig.build.json ./
COPY services/bff/src ./src
RUN npm run build \
    && test -f dist/main.js   # fail the build here, not at pod start

FROM ${BASE_REGISTRY}/node:24-slim AS runtime
ENV NODE_ENV=production \
    TZ=Asia/Ho_Chi_Minh \
    # Defaults mirror CONFIG_DEFAULTS in services/bff/src/config.ts; the chart
    # sets them explicitly too, so the image is runnable on its own without
    # becoming a second source of truth for configuration.
    AGENTOS_BFF_HOST=0.0.0.0 \
    AGENTOS_BFF_PORT=8081
# Patched OS packages, and no package managers in the runtime image: the process only runs
# `node dist/main.js`, and npm/corepack/yarn carry their own vulnerable dependency trees.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
              /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack \
              /opt/yarn* /usr/local/bin/yarn /usr/local/bin/yarnpkg
WORKDIR /app
COPY --from=deps  /build/node_modules ./node_modules
COPY --from=build /build/dist         ./dist
# package.json is kept for `"type"`/version resolution at runtime.
COPY services/bff/package.json ./package.json

# The official node image already ships `node` as uid/gid 1000, which is
# what the chart's runAsUser expects. Nothing in /app is writable by it — the
# process writes no files (logs go to stdout), so the chart can mount the root
# filesystem read-only; /tmp is a separate emptyDir for future buffering needs.
USER 1000:1000

EXPOSE 8081
# Exec form: SIGTERM reaches node directly, so the graceful close() in
# services/bff/src/main.ts actually runs instead of being swallowed by a shell.
CMD ["node", "dist/main.js"]
