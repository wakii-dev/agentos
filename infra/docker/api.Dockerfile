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
        build-essential libpq-dev curl media-types \
    && rm -rf /var/lib/apt/lists/*

# Install from the single source of truth (services/requirements.txt) so the
# image can't drift from the code's imports (the hardcoded list previously
# omitted jsonschema/sse-starlette/langgraph and crashed at startup). Copy only
# the requirements file first so this heavy layer stays cached across code edits.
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

RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers playwright install chromium --with-deps
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers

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
# The mock's contract code (stdlib + jsonschema, never the MCP SDK in server.py): the
# maintainer trial (skills/maintainer_cli `trial`) runs each MCP library entry on it.
COPY tools/__init__.py /app/tools/__init__.py
COPY tools/mcp_mock/__init__.py tools/mcp_mock/contract.py tools/mcp_mock/records.py \
     tools/mcp_mock/file_refs.py tools/mcp_mock/reflects.py tools/mcp_mock/answers.py \
     tools/mcp_mock/selectors.py tools/mcp_mock/contract_tool_error.py \
     /app/tools/mcp_mock/
COPY scripts /app/scripts

# Ensure all files are readable by non-root user (pod runs as uid 1000)
RUN chmod -R a+rX /app

ENV PYTHONPATH=/app

EXPOSE 8000

# R-37 / T-39 (ADR-0067 §2.6): Granian is the core HTTP server.
#
# WHY: the measured ceiling was ~5.3 rps/pod because the previous ASGI server ran ONE
# event loop that pegged one core at a 1500m limit
# (docs/_handoff/enterprise-scale-25k-stage-2-perf-done.md). That is a single-process
# limit, not "Python is slow", so the fix is a server that (a) handles HTTP/connection
# work in Rust instead of Python, and (b) runs N real interpreter PROCESSES behind one
# listening socket. R-37 gates this file on the old server's name being absent.
#
# FLAGS (verified against `granian --help`, granian 2.8.4, 2026-10-15):
#   --interface asgi  REQUIRED: granian's own default is `rsgi`, which would not speak
#                     ASGI to a FastAPI app. Omitting this is a silent 500 factory.
#   APP is POSITIONAL (`granian [OPTIONS] APP`) — keep it last.
#   --loop auto       picks uvloop when installed (it is, via the ASGI extras already in
#                     requirements.txt: uvloop 0.23.0), else asyncio. Same loop as before.
#
# WORKER COUNT IS DELIBERATELY NOT SET HERE. Every granian flag has an env var, so the
# chart controls processes via GRANIAN_WORKERS (infra/helm/agentos-api values `granian.workers`)
# with no image rebuild and no bespoke config plumbing. The chart default stays 1 because
# granian workers do NOT share memory and one api path is still per-process state:
#   services/api/routes_recording.py:34 `_active_recordings: dict[str, dict]` is a
#   module-level per-process dict, while the recording owner is stamped as
#   `config.self_pod_addr()` = this POD's IP (services/runtime/recording_live_store.py:81).
#   With N>1 workers every worker answers on the same pod IP, so a request for a recording
#   owned by worker 1 that lands on worker 2 reads "owner == me", misses the local registry
#   and takes the state-loss branch (4010/4012) instead of a proxy hop to the real owner.
#   Raising workers is safe for the stateless/KB traffic the perf scenario drives; making it
#   the default needs the registry to be cross-process first (see TD in the handoff).
CMD ["granian", "--interface", "asgi", "--host", "0.0.0.0", "--port", "8000", \
     "--loop", "auto", "services.api.app:app"]
