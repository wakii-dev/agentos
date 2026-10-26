"""Vendor connection operations after "Kết nối" (spec mcp-external-gateway T-8, R-5):
disconnect (vendor-side + local revoke), the scheduled refresh, the wire shape, and the
concrete gateway caller of the hidden OAuth tools.

Harness component (rules.md §0): **Governance** (revoke always lands locally; a refresh
failure is audited + reported, never a silent extension) + **Security** (tokens are read
only as the platform OAuth service identity and only to hand them to the hidden tool in
its token header — never into arguments, logs or a response).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from . import vendor_oauth_store as vstore
from .mcp_credentials import CredentialRefused, revoke_credential
from .vendor_oauth import (
    OAUTH_TARGET, REFRESH_LEAD_S, VENDOR_OAUTH_EVENTS, OAuthToolCaller, VendorOAuthRefused,
    get_caller,
)


def secret_header(conn, server_key: str) -> str:
    """The header the adapter reads a hidden OAuth tool's token from: the vendor profile's
    ``auth.token_header`` (``mcp_catalog_zone.token_header`` — one reading, T-13 B1)."""
    from .mcp_catalog_zone import token_header

    with conn.cursor() as cur:
        return token_header(cur, server_key)


async def disconnect(conn, vault: Any, *, tenant_id: str, credential_id: str, actor: str,
                     is_admin: bool = False, acting_tenant: str | None = None,
                     caller: OAuthToolCaller | None = None) -> dict[str, Any]:
    """Revoke at the vendor (best effort, when its profile says how) THEN locally: the
    credential, every binding using it, and both vault keys — the local revoke happens
    whatever the vendor answers (never left connected because the vendor was down)."""
    row = vstore.get_vendor_credential(conn, tenant_id=tenant_id, credential_id=credential_id)
    if row is None:
        raise VendorOAuthRefused("unknown_credential", "Không có kết nối này.")
    vendor = "skipped"
    if row["status"] != "revoked":
        token = None
        try:
            token = vstore.load_token(vault, tenant_id=tenant_id, key=row["vault_ref"])
        except PermissionError:
            vendor = "unreadable"
        if token:
            try:
                out = await (caller or get_caller())(
                    "oauth_revoke", {"server_key": row["server_key"]}, secret=token,
                    secret_header=secret_header(conn, row["server_key"]))
                vendor = "revoked" if out.get("revoked") else "unsupported"
            except Exception:  # guardrail-ignore: best effort; counted, local revoke follows
                vendor = "failed"
    try:
        unbound = revoke_credential(conn, vault, tenant_id=tenant_id,
                                    credential_id=credential_id, actor=actor,
                                    is_admin=is_admin, acting_tenant=acting_tenant)
    except CredentialRefused as exc:
        raise VendorOAuthRefused(exc.code, str(exc).split(": ", 1)[-1]) from exc
    VENDOR_OAUTH_EVENTS.labels(row["server_key"], "disconnect", vendor).inc()
    return {"status": "revoked", "credential_id": credential_id, "bindings_revoked": unbound,
            "vendor_revoke": vendor}


async def refresh_due(conn, vault: Any, *, caller: OAuthToolCaller | None = None,
                      caller_factory: Callable[[str], OAuthToolCaller] | None = None,
                      lead_s: int = REFRESH_LEAD_S,
                      now: datetime | None = None) -> dict[str, Any]:
    """Scheduled tick: refresh every vendor token ending within ``lead_s``. A failure is
    audited + counted and leaves the row to expire (readiness then turns red and the
    owner is told to reconnect) — never a silent extension. ``caller_factory(tenant)``
    gives each row the caller of ITS tenant's identity (one per tenant per tick, T-13
    B6); ``caller`` (one for every row) wins when given."""
    rows = vstore.due_for_refresh(conn, lead_s=lead_s, now=now)
    outcomes: dict[str, int] = {}
    failed: list[dict[str, Any]] = []
    callers: dict[str, OAuthToolCaller] = {}
    for row in rows:
        outcome = "refreshed"
        try:
            secret = vstore.load_token(vault, tenant_id=row["tenant_id"],
                                       key=row["refresh_vault_ref"])
            if not secret:
                raise VendorOAuthRefused("no_refresh_token", "missing")
            tenant = str(row["tenant_id"])
            if caller is None and tenant not in callers:
                callers[tenant] = caller_factory(tenant) if caller_factory else get_caller()
            tokens = await (caller or callers[tenant])(
                "oauth_refresh", {"server_key": row["server_key"]}, secret=secret,
                secret_header=secret_header(conn, row["server_key"]))
            vstore.store_refreshed(conn, vault, row=row, tokens=tokens, now=now)
        except Exception as exc:  # guardrail-ignore: per-row isolation; audited + counted
            outcome = "failed"
            reason = getattr(exc, "code", None) or getattr(exc, "reason", None) or \
                type(exc).__name__
            conn.rollback()
            vstore.record_refresh_failure(conn, row=row, reason=str(reason)[:40])
            failed.append({k: row[k] for k in ("id", "tenant_id", "owner_sub", "server_key",
                                                "label", "expires_at")})
        outcomes[outcome] = outcomes.get(outcome, 0) + 1
        VENDOR_OAUTH_EVENTS.labels(row["server_key"], "refresh", outcome).inc()
    return {"due": len(rows), "outcomes": outcomes, "failed": failed}


def connection_out(row: dict[str, Any]) -> dict[str, Any]:
    """Wire shape of one vendor connection: metadata only."""
    keys = ("id", "tenant_id", "owner_sub", "server_key", "label", "credential_kind",
            "account_kind", "account_ref", "scopes", "status", "expires_at",
            "refresh_expires_at", "last_refreshed_at", "refreshable", "consent_at",
            "consent_text_version", "created_by", "created_at", "updated_at", "revoked_at",
            "revoked_by")
    return {k: (row.get(k).isoformat() if isinstance(row.get(k), datetime) else row.get(k))
            for k in keys}


def gateway_caller(endpoint: str, token: str, *, timeout_s: float = 20.0) -> OAuthToolCaller:
    """The concrete caller over the ONE MCP wire (``mcp_wire.call_tool``): the hidden tool
    ``vendor-oauth_<tool>`` on the external gateway, with the admin identity ``token``.
    T-10 supplies ``endpoint`` + ``token`` through :func:`set_caller_factory`. A token
    travels ONLY in the header the caller names (the vendor profile's, :func:`secret_header`)
    — no guessed default: a token without a header is refused before the dial (T-13 B1)."""
    from .mcp_wire import call_tool, gateway_tool_name

    async def call(tool: str, arguments: dict[str, Any], *, secret: str | None = None,
                   secret_header: str | None = None) -> dict[str, Any]:
        if secret and not secret_header:
            raise VendorOAuthRefused("token_header", "Thiếu tên header mang token của hãng.")
        return await call_tool(endpoint, gateway_tool_name(OAUTH_TARGET, tool), arguments,
                               token=token, timeout_s=timeout_s, repeatable=False,
                               extra_headers={secret_header: secret} if secret else None)

    return call


__all__ = ["connection_out", "disconnect", "gateway_caller", "refresh_due", "secret_header"]
