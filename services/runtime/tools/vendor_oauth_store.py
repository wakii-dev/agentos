"""Vendor connection rows + their vault keys (spec mcp-external-gateway T-8, R-5).

Harness component (rules.md §0): **Security** (token values only in the vault, scope
``mcp-ext``) + **Governance** (one ``mcp_credentials`` row per vendor account, owner-
bound, consented; binding, readiness, revocation and the owner-change trigger are the
existing ``mcp_credentials`` machinery) + **Observability** (an ``audit_events`` row per
write, ids only).

A vendor connection IS an owner credential (``credential_kind = 'vendor_oauth'``): the
same table, the same ``skill_credential_bindings``, the same run-time resolver. What is
different lives here: the account columns, the refresh key, and the vault namespace

    ``api_cred:<tenant>:mcp-ext.<credential_id>:vendor_access``   (``vault_ref``)
    ``api_cred:<tenant>:mcp-ext.<credential_id>:vendor_refresh``  (``refresh_vault_ref``)

Both keys are bound to :data:`SERVICE_ID` — the platform's own OAuth service identity,
the only reader of a refresh token (refresh job, vendor-side revoke) — through the
vault's existing worker binding, so no read path bypasses the vault's gates. A skill
usage's worker is bound to the ACCESS key only, by ``bind_credential`` (as for a PAT).

Nothing here returns or logs a value: callers get metadata rows.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from ..api_credentials import api_secret_key, op_ref
from .mcp_credentials import MAX_CREDENTIAL_DAYS
from .mcp_credentials_ddl import ACCOUNT_KINDS, ACCOUNT_REF_PATTERN, TABLE_CREDENTIALS
from .vendor_profiles import VAULT_KINDS, VAULT_SCOPE

#: The platform's OAuth service identity on the vault's worker binding (not a worker row).
SERVICE_ID = "system-vendor-oauth"
ACCESS_KIND, REFRESH_KIND = VAULT_KINDS
CREDENTIAL_KIND = "vendor_oauth"
#: Source system label on the vault row.
VAULT_SOURCE = VAULT_SCOPE

VENDOR_COLS = ("id, tenant_id, owner_sub, server_key, label, credential_kind, account_kind, "
               "account_ref, scopes, CASE WHEN status = 'active' AND expires_at <= NOW() "
               "THEN 'expired' ELSE status END AS status, expires_at, refresh_expires_at, "
               "last_refreshed_at, (refresh_vault_ref IS NOT NULL) AS refreshable, "
               "consent_at, consent_text_version, created_by, created_at, updated_at, "
               "revoked_at, revoked_by")


def vault_key(tenant_id: str, credential_id: str, kind: str) -> str:
    """The canonical ``api_credentials`` key of one vendor token (one spelling)."""
    if kind not in VAULT_KINDS:
        raise ValueError(f"unknown vendor vault kind {kind!r}")
    return api_secret_key(tenant_id, op_ref(VAULT_SCOPE, credential_id), kind)


def put_token(vault: Any, *, tenant_id: str, credential_id: str, kind: str, value: str,
              owner_sub: str) -> str:
    """Store one token value (Fernet at rest) and bind it to :data:`SERVICE_ID`."""
    text = (value or "").strip()
    if not text or any(c in text for c in "\r\n\x00") or len(text) > 4096:
        raise ValueError("vendor token must be one non-empty line")
    key = vault_key(tenant_id, credential_id, kind)
    vault.put(key, text.encode("utf-8"), actor=owner_sub, source_system=VAULT_SOURCE,
              tenant_id=tenant_id)
    vault.bind_worker(key, SERVICE_ID, bound_by=owner_sub)
    return key


def load_token(vault: Any, *, tenant_id: str, key: str) -> str | None:
    """Service read as :data:`SERVICE_ID` (a denial propagates; a missing row is ``None``)."""
    blob = vault.get(key, tenant_id=tenant_id, caller_kind="service",
                     caller_worker_id=SERVICE_ID)
    if not blob:
        return None
    return blob.decode("utf-8") if isinstance(blob, bytes) else str(blob)


def _audit(cur, *, tenant_id: str, actor: str, event_type: str, payload: dict,
           acting_tenant: str | None = None) -> None:
    if acting_tenant:
        payload = {**payload, "acting_tenant": acting_tenant}
    cur.execute(
        "INSERT INTO audit_events (run_id, actor, event_type, payload_json, created_at, "
        "tenant_id) VALUES (NULL, %s, %s, %s::jsonb, NOW(), %s)",
        (actor, event_type, json.dumps(payload, default=str), tenant_id))


def expiry_of(seconds: int | None, *, now: datetime | None = None) -> datetime:
    """Row expiry: the token's own lifetime, capped by the platform ceiling. A token the
    vendor never expires still gets the ceiling — the owner re-consents yearly."""
    now = now or datetime.now(timezone.utc)
    ceiling = now + timedelta(days=MAX_CREDENTIAL_DAYS)
    if not seconds:
        return ceiling
    return min(now + timedelta(seconds=int(seconds)), ceiling)


def get_vendor_credential(conn, *, tenant_id: str, credential_id: str) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(f"SELECT {VENDOR_COLS}, vault_ref, refresh_vault_ref FROM "
                    f"{TABLE_CREDENTIALS} WHERE tenant_id = %s AND id = %s AND "
                    "credential_kind = %s", (tenant_id, credential_id, CREDENTIAL_KIND))
        row = cur.fetchone()
    return dict(row) if row is not None else None


def list_vendor_credentials(conn, *, tenant_id: str, owner_sub: str | None = None) -> list:
    """Metadata only (no value, no vault reference), newest first."""
    sql = (f"SELECT {VENDOR_COLS} FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s "
           "AND credential_kind = %s")
    params: list[Any] = [tenant_id, CREDENTIAL_KIND]
    if owner_sub:
        sql += " AND owner_sub = %s"
        params.append(owner_sub)
    with conn.cursor() as cur:
        cur.execute(sql + " ORDER BY created_at DESC", tuple(params))
        return [dict(r) for r in cur.fetchall()]


def upsert_connection(
    conn, vault: Any, *, tenant_id: str, owner_sub: str, server_key: str, account: dict,
    label: str, consent_text_version: str, actor: str, acting_tenant: str | None = None,
    now: datetime | None = None,
) -> tuple[str, bool]:
    """One vendor account → one credential row. Reconnecting the SAME account of the same
    owner rotates that row in place (same id ⇒ every binding keeps working); a revoked
    row is never revived. Returns ``(credential_id, created)``. No commit."""
    import re

    ref, kind = str(account.get("account_ref") or ""), account.get("account_kind")
    if not re.match(ACCOUNT_REF_PATTERN, ref) or kind not in ACCOUNT_KINDS:
        raise ValueError("vendor account must carry an opaque account_ref and a known kind")
    now = now or datetime.now(timezone.utc)
    expires_at = expiry_of(account.get("expires_in"), now=now)
    refresh_secs = account.get("refresh_expires_in")
    refresh_at = now + timedelta(seconds=int(refresh_secs)) if refresh_secs else None
    scopes = json.dumps(sorted({str(s) for s in account.get("scopes") or []})[:64])
    name = (label or account.get("display_name") or "").strip()[:120]
    with conn.cursor() as cur:
        cur.execute(f"SELECT id FROM {TABLE_CREDENTIALS} WHERE tenant_id = %s AND "
                    "owner_sub = %s AND server_key = %s AND credential_kind = %s AND "
                    "account_ref = %s AND status <> 'revoked' ORDER BY created_at DESC "
                    "LIMIT 1 FOR UPDATE", (tenant_id, owner_sub, server_key, CREDENTIAL_KIND,
                                           ref))
        found = cur.fetchone()
        cred_id = found["id"] if found else f"mcpc_{uuid4().hex[:16]}"
        try:
            return _write_connection(
                cur, vault, found=found is not None, cred_id=cred_id, tenant_id=tenant_id,
                owner_sub=owner_sub, server_key=server_key, account=account, ref=ref,
                kind=kind, expires_at=expires_at, refresh_at=refresh_at, scopes=scopes,
                name=name, consent_text_version=consent_text_version, actor=actor,
                acting_tenant=acting_tenant)
        except Exception:  # guardrail-ignore: a NEW row's vault keys must not outlive it
            if found is None:
                discard_tokens(vault, tenant_id=tenant_id, credential_ids=[cred_id],
                               actor=actor)
            raise


def discard_tokens(vault: Any, *, tenant_id: str, credential_ids: list[str],
                   actor: str) -> None:
    """Revoke both vault keys of credential rows that never committed (a connect rolled
    back after its vault writes, T-13 B3): no live vendor token may outlive its row. The
    vault's own revoke is a no-op for a key that was never written."""
    for cred_id in credential_ids:
        for kind in VAULT_KINDS:
            vault.revoke(vault_key(tenant_id, cred_id, kind), actor=actor, tenant_id=tenant_id)


