"""Worker side of the external-zone steps the api may not make (spec mcp-external-gateway
AD-ORCH-1, R-4/R-5, T-8 IR-1/IR-4, T-9 IR-1).

Harness component (rules.md §0): **Security** (only worker pods reach the external
gateway; tokens move vault → gateway inside this process, never through Temporal
history) + **Orchestration** (one durable activity per step, a scheduled refresh tick).

``vendor_oauth_op(payload)`` — the ONE activity behind ``VendorOAuthOpWorkflow``::

    {"op": "start",      "tenant_id", "owner_sub", "server_key", "environment",
                         "portal_base", "consent_text_version", "label", "acting_tenant"}
        → {"authorize_url", "expires_in"}
    {"op": "complete",   "owner_sub", "server_key", "state"}  → {"connected": [metadata]}
    {"op": "disconnect", "tenant_id", "credential_id", "actor", "is_admin", "acting_tenant"}
        → {"status", "credential_id", "bindings_revoked", "vendor_revoke"}
    {"op": "catalog_refresh", "tenant_id", "actor"}         → RefreshReport.as_dict()

Every op calls the hidden ``vendor-oauth`` tools (or ``tools/list``) on the external
gateway as the tenant's runtime identity carrying the external audience
(``mcp_external_identity.external_bearer``). A flow refusal leaves as a non-retryable
``ApplicationError`` of type ``VendorOAuthRefused`` (details ``[code, message]``); a
gateway refusal of the refresh as type ``McpCallError`` (details ``[reason, message]``).
Neither message ever carries a secret (none is formatted into one).
"""
from __future__ import annotations

import logging
from typing import Any

from temporalio import activity
from temporalio.exceptions import ApplicationError

from ..vendor_oauth_workflow import OP_ACTIVITY, REFRESH_ACTIVITY, REFUSED_TYPE

logger = logging.getLogger("agentos.runtime.tools.vendor_oauth_worker")

MCP_ERROR_TYPE = "McpCallError"
#: The refresh tick's Temporal Schedule (deterministic id ⇒ arming twice updates it).
REFRESH_SCHEDULE_ID = "job:vendor-oauth-refresh"
REFRESH_EVERY_MINUTES = 10
OPS = ("start", "complete", "disconnect", "catalog_refresh")


def caller_for(tenant_id: str) -> Any:
    """The hidden-tool caller over the external gateway as ``tenant_id``'s runtime identity."""
    from .mcp_external_identity import external_bearer, external_endpoint
    from .vendor_oauth_ops import gateway_caller

    return gateway_caller(external_endpoint(), external_bearer(tenant_id))


def _state_tenant(conn, state: str) -> str:
    """The tenant of a pending ``state`` (``complete`` names only the state)."""
    from .vendor_oauth import VendorOAuthRefused, _hash
    from .vendor_oauth_ddl import TABLE_STATES

    with conn.cursor() as cur:
        cur.execute(f"SELECT tenant_id FROM {TABLE_STATES} WHERE state_hash = %s",
                    (_hash(str(state or "")),))
        row = cur.fetchone()
    if row is None:
        raise VendorOAuthRefused("invalid_state", "Phiên kết nối không hợp lệ hoặc đã hết hạn "
                                 "— hãy bấm \"Kết nối\" lại.")
    return str(row["tenant_id"])


async def run_op(conn, vault: Any, payload: dict[str, Any], *,
                 caller_factory: Any = caller_for) -> dict[str, Any]:
    """Run one op (store/vault/caller injectable for tests). Returns metadata only."""
    from . import vendor_oauth, vendor_oauth_ops
    from .mcp_catalog_sync import refresh_catalog
    from .mcp_catalog_zone import EXTERNAL_ZONE

    op = str(payload.get("op") or "")
    if op == "start":
        tenant = str(payload["tenant_id"])
        return await vendor_oauth.start_connect(
            conn, vault, tenant_id=tenant, owner_sub=str(payload["owner_sub"]),
            server_key=str(payload["server_key"]), environment=str(payload["environment"]),
            portal_base=str(payload["portal_base"]),
            consent_text_version=str(payload.get("consent_text_version") or ""),
            label=str(payload.get("label") or ""), acting_tenant=payload.get("acting_tenant"),
            caller=caller_factory(tenant))
    if op == "complete":
        state = str(payload.get("state") or "")
        rows = await vendor_oauth.complete_connect(
            conn, vault, server_key=str(payload["server_key"]),
            owner_sub=str(payload["owner_sub"]), state=state,
            caller=caller_factory(_state_tenant(conn, state)))
        return {"connected": [vendor_oauth_ops.connection_out(r) for r in rows]}
    if op == "disconnect":
        tenant = str(payload["tenant_id"])
        return await vendor_oauth_ops.disconnect(
            conn, vault, tenant_id=tenant, credential_id=str(payload["credential_id"]),
            actor=str(payload["actor"]), is_admin=bool(payload.get("is_admin")),
            acting_tenant=payload.get("acting_tenant"), caller=caller_factory(tenant))
    if op == "catalog_refresh":
        from .mcp_external_identity import external_bearer

        tenant = str(payload["tenant_id"])
        report = await refresh_catalog(conn, tenant_id=tenant, token=external_bearer(tenant),
                                       actor=str(payload["actor"]), zone=EXTERNAL_ZONE)
        return report.as_dict()
    raise vendor_oauth.VendorOAuthRefused("unknown_op", f"Thao tác {op!r} không hỗ trợ.")


