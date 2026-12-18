# Base registry: harbor (company mirror of the official images) by default; the in-cluster
# EKS builder cannot reach harbor and passes BASE_REGISTRY=docker.io/library
# (scripts/lib/eks-builder.sh, spec dev-env-eks T-10).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# media-types = /etc/mime.types: stdlib mimetypes needs it to type .xlsx/.docx/.xlsm
# (python slim ships none ⇒ octet-stream, #1575).
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl tini media-types \
    && rm -rf /var/lib/apt/lists/*

# Install from services/requirements.txt (single source of truth) so the worker
# image stays in sync with the code's imports. Copy only the requirements file
# first to keep this heavy layer cached across code-only changes.
COPY services/requirements.txt /app/services/requirements.txt
# CPU-only torch first (pinned, == requirements.txt) so the requirements install below
# finds it satisfied and never resolves the CUDA wheel from PyPI.
RUN pip install --upgrade pip \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 \
    && pip install -r /app/services/requirements.txt

# Bake the KB embedding model into the image (readOnlyRootFilesystem: no runtime
# download). Model + revision pinned; HF_HUB_OFFLINE makes a config/model mismatch
# fail loud at first use instead of reaching out to the internet.
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-base
ARG EMBEDDING_MODEL_REVISION=d128750597153bb5987e10b1c3493a34e5a4502a
ENV HF_HOME=/opt/hf
RUN python -c "import sys; from sentence_transformers import SentenceTransformer; SentenceTransformer(sys.argv[1], revision=sys.argv[2])" \
        "$EMBEDDING_MODEL" "$EMBEDDING_MODEL_REVISION" \
    && chmod -R a+rX /opt/hf
ENV HF_HUB_OFFLINE=1 \
    AGENTOS_EMBEDDING_MODEL=$EMBEDDING_MODEL \
    AGENTOS_EMBEDDING_MODEL_REVISION=$EMBEDDING_MODEL_REVISION

# Presidio NER requires a spaCy language model, baked in (no runtime download — needs
# egress, slow, not reproducible; TD-0280). PINNED by exact wheel URL, byte-identical in
# infra/docker/api.Dockerfile and infra/docker/worker.Dockerfile (the worker runs the same
# redaction during KB ingest) — scripts/ci/tests/test_docker_spacy_model_pin.py asserts it.
# en_core_web_sm 3.8.0 = the model line for spaCy 3.8.x (spacy-models compatibility.json,
# verified 2026-10-20); pip's resolver fails loud if the installed spaCy is incompatible.
ARG SPACY_MODEL_URL=https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
RUN pip install "$SPACY_MODEL_URL"

# The C toolchain only served the pip installs above; the runtime never compiles, and a
# container runs on the host kernel. Removing it drops linux-libc-dev (kernel headers, source
# package `linux`): its CVEs held a cached 6.12.118 in the image and blocked the prod ECR scan
# gate (#2853). libpq5 stays (libpq-dev's runtime library); psycopg[binary] ships its own.
RUN apt-mark manual libpq5 \
    && apt-get purge -y --auto-remove build-essential gcc g++ cpp make dpkg-dev \
        libc6-dev linux-libc-dev libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Non-root browser pool image (spec browser-record-multiuser-isolation §D-3 / R-3).
# Mirrors api.Dockerfile's proven pattern: OS deps (`--with-deps`) are installed
# while we are still root, then the browsers are installed into a shared,
# non-root-owned path so the pool can `USER 1000:1000` at runtime instead of root.
#
# `playwright install chromium --with-deps` apt-installs the Chromium runtime
# libraries (needs root) AND downloads the browser binaries (must land in a path
# uid 1000 can read). Pointing PLAYWRIGHT_BROWSERS_PATH at /opt/pw-browsers — the
# same path api.Dockerfile uses — keeps the browsers out of /root/.cache (which a
# non-root uid cannot reach) so the runtime user finds them.
#
# The base image (harbor.frt.vn/frt/python:3.12-slim) ships NO uid-1000 account,
# so we create one explicitly (api.Dockerfile relies on the Helm runAsUser alone;
# the pool adds a real passwd entry so HOME/$USER resolve and Chromium's
# profile/cache dirs work cleanly for the named non-root user).
RUN groupadd --gid 1000 pooluser \
    && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin pooluser \
    && mkdir -p /opt/pw-browsers \
    && chown -R 1000:1000 /opt/pw-browsers
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers
RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers playwright install chromium --with-deps \
    && chown -R 1000:1000 /opt/pw-browsers

# Nothing here runs perl. Debian has no fix for CVE-2026-151128 / CVE-2026-151129 (source package
# `perl`, CRITICAL in the prod ECR scan gate, #3407), so the base's perl-base leaves the image.
# Keep this after the LAST apt step: debconf needs perl.
RUN dpkg --purge --force-remove-essential --force-depends perl-base

COPY services /app/services
# Process IR / Rule IR JSON Schemas are read at runtime (spec teach-compose-v2 T-4/T-5).
COPY contracts/schemas /app/contracts/schemas
COPY templates /app/templates
COPY policies /app/policies
# The MCP tool contracts (one JSON per server) — the pack loader validates a v2 pack's
# allow_tools against them offline (workforce_seed/pack_tools.CONTRACT_DIR).
COPY tools/mcp_mock/fixtures /app/tools/mcp_mock/fixtures

# Ensure all app files are readable by the non-root runtime user (uid 1000).
RUN chmod -R a+rX /app

ENV PYTHONPATH=/app

# tini as PID1 reaps zombie children. The Playwright `run-server` browser-pool variant
# of this image orphans `[chrome-headless] <defunct>` chromium processes over hours
# (run-server does not wait() the browser subprocesses it spawns; orphaned zygote/
# renderer/gpu children reparent to PID1) — an init that reaps them keeps launches
# healthy. This is the k8s equivalent of Docker's `--init`, which Playwright's own
# Docker guidance recommends "to prevent zombie processes". Exec-form so SIGTERM
# passes straight to the app for graceful shutdown.
#
# IMPORTANT k8s semantics: a container that sets `command:` REPLACES this ENTRYPOINT
# (tini is dropped). The browser-pool Deployment therefore passes run-server via
# `args:` (NOT `command:`) so tini stays PID1 (see browser-deployment.yaml). The
# Temporal-worker Deployment keeps its explicit `command` — its in-process Chromium
# use is transient and properly closed via `browser.close()`, so it is not the
# accumulating-zombie source the pool is.
ENTRYPOINT ["/usr/bin/tini", "--"]

# Drop to the non-root pool user for the runtime (R-3). The Temporal worker and
# the browser pool share this image; both run safely as uid 1000 (the Temporal
# worker needs no root, and the pool's `playwright run-server` launches headless
# Chromium fine as a non-root user with the browsers under /opt/pw-browsers).
# tini runs fine as a non-root PID1 — reaping needs no privilege.
USER 1000:1000

CMD ["python", "-m", "services.runtime.worker"]
