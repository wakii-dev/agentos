"""Who the worker is towards the EXTERNAL MCP gateway (spec mcp-external-gateway R-4, T-10).

Harness component (rules.md §0): **Security**. The external gateway runs ``jwtAuth: strict``
with its OWN audience ``agentos-mcp-external-gateway`` (never ``agentos-api``, chart guard).
The worker presents the tenant's runtime service identity (``agentos-runtime-<tenant>``,
client credentials) minted with the OPTIONAL client scope :data:`EXTERNAL_SCOPE`, whose
audience mapper adds the external audience. A default runtime token (the one that goes to
the internal gateway and to ``agentos-api``) never carries that audience, so it cannot be
replayed at the external zone.

AD-ORCH-1: api pods have no route to the external gateway (R-4), so EVERY caller of it —
tool calls, vendor OAuth exchange/refresh/revoke, the external catalog refresh — runs in
the worker, through :func:`external_bearer`.
"""
from __future__ import annotations

#: The external gateway's JWT audience (chart ``jwtAuth.audiences``).
EXTERNAL_AUDIENCE = "agentos-mcp-external-gateway"
#: Keycloak OPTIONAL client scope carrying the audience mapper for :data:`EXTERNAL_AUDIENCE`
#: (realm template + ``infra/keycloak/provision-mcp-external-scope.py``).
EXTERNAL_SCOPE = "agentos-mcp-external-gateway"


def external_endpoint() -> str:
    """The external gateway URL, or a ``policy`` refusal — never the internal gateway."""
    from services.api.config_integrations import get_mcp_external_gateway_url

    from .mcp_client_hub import McpCallError

    url = get_mcp_external_gateway_url()
    if not url:
        raise McpCallError("Chưa cấu hình cổng MCP vùng ngoài "
                           "(AGENTOS_MCP_EXTERNAL_GATEWAY_URL).", reason="policy")
    return url


def external_bearer(tenant_id: str) -> str:
    """The tenant's runtime JWT carrying the external audience (minted + cached)."""
    from ..keycloak_client import get_runtime_keycloak_client
    from .mcp_client_hub import McpCallError

    if not tenant_id:
        raise McpCallError("Không xác định được đơn vị để lấy danh tính cổng vùng ngoài.",
                           reason="auth")
    try:
        return get_runtime_keycloak_client(tenant_id, scope=EXTERNAL_SCOPE).get_token()
    except RuntimeError as exc:
        # The message names the client, never a secret (keycloak_client contract).
        raise McpCallError(f"Không lấy được danh tính cho cổng vùng ngoài ({exc}).",
                           reason="auth") from None


__all__ = ["EXTERNAL_AUDIENCE", "EXTERNAL_SCOPE", "external_bearer", "external_endpoint"]
