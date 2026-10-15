"""Social page-token storage — reuses :class:`SessionVault` (Fernet at rest).

The FB Page access token / Zalo OA token is a long-lived secret. It is stored
through the EXISTING :class:`SessionVault` (``services.runtime.session_vault``),
which already encrypts every blob with Fernet (AES-128) using the shared
``AGENTOPS_VAULT_KEY`` — so we do NOT hand-roll crypto here. The token rides the
same encrypted ``sessions`` table as browser sessions; this module only owns the
KEY-NAMING convention + the put/get shape so the publish adapter never touches the
vault's ownership/binding plumbing directly.

Key convention: ``social_token:{tenant_id}:{platform}:{page}``. One token per
(tenant, platform, page) — re-storing overwrites (vault ``put`` is upsert).
"""
from __future__ import annotations

from typing import Any


def token_key(tenant_id: str, platform: str, page: str) -> str:
    """Deterministic vault key for a (tenant, platform, page) social token.

    Tenant-scoped so two chains (FPT Shop / Long Châu) never collide; the vault's
    own tenant gate is a second line of defence on top of this naming."""
    tid = (tenant_id or "__legacy__").strip()
    plat = (platform or "").strip().lower()
    pg = (page or "").strip()
    return f"social_token:{tid}:{plat}:{pg}"


def put_token(
    vault: Any,
    *,
    tenant_id: str,
    platform: str,
    page: str,
    token: str,
    actor: str | None = None,
) -> str:
    """Encrypt + store a social page token via the vault (Fernet at rest).

    Returns the vault key it was stored under. ``actor`` is the human who supplied
    the token (the vault records it as the session owner). The token is encoded to
    bytes before storage (the vault encrypts bytes); empty tokens are rejected so a
    blank credential never masquerades as "configured"."""
    if not token or not token.strip():
        raise ValueError("social token must be a non-empty string")
    key = token_key(tenant_id, platform, page)
    vault.put(
        key,
        token.encode("utf-8"),
        actor=actor,
        source_system=f"social:{(platform or '').strip().lower()}",
        tenant_id=tenant_id,
    )
    return key


def load_token(
    vault: Any,
    *,
    tenant_id: str,
    platform: str,
    page: str,
    actor: str | None = None,
    roles: list[str] | None = None,
    caller_kind: str = "service",
    caller_worker_id: str | None = None,
    is_admin: bool = False,
) -> str | None:
    """Read + decrypt a social page token from the vault, or ``None`` if absent.

    Routes through ``SessionVault.get`` so the SAME ownership / tenant / binding
    access control that guards browser sessions also guards the token. Returns the
    decoded token string, or ``None`` when no token is stored for this
    (tenant, platform, page). A vault access-control denial propagates (the caller
    is not authorised) — we only swallow the "missing row" case (``None``)."""
    key = token_key(tenant_id, platform, page)
    blob = vault.get(
        key,
        actor=actor,
        roles=roles,
        tenant_id=tenant_id,
        caller_kind=caller_kind,
        caller_worker_id=caller_worker_id,
        is_admin=is_admin,
    )
    if not blob:
        return None
    if isinstance(blob, bytes):
        return blob.decode("utf-8")
    return str(blob)
