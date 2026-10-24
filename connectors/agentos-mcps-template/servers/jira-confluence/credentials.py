"""Per-call owner tokens (token_strategy ``skill_owner_secret``, spec mcp-enabler R-6/R-9).

Jira and Confluence do not accept the AgentOS Keycloak JWT; they take a personal
access token (PAT). The platform client hub resolves the PAT bound to THIS skill usage
(the worker owner's credential) and inserts it as a header the gateway allow-lists:

* ``X-Jira-Token``       — every Jira call;
* ``X-Confluence-Token`` — every Confluence call.

Pattern ported from AI Context Engine ``app/mcp/byot_middleware.py`` (AIN @5b8f1c86),
with one deliberate change: AI Context Engine fell back to a system token when the
header was missing (its AIN-965 bug: comments posted as the wrong author). Here a
missing header is a tool error BEFORE any upstream call — there is no service token,
no fallback to the gateway bearer, and the value is never logged, stored or echoed.
"""
from __future__ import annotations

from agentos_mcp_sdk.contract import ToolFailure
from agentos_mcp_sdk.server import CallContext

JIRA_TOKEN_HEADER = "X-Jira-Token"
CONFLUENCE_TOKEN_HEADER = "X-Confluence-Token"
#: Header names the gateway target must forward (deploy/gateway-target.yaml) and the
#: platform registers as ``mcp_servers.credential_headers`` for this server.
CREDENTIAL_HEADERS = (JIRA_TOKEN_HEADER, CONFLUENCE_TOKEN_HEADER)

_SYSTEM_LABEL = {JIRA_TOKEN_HEADER: "Jira", CONFLUENCE_TOKEN_HEADER: "Confluence"}


def owner_token(call: CallContext, header: str) -> str:
    """The owner's PAT for this call, or a fail-closed ``upstream_unauthorized``."""
    value = (call.headers.get(header.lower()) or "").strip()
    if not value or any(c in value for c in "\r\n\t "):
        system = _SYSTEM_LABEL[header]
        raise ToolFailure(
            "upstream_unauthorized",
            f"Chưa có kết nối {system} cho kỹ năng này (thiếu {header}) — chủ sở hữu nhân "
            f"viên số cần đăng ký token {system} của mình.")
    return value


__all__ = ["CONFLUENCE_TOKEN_HEADER", "CREDENTIAL_HEADERS", "JIRA_TOKEN_HEADER", "owner_token"]
