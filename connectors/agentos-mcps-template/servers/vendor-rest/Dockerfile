# vendor-rest — the generic external-zone MCP adapter. Build context = the agentos-mcps repo root:
#   docker build -f servers/vendor-rest/Dockerfile -t agentos-mcp-vendor-rest:dev .
# Same base + hardening as servers/jira-confluence. Profiles and catalogs are NOT baked in:
# the external-gateway chart (T-3) mounts them as a ConfigMap (--profiles-dir / --catalog-dir),
# app secrets as a Secret (--app-credentials-dir). Adding a vendor never rebuilds this image.
# AgentOS builds it with the in-cluster EKS builder (scripts/deploy-fast.sh mcp-vendor-rest),
# which cannot reach harbor and passes BASE_REGISTRY=docker.io/library (scripts/lib/eks-builder.sh).
ARG BASE_REGISTRY=harbor.frt.vn/frt
FROM ${BASE_REGISTRY}/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/sdk:/app/server \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

COPY servers/vendor-rest/requirements.txt /app/server/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/server/requirements.txt

COPY sdk/agentos_mcp_sdk /app/sdk/agentos_mcp_sdk
COPY servers/vendor-rest/server.py servers/vendor-rest/vr_asgi.py servers/vendor-rest/vr_auth.py \
     servers/vendor-rest/vr_egress.py servers/vendor-rest/vr_engine.py \
     servers/vendor-rest/vr_mapping.py servers/vendor-rest/vr_profile.py \
     servers/vendor-rest/vr_registry.py servers/vendor-rest/vr_relay.py \
     servers/vendor-rest/vr_oauth.py servers/vendor-rest/vr_oauth_spec.py \
     servers/vendor-rest/vr_limits.py \
     servers/vendor-rest/oauth_catalog.json \
     /app/server/

# Build-time gate: every module imports against the pinned SDK.
RUN python -c "import server, vr_registry, vr_engine, vr_asgi, vr_oauth, vr_limits"

RUN chmod -R a+rX /app
USER 1000
EXPOSE 8000

ENTRYPOINT ["python", "/app/server/server.py"]
# The Deployment supplies --profiles-dir/--catalog-dir/--environment/--allowed-hosts/--egress-proxy.
CMD ["--host", "0.0.0.0", "--port", "8000"]
