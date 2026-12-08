# mail MCP server (spec mail-worker T-3). Build context = the AGENTOS repo root, because the
# Graph client is the agentos package services/runtime/m365_connector (stdlib-only core,
# no second Graph client):
#   docker build -f connectors/agentos-mcps-template/servers/mail/Dockerfile -t agentos-mcp-mail:dev .
# Same base + hardening as servers/jira-confluence. AgentOS builds it with the in-cluster EKS
# builder, which passes BASE_REGISTRY=docker.io/library (scripts/lib/eks-builder.sh).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/sdk:/app/server:/app/lib \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

COPY connectors/agentos-mcps-template/servers/mail/requirements.txt /app/server/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/server/requirements.txt

COPY connectors/agentos-mcps-template/sdk/agentos_mcp_sdk /app/sdk/agentos_mcp_sdk
COPY services/runtime/m365_connector /app/lib/m365_connector
COPY connectors/agentos-mcps-template/servers/mail/server.py \
     connectors/agentos-mcps-template/servers/mail/mail_asgi.py \
     connectors/agentos-mcps-template/servers/mail/mail_config.py \
     connectors/agentos-mcps-template/servers/mail/mail_graph.py \
     connectors/agentos-mcps-template/servers/mail/mail_handlers.py \
     connectors/agentos-mcps-template/servers/mail/mail_store.py \
     /app/server/
COPY connectors/agentos-mcps-template/servers/mail/catalogs /app/server/catalogs

# Build-time gate: catalogs satisfy the contract and every module imports.
RUN python -c "import server, mail_handlers, mail_graph, mail_store, mail_config; \
from agentos_mcp_sdk import load_catalog; [load_catalog(p) for p in server.CATALOGS.values()]"

RUN chmod -R a+rX /app
USER 1000
EXPOSE 8000

ENTRYPOINT ["python", "/app/server/server.py"]
# The Deployment supplies the three --*-key-file args and either --mock or the real settings.
CMD ["--host", "0.0.0.0", "--port", "8000"]
