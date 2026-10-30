# syntax=docker/dockerfile:1
# test.Dockerfile — the backend PYTEST image (spec dev-env-eks T-10, GitLab #1568): the PG-only
# suite runs as a Job INSIDE the dev EKS cluster (scripts/test-eks.sh), never against a DB on
# the developer machine (rule G13). Built by the in-cluster BuildKit (scripts/lib/eks-builder.sh).
#
# Context = a STAGING COPY of the git-visible tree (tracked + untracked-not-ignored files,
# tmp/test-eks/context — scripts/lib/test-eks.sh), filtered again by
# test.Dockerfile.dockerignore: no gitignored file (secrets, .env*, run state) can ever ship.
# This image is a test tool: never deployed, no secret inside (the PG password arrives at run
# time from a k8s Secret as PGPASSWORD).
#
# The dependency block below is BYTE-IDENTICAL to infra/docker/api.Dockerfile (same base, apt,
# torch, requirements.txt) so the tests import exactly the runtime's packages and the builder
# reuses the api layers — services/tests/test_test_eks.py asserts it.
# Extra test tools: git, jq (tests shell out to them), helm v4.3.1 (chart render tests; sha256
# checked, latest stable 2026-10-15), Playwright Chromium, the spaCy model and the KB embedding
# model (as in the api image).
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

COPY services/requirements.txt /app/services/requirements.txt
RUN pip install --upgrade pip \
    && pip install --index-url https://download.pytorch.org/whl/cpu torch==2.14.1 \
    && pip install -r /app/services/requirements.txt

# The KB embedding model, baked exactly as in infra/docker/api.Dockerfile (same model,
# revision, HF_HOME, HF_HUB_OFFLINE) — the real-model gates (@requires_embedding_model,
# the production_embedder golden fixtures) run on the model production serves instead of
# failing/skipping for want of it (#1611). The Job has no egress: offline is mandatory.
# services/tests/test_eks_build_test.py asserts this block is byte-identical to the api's.
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-base
ARG EMBEDDING_MODEL_REVISION=d128750597153bb5987e10b1c3493a34e5a4502a
ENV HF_HOME=/opt/hf
RUN python -c "import sys; from sentence_transformers import SentenceTransformer; SentenceTransformer(sys.argv[1], revision=sys.argv[2])" \
        "$EMBEDDING_MODEL" "$EMBEDDING_MODEL_REVISION" \
    && chmod -R a+rX /opt/hf
ENV HF_HUB_OFFLINE=1 \
    AGENTOS_EMBEDDING_MODEL=$EMBEDDING_MODEL \
    AGENTOS_EMBEDDING_MODEL_REVISION=$EMBEDDING_MODEL_REVISION

ARG SPACY_MODEL_URL=https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
RUN pip install "$SPACY_MODEL_URL"

RUN PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers playwright install chromium --with-deps
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers

ARG HELM_VERSION=v4.3.1
ARG HELM_SHA256=0403a88ae20913d11b10a2467b50087721fea7581736da6b9d3992f5357fe54b
RUN apt-get update && apt-get install -y --no-install-recommends git jq tini \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSLo /tmp/helm.tgz "https://get.helm.sh/helm-${HELM_VERSION}-linux-amd64.tar.gz" \
    && echo "${HELM_SHA256}  /tmp/helm.tgz" | sha256sum -c - \
    && tar -xzf /tmp/helm.tgz -C /tmp linux-amd64/helm \
    && install -m 755 /tmp/linux-amd64/helm /usr/local/bin/helm \
    && rm -rf /tmp/helm.tgz /tmp/linux-amd64

# Own NUMERIC user (the Job runs runAsNonRoot + runAsUser 10001); the tree is writable by it
# (tests create files under the checkout, e.g. tmp/). The checkout sits two levels deep like a
# developer's (some tests resolve ROOT.parents[1]); results go to /work/out (an emptyDir).
RUN groupadd -g 10001 tester && useradd -m -u 10001 -g 10001 -d /home/tester -s /bin/bash tester \
    && install -d -o 10001 -g 10001 /work /work/src /work/src/agentos
WORKDIR /work/src/agentos
COPY --chown=10001:10001 . /work/src/agentos
ENV PYTHONPATH=/work/src/agentos HOME=/home/tester
USER 10001:10001
# A git index of exactly the shipped files: tests that ask `git ls-files` (guardrail scans)
# run instead of skipping/failing. One local snapshot, no remote, no history.
RUN git init -q -b context . && git add -A \
    && git -c user.name=test-eks -c user.email=test-eks@localhost commit -qm "test-eks context"

ENTRYPOINT ["/usr/bin/tini", "--", "bash", "/work/src/agentos/scripts/test-eks/incluster-entrypoint.sh"]