def _write_connection(cur, vault: Any, *, found: bool, cred_id: str, tenant_id: str,
                      owner_sub: str, server_key: str, account: dict, ref: str, kind: str,
                      expires_at: datetime, refresh_at: datetime | None, scopes: str,
                      name: str, consent_text_version: str, actor: str,
                      acting_tenant: str | None) -> tuple[str, bool]:
    """The vault writes + the row write of :func:`upsert_connection` (no commit)."""
    access_ref = put_token(vault, tenant_id=tenant_id, credential_id=cred_id,
                           kind=ACCESS_KIND, value=account["access_token"],
                           owner_sub=owner_sub)
    refresh_ref = None
    if account.get("refresh_token"):
        refresh_ref = put_token(vault, tenant_id=tenant_id, credential_id=cred_id,
                                kind=REFRESH_KIND, value=account["refresh_token"],
                                owner_sub=owner_sub)
    if found:
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET status = 'active', vault_ref = %s, "
            "refresh_vault_ref = %s, account_kind = %s, scopes = %s::jsonb, "
            "expires_at = %s, refresh_expires_at = %s, last_refreshed_at = NOW(), "
            "label = CASE WHEN %s <> '' THEN %s ELSE label END, consent_at = NOW(), "
            "consent_text_version = %s, rotation_reminded_at = NULL, updated_at = NOW() "
            "WHERE tenant_id = %s AND id = %s",
            (access_ref, refresh_ref, kind, scopes, expires_at, refresh_at, name, name,
             consent_text_version, tenant_id, cred_id))
    else:
        cur.execute(
            f"INSERT INTO {TABLE_CREDENTIALS} (id, tenant_id, owner_sub, server_key, "
            " vault_ref, label, expires_at, consent_at, consent_text_version, created_by, "
            " credential_kind, account_kind, account_ref, refresh_vault_ref, scopes, "
            " refresh_expires_at, last_refreshed_at) VALUES (%s, %s, %s, %s, %s, %s, %s, "
            " NOW(), %s, %s, %s, %s, %s, %s, %s::jsonb, %s, NOW())",
            (cred_id, tenant_id, owner_sub, server_key, access_ref, name, expires_at,
             consent_text_version, actor, CREDENTIAL_KIND, kind, ref, refresh_ref, scopes,
             refresh_at))
    _audit(cur, tenant_id=tenant_id, actor=actor,
           event_type="mcp.credential.vendor_connected",
           payload={"credential_id": cred_id, "server": server_key, "account_kind": kind,
                    "account_ref": ref, "created": not found,
                    "refreshable": refresh_ref is not None,
                    "expires_at": expires_at.isoformat(),
                    "consent_text_version": consent_text_version},
           acting_tenant=acting_tenant)
    return cred_id, not found


