"""Gateway identity of a ``skill_owner_secret`` call (mcp-enabler OQ-A, R-8, R-12).

Harness component (rules.md §0): **Security**. A run started by a schedule, a ticket or a
handoff has no person and therefore no caller JWT, but the gateway runs ``jwtAuth:
strict``. The run acts as the OWNER (spec R-6/R-13), and the owner's authority towards
the upstream system is the PAT bound to THIS skill usage — not any token of ours. So on
the gateway path a ``skill_owner_secret`` call presents, for every trigger alike:

* ``Authorization: Bearer <platform service JWT>`` — the tenant's runtime client
  (``agentos-runtime-<tenant>``, client-credentials, audience ``agentos-api``, ``chain``
  claim). It only proves "this is AgentOS" to the gateway. The gateway's CEL RBAC lets
  that identity reach owner-secret targets ONLY (``values-local.yaml``); the target is
  AgentOS's own connector server, which never forwards the bearer to Jira/Confluence.
* the per-usage PAT header(s) from ``mcp_credentials_call.resolve_owner_identity``;
* ``X-AgentOS-Acting-As: <owner sub>`` — who the call acts for, for the gateway/connector
  access log (attribution only; authorisation already happened in AgentOS: assignment
  + binding + owner check).

The requester's own JWT is never used for an owner call (it would make the gateway
authorise the wrong principal) and no broad service token reaches an upstream system.
``legacy_http`` dials the connector directly and is unchanged (no service token at all).
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import Any

from .mcp_client_hub import CallIdentity, McpCallError

#: Attribution header (reserved: a credential header may never take this name).
ACTING_AS_HEADER = "X-AgentOS-Acting-As"


def service_bearer(tenant_id: str) -> str:
    """The tenant's runtime service JWT (minted + cached by ``keycloak_client``)."""
    from ..keycloak_client import get_runtime_keycloak_client

    if not tenant_id:
        raise McpCallError("Không xác định được đơn vị để lấy danh tính nền tảng.",
                           reason="auth")
    try:
        return get_runtime_keycloak_client(tenant_id).get_token()
    except RuntimeError as exc:
        # The message names the client, never a secret (keycloak_client contract).
        raise McpCallError(f"Không lấy được danh tính nền tảng cho cổng MCP ({exc}).",
                           reason="auth") from None


def _transport() -> str:
    from services.api.config_integrations import get_mcp_transport

    try:
        return get_mcp_transport()
    except ValueError as exc:
        raise McpCallError(str(exc), reason="policy") from exc


async def owner_identity(policy: Any, *, principal_token: str | None, vault: Any,
                         worker_id: str | None, conn: Any,
                         usage: dict[str, Any]) -> CallIdentity:
    """The ``skill_owner_secret`` identity for the configured wire path.

    The binding is resolved FIRST (a missing/expired binding refuses with zero network
    calls, Keycloak included); the service JWT is minted off the event loop."""
    from .mcp_credentials_call import resolve_owner_identity

    identity = resolve_owner_identity(policy, principal_token=principal_token, vault=vault,
                                      worker_id=worker_id, conn=conn, usage=usage)
    if _transport() != "gateway":
        return identity
    bearer = await asyncio.to_thread(service_bearer, policy.tenant_id)
    return replace(identity, token=bearer,
                   headers={**identity.headers, ACTING_AS_HEADER: identity.sub or ""})


__all__ = ["ACTING_AS_HEADER", "owner_identity", "service_bearer"]