def as_application_error(exc: Exception) -> ApplicationError | None:
    """A refusal → its non-retryable Temporal form (``None`` for anything else)."""
    from .mcp_client_hub import McpCallError
    from .vendor_oauth import VendorOAuthRefused

    if isinstance(exc, VendorOAuthRefused):
        message = str(exc).split(": ", 1)[-1]
        return ApplicationError(message, exc.code, message, type=REFUSED_TYPE,
                                non_retryable=True)
    if isinstance(exc, McpCallError):
        return ApplicationError(str(exc), exc.reason, str(exc), type=MCP_ERROR_TYPE,
                                non_retryable=True)
    return None


@activity.defn(name=OP_ACTIVITY)
async def vendor_oauth_op(payload: dict[str, Any]) -> dict[str, Any]:
    from ..session_vault import SessionVault
    from ..store import Store

    if str(payload.get("op") or "") not in OPS:
        raise ApplicationError("unknown op", "unknown_op", "unknown op", type=REFUSED_TYPE,
                               non_retryable=True)
    try:
        with Store()._conn() as conn:
            return await run_op(conn, SessionVault(), payload)
    except Exception as exc:  # guardrail-ignore: refusals re-raised non-retryable, rest as is
        mapped = as_application_error(exc)
        if mapped is None:
            raise
        raise mapped from None


async def refresh_tick(conn, vault: Any, *, caller_factory: Any = caller_for) -> dict[str, Any]:
    """Refresh every vendor token close to expiry (``vendor_oauth_ops.refresh_due``). The
    hidden OAuth tools carry no tenant data (the vendor token travels in its header), so
    the call identity is the runtime identity of the first tenant with a due row."""
    from . import vendor_oauth_store as vstore
    from .vendor_oauth import REFRESH_LEAD_S
    from .vendor_oauth_ops import refresh_due

    due = vstore.due_for_refresh(conn, lead_s=REFRESH_LEAD_S)
    if not due:
        return {"due": 0, "outcomes": {}, "failed": []}
    return await refresh_due(conn, vault, caller=caller_factory(str(due[0]["tenant_id"])))


@activity.defn(name=REFRESH_ACTIVITY)
async def vendor_oauth_refresh_tick() -> dict[str, Any]:
    from ..session_vault import SessionVault
    from ..store import Store

    with Store()._conn() as conn:
        result = await refresh_tick(conn, SessionVault())
    logger.info("vendor refresh tick: due=%s outcomes=%s", result["due"], result["outcomes"])
    return {k: result[k] for k in ("due", "outcomes")} | {"failed": len(result["failed"])}


def build_refresh_schedule(*, task_queue: str = "agentos-default"):
    """Every :data:`REFRESH_EVERY_MINUTES` minutes, overlap SKIP (one tick at a time)."""
    from datetime import timedelta

    from temporalio.client import (Schedule, ScheduleActionStartWorkflow, ScheduleIntervalSpec,
                                   ScheduleOverlapPolicy, SchedulePolicy, ScheduleSpec)

    from ..vendor_oauth_workflow import REFRESH_WORKFLOW

    return Schedule(
        action=ScheduleActionStartWorkflow(REFRESH_WORKFLOW, id=f"{REFRESH_SCHEDULE_ID}:run",
                                           task_queue=task_queue),
        spec=ScheduleSpec(intervals=[ScheduleIntervalSpec(
            every=timedelta(minutes=REFRESH_EVERY_MINUTES))]),
        policy=SchedulePolicy(overlap=ScheduleOverlapPolicy.SKIP))


VENDOR_OAUTH_ACTIVITIES = [vendor_oauth_op, vendor_oauth_refresh_tick]

__all__ = ["MCP_ERROR_TYPE", "OPS", "REFRESH_SCHEDULE_ID", "VENDOR_OAUTH_ACTIVITIES",
           "as_application_error", "build_refresh_schedule", "caller_for", "refresh_tick",
           "run_op", "vendor_oauth_op", "vendor_oauth_refresh_tick"]
