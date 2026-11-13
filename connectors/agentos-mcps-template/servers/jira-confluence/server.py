"""jira-confluence — the AgentOS MCP server for Jira + Confluence (type 2; spec mcp-enabler
T-3, T-8, R-9, R-12).

Code PORTED/COPIED from AI Context Engine (AIN repo ``ai-context-engine`` @5b8f1c86,
owner-approved copy) — attribution only: AgentOS never calls AI Context Engine at run
time. Port map: ``jira_handlers.py`` (Jira connector + tools), ``confluence_handlers.py``
(Confluence page + new access/page tools), ``credentials.py`` (BYOT header pattern),
``egress.py`` (egress guard pattern). Everything else — MCP protocol, bearer
requirement, validation, error shape, retries, metrics — is ``agentos_mcp_sdk``.

Run::

    python server.py --mock
    python server.py --jira-url https://jira.example.vn --confluence-url https://wiki.example.vn \
        --artifact-url http://minio.agentos.svc.cluster.local:9000 \
        --allowed-hosts jira.example.vn,wiki.example.vn,minio.agentos.svc.cluster.local

Configuration is CLI arguments (the Deployment ``args:``), never env reads, and there
is no default URL and no service token: the PAT arrives per call (``credentials``).
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from agentos_mcp_sdk import load_catalog
from agentos_mcp_sdk.server import build_app
from agentos_mcp_sdk.upstream import Upstream
from confluence_handlers import make_confluence_handlers
from egress import check_base_url, parse_allowed_hosts
from jira_handlers import make_jira_handlers

CATALOG_PATH = Path(__file__).with_name("catalog.json")


def create_app(*, mock: bool, jira_url: str | None = None, confluence_url: str | None = None,
               artifact_url: str | None = None, allowed_hosts: str | None = None,
               timeout_s: float = 15.0, transport: Any = None) -> Any:
    catalog = load_catalog(CATALOG_PATH)
    if mock:
        return build_app(catalog, {}, mock=True)
    if not (jira_url and confluence_url and artifact_url):
        # fail loud, no default upstream
        raise SystemExit("--jira-url, --confluence-url and --artifact-url are required "
                         "unless --mock")
    hosts = parse_allowed_hosts(allowed_hosts)
    jira_o = check_base_url(jira_url, hosts, what="--jira-url")
    conf_o = check_base_url(confluence_url, hosts, what="--confluence-url")
    art_o = check_base_url(artifact_url, hosts, what="--artifact-url")
    jira = Upstream("jira", jira_o.url, timeout_s=timeout_s, transport=transport)
    confluence = Upstream("confluence", conf_o.url, timeout_s=timeout_s, transport=transport)
    artifacts = Upstream("artifact-store", art_o.url, timeout_s=timeout_s, transport=transport)
    handlers = {**make_jira_handlers(jira, jira_o, artifacts, art_o),
                **make_confluence_handlers(confluence, jira, artifacts, art_o)}
    return build_app(catalog, handlers)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="jira-confluence MCP server")
    p.add_argument("--mock", action="store_true", help="answer from catalog fixtures")
    p.add_argument("--jira-url", help="Jira base URL (https)")
    p.add_argument("--confluence-url", help="Confluence base URL (https)")
    p.add_argument("--artifact-url", help="AgentOS artifact store origin (presigned GETs)")
    p.add_argument("--allowed-hosts", help="comma-separated egress allow-list (exact hosts)")
    p.add_argument("--timeout", type=float, default=15.0)
    p.add_argument("--host", default="0.0.0.0")  # noqa: S104 - container port, ClusterIP only
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s")
    import uvicorn

    app = create_app(mock=a.mock, jira_url=a.jira_url, confluence_url=a.confluence_url,
                     artifact_url=a.artifact_url, allowed_hosts=a.allowed_hosts,
                     timeout_s=a.timeout)
    # access_log off: request lines are not needed and headers are never logged anyway.
    uvicorn.run(app, host=a.host, port=a.port, log_level="info", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
