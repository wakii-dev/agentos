# jira-confluence MCP server. Build context = the agentos-mcps repo root:
#   docker build -f servers/jira-confluence/Dockerfile -t agentos-mcp-jira-confluence:dev .
# Same base + hardening as servers/example-hr.
FROM harbor.frt.vn/frt/python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app/sdk:/app/server \
    TZ=Asia/Ho_Chi_Minh

WORKDIR /app

COPY servers/jira-confluence/requirements.txt /app/server/requirements.txt
RUN pip install --upgrade pip && pip install -r /app/server/requirements.txt

COPY sdk/agentos_mcp_sdk /app/sdk/agentos_mcp_sdk
COPY servers/jira-confluence/server.py servers/jira-confluence/catalog.json \
     servers/jira-confluence/credentials.py servers/jira-confluence/egress.py \
     servers/jira-confluence/jira_handlers.py servers/jira-confluence/confluence_handlers.py \
     /app/server/

# Build-time gate: catalog satisfies the contract and matches the handlers.
RUN python -c "import server; server.create_app(mock=True); server.create_app(mock=False, jira_url='https://jira.build.invalid', confluence_url='https://wiki.build.invalid', artifact_url='https://artifacts.build.invalid', allowed_hosts='jira.build.invalid,wiki.build.invalid,artifacts.build.invalid')"

RUN chmod -R a+rX /app
USER 1000
EXPOSE 8000

ENTRYPOINT ["python", "/app/server/server.py"]
# The Deployment supplies --mock, or --jira-url/--confluence-url/--artifact-url/--allowed-hosts.
CMD ["--host", "0.0.0.0", "--port", "8000"]
