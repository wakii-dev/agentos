# mcp-mock — generic mock MCP servers (every tools/mcp_mock/fixtures/*.json). In-cluster only.
# Build locally:  docker build -f tools/mcp_mock/Dockerfile -t mcp-mock:dev .
# (build context = repo root, so the tools/ package is copied in.)
#
# ONE image serves every mock: `--server <key>` (one fixture) or `--server all` (every
# fixture under /<key>/…), chosen at start (see infra/kind/mcp-mocks.yaml). No env-var
# config, so there is nothing to drift.
# Base registry: harbor by default; the in-cluster EKS builder passes
# BASE_REGISTRY=docker.io/library (scripts/lib/eks-builder.sh, spec dev-env-eks T-10).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# Deps first so the layer caches across code edits. This closure is deliberately
# SEPARATE from services/requirements.txt — the MCP SDK conflicts with the API
# image's starlette pin (see tools/mcp_mock/requirements.txt for the evidence).
COPY tools/mcp_mock/requirements.txt /app/tools/mcp_mock/requirements.txt
RUN pip install --upgrade pip \
    && pip install -r /app/tools/mcp_mock/requirements.txt

# The package (import path tools.mcp_mock.server). __init__.py makes tools a pkg.
COPY tools/__init__.py /app/tools/__init__.py
COPY tools/mcp_mock /app/tools/mcp_mock

# Build-time gate: every fixture must pass the contract check (tools/mcp_mock/contract.py)
# and round-trip through mcp.types.Tool. An image that cannot construct its own tools fails
# HERE rather than at the first golden step — and this is the only place the
# Tool(**d) wrapping is exercised, since the SDK is absent from the main venv.
RUN python -m tools.mcp_mock.server --selftest

# readOnlyRootFilesystem-friendly: all files world-readable, runs as non-root.
RUN chmod -R a+rX /app
USER 1000

ENV PYTHONPATH=/app
EXPOSE 8000

# --server is REQUIRED; the manifest supplies it. Starting with no args exits
# non-zero with the list of valid keys rather than silently serving the wrong one.
ENTRYPOINT ["python", "-m", "tools.mcp_mock.server"]
CMD ["--host", "0.0.0.0", "--port", "8000"]