def due_for_refresh(conn, *, lead_s: int, now: datetime | None = None) -> list[dict]:
    """Refreshable, not revoked rows whose access token ends within ``lead_s`` (expired
    included: a refresh may still revive them while the refresh token lives)."""
    now = now or datetime.now(timezone.utc)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT id, tenant_id, owner_sub, server_key, label, account_ref, expires_at, "
            f"refresh_vault_ref FROM {TABLE_CREDENTIALS} WHERE credential_kind = %s AND "
            "status <> 'revoked' AND refresh_vault_ref IS NOT NULL AND expires_at <= %s "
            "AND (refresh_expires_at IS NULL OR refresh_expires_at > %s) "
            "ORDER BY expires_at", (CREDENTIAL_KIND, now + timedelta(seconds=lead_s), now))
        return [dict(r) for r in cur.fetchall()]


def store_refreshed(conn, vault: Any, *, row: dict, tokens: dict,
                    now: datetime | None = None) -> datetime:
    """Write a refreshed pair (a rotated refresh token replaces the old one). Commits."""
    now = now or datetime.now(timezone.utc)
    expires_at = expiry_of(tokens.get("expires_in"), now=now)
    put_token(vault, tenant_id=row["tenant_id"], credential_id=row["id"], kind=ACCESS_KIND,
              value=tokens["access_token"], owner_sub=row["owner_sub"])
    if tokens.get("refresh_token"):
        put_token(vault, tenant_id=row["tenant_id"], credential_id=row["id"],
                  kind=REFRESH_KIND, value=tokens["refresh_token"], owner_sub=row["owner_sub"])
    refresh_secs = tokens.get("refresh_expires_in")
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE {TABLE_CREDENTIALS} SET status = 'active', expires_at = %s, "
            "last_refreshed_at = NOW(), refresh_expires_at = COALESCE(%s, refresh_expires_at), "
            "rotation_reminded_at = NULL, updated_at = NOW() WHERE tenant_id = %s AND id = %s "
            "AND status <> 'revoked'",
            (expires_at, now + timedelta(seconds=int(refresh_secs)) if refresh_secs else None,
             row["tenant_id"], row["id"]))
        _audit(cur, tenant_id=row["tenant_id"], actor="system:vendor_oauth_refresh",
               event_type="mcp.credential.vendor_refreshed",
               payload={"credential_id": row["id"], "server": row["server_key"],
                        "expires_at": expires_at.isoformat(),
                        "rotated": bool(tokens.get("refresh_token"))})
    conn.commit()
    return expires_at


def record_refresh_failure(conn, *, row: dict, reason: str) -> None:
    with conn.cursor() as cur:
        _audit(cur, tenant_id=row["tenant_id"], actor="system:vendor_oauth_refresh",
               event_type="mcp.credential.vendor_refresh_failed",
               payload={"credential_id": row["id"], "server": row["server_key"],
                        "reason": reason})
    conn.commit()


__all__ = ["ACCESS_KIND", "CREDENTIAL_KIND", "REFRESH_KIND", "SERVICE_ID", "VENDOR_COLS",
           "discard_tokens", "due_for_refresh", "expiry_of", "get_vendor_credential",
           "list_vendor_credentials", "load_token", "put_token", "record_refresh_failure", "store_refreshed",
           "upsert_connection", "vault_key"]
