# example-hr MCP server. Build context = the agentos-mcps repo root:
#   docker build -f servers/example-hr/Dockerfile -t agentos-mcp-example-hr:dev .
# Same base + hardening as the platform mock (agentos tools/mcp_mock/Dockerfile).
FROM harbor.frt.vn/frt/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/sdk:/app/server \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

# Deps first so the layer caches across code edits.
COPY servers/example-hr/requirements.txt /app/server/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/server/requirements.txt

COPY sdk/agentos_mcp_sdk /app/sdk/agentos_mcp_sdk
COPY servers/example-hr/server.py servers/example-hr/catalog.json /app/server/

# Build-time gate: the catalog must satisfy the contract and match the handlers, so a
# broken image fails HERE, not at the first tools/list through the gateway.
RUN python -c "import server; server.create_app(mock=True); server.create_app(mock=False, upstream_url='http://build.invalid')"

# readOnlyRootFilesystem-friendly, non-root.
RUN chmod -R a+rX /app
USER 1000
EXPOSE 8000

ENTRYPOINT ["python", "/app/server/server.py"]
# The Deployment supplies --upstream-url (or --mock for a mock Deployment).
CMD ["--host", "0.0.0.0", "--port", "8000"]
