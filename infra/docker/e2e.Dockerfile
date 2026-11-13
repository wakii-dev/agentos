# syntax=docker/dockerfile:1
# e2e.Dockerfile — the E2E RUNNER image (spec dev-env-eks T-5, stage 3): every lane of
# scripts/e2e-local.sh runs INSIDE the dev EKS cluster (a Job), so the developer machine only
# launches and collects. Built + pushed by `scripts/deploy-fast.sh --target eks e2e`
# (linux/amd64, same buildx path as the service images); launched by
# `scripts/e2e-local.sh --target eks --in-cluster`.
#
# Context = repo root, filtered by e2e.Dockerfile.dockerignore (BuildKit reads it instead of
# the root .dockerignore, which keeps scripts/e2e OUT of every service image — review CW-3).
# This image is a test tool: it is never deployed as a service and carries no secret (the
# accounts arrive at run time as a k8s Secret volume).
#
# Pins (verified 2026-10-30): base = Playwright for @playwright/test 1.60.0 (services/ui-v2
# package.json; mcr tag v1.60.0-noble resolves); Python deps = the matching lines of
# services/requirements.txt (single source; python playwright 1.59.0 brings its own Chromium
# build for the Python lanes); websockets = the version the repo venv runs (transitive there,
# not pinned in requirements.txt); kubectl = stable-1.35 (server v1.35, ±1 skew policy).
FROM mcr.microsoft.com/playwright:v1.60.0-noble

ARG TARGETARCH=amd64
ARG KUBECTL_VERSION=v1.35.10
ARG WEBSOCKETS_VERSION=16.1.1

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/home/e2e

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-venv socat xvfb xauth openbox tini curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSLo /usr/local/bin/kubectl \
        "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl" \
    && echo "$(curl -fsSL "https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${TARGETARCH}/kubectl.sha256")  /usr/local/bin/kubectl" \
        | sha256sum -c - \
    && chmod 755 /usr/local/bin/kubectl

# Python: only what scripts/e2e/* imports on the runner side (pins from requirements.txt).
# SKIP_BROWSER_GC: the installer would otherwise delete the base image's 1.60 builds
# (the JS lanes' browsers) as "unused" — observed: chromium_headless_shell-1223 missing.
COPY services/requirements.txt /tmp/requirements.txt
# + temporalio/simpleeval/prometheus-fastapi-instrumentator (→ prometheus_client): the factory lane runs
#   services.runtime.ai.eval.workflow_golden_run on the runner, which imports them (#1587).
RUN grep -iE '^(httpx|openpyxl|cryptography|pandas|pyyaml|psycopg|playwright|temporalio|simpleeval|prometheus-fastapi-instrumentator)([=<>~!\[ ]|$)' \
        /tmp/requirements.txt > /tmp/e2e-requirements.txt \
    && python3 -m venv /opt/e2e-venv \
    && /opt/e2e-venv/bin/pip install -r /tmp/e2e-requirements.txt "websockets==${WEBSOCKETS_VERSION}" \
    && PLAYWRIGHT_SKIP_BROWSER_GC=1 /opt/e2e-venv/bin/python -m playwright install \
        chromium chromium-headless-shell \
    && chmod -R a+rX /ms-playwright && rm -f /tmp/*requirements.txt

# Own NUMERIC user (the Job runs runAsNonRoot + runAsUser 10001; uid 1000 is `ubuntu` here).
RUN groupadd -g 10001 e2e && useradd -m -u 10001 -g 10001 -d /home/e2e -s /bin/bash e2e \
    && install -d -o 10001 -g 10001 /work && ln -s /opt/e2e-venv /work/.venv
WORKDIR /work
USER 10001:10001

# Node: the Playwright lanes (services/ui-v2) and the extension harness (device2).
COPY --chown=10001:10001 services/ui-v2/package.json services/ui-v2/package-lock.json services/ui-v2/
RUN cd services/ui-v2 && npm ci --no-audit --no-fund
COPY --chown=10001:10001 apps/cowork-extension/package.json apps/cowork-extension/package-lock.json apps/cowork-extension/
RUN cd apps/cowork-extension && npm ci --no-audit --no-fund

COPY --chown=10001:10001 . /work

ENTRYPOINT ["/usr/bin/tini", "--", "bash", "/work/scripts/e2e/incluster-entrypoint.sh"]
