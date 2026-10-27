"""API-credential storage — reuses :class:`SessionVault` (Fernet at rest).

An API fetch source's secret (bearer token / api-key value / basic password / OAuth2
client_secret / login password) is a long-lived secret. It rides the SAME encrypted
``sessions`` table as browser sessions + social tokens, through the EXISTING
:class:`~services.runtime.session_vault.SessionVault` — we do NOT add a second vault or
hand-roll crypto (this mirrors ``social_connector/token_vault.py``). This module owns ONLY
the KEY-NAMING convention + a thin put/load wrapper; the workflow spec carries only the
returned ``secret_ref`` (the vault key), NEVER the raw secret.

Key convention: ``api_cred:{tenant_id}:{op_ref}:{kind}`` (tenant-scoped so chains never
collide; the vault's own tenant gate + worker-binding are second/third lines of defence).
``op_ref`` identifies the fetch op the credential belongs to (e.g. ``{worker_id}.{op_id}``).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.api_credentials")

# Long-lived secrets the user supplies once.
_SECRET_KINDS = ("token", "basic_password", "client_secret", "login_password")
# Short-lived token the runtime mints (OAuth2 / login_exchange) and caches with a TTL.
_ACCESS_CACHE_KIND = "access_token"


def op_ref(worker_id: str, op_id: str) -> str:
    """The canonical ``op_ref`` for an API credential's vault key — ONE definition shared by
    the route (store) and the runtime (load), so the key convention never drifts."""
    return f"{worker_id}.{op_id}"


def api_secret_key(tenant_id: str, op_ref: str, kind: str) -> str:
    """Deterministic vault key for an (tenant, op, kind) API credential."""
    tid = (tenant_id or "__legacy__").strip()
    ref = (op_ref or "").strip() or "op"
    k = (kind or "").strip()
    return f"api_cred:{tid}:{ref}:{k}"


def put_api_secret(
    vault: Any, *, tenant_id: str, op_ref: str, kind: str, secret: str,
    worker_id: str | None = None, actor: str | None = None,
) -> str:
    """Encrypt + store a long-lived API secret via the vault; return its ``secret_ref``
    (the vault key). Binds the fetch worker to the key (when ``worker_id`` given) so the
    SAME service-caller access-control that guards browser sessions guards this secret.
    Empty secrets are rejected so a blank never masquerades as "configured"."""
    if kind not in _SECRET_KINDS:
        raise ValueError(f"unknown api secret kind {kind!r}; expected one of {_SECRET_KINDS}")
    if not secret or not secret.strip():
        raise ValueError("api secret must be a non-empty string")
    key = api_secret_key(tenant_id, op_ref, kind)
    vault.put(key, secret.encode("utf-8"), actor=actor, source_system="api", tenant_id=tenant_id)
    if worker_id:
        vault.bind_worker(key, worker_id, bound_by=actor)
    return key


def load_api_secret(
    vault: Any, *, tenant_id: str, op_ref: str, kind: str, **access: Any,
) -> str | None:
    """Read + decrypt a long-lived API secret, or ``None`` if no row exists. An
    access-control denial (wrong tenant / worker not bound / not owner) PROPAGATES —
    only the missing-row case returns ``None`` (mirrors ``social token_vault.load_token``).
    Pass the SessionVault access kwargs (``caller_kind``, ``caller_worker_id``, ``actor``,
    ``roles``, ``is_admin``)."""
    key = api_secret_key(tenant_id, op_ref, kind)
    blob = vault.get(key, tenant_id=tenant_id, **access)
    if not blob:
        return None
    return blob.decode("utf-8") if isinstance(blob, bytes) else str(blob)


def _cache_kind(variant: str) -> str:
    """The cache kind, optionally salted with a config ``variant`` hash so a token minted
    under different token-determining config (token_url/scope/username…) is a SEPARATE key
    — a re-config never reuses a stale-scope token."""
    v = (variant or "").strip()
    return f"{_ACCESS_CACHE_KIND}:{v}" if v else _ACCESS_CACHE_KIND


def cache_access_token(
    vault: Any, *, tenant_id: str, op_ref: str, token: str, ttl_seconds: int,
    worker_id: str | None = None, actor: str | None = None, variant: str = "",
) -> str:
    """Cache a minted short-lived token (OAuth2 / login_exchange) with a TTL so repeated
    runs reuse it until it expires. Keyed by the config ``variant`` so a re-config re-mints."""
    if not token or not token.strip():
        raise ValueError("access token must be a non-empty string")
    key = api_secret_key(tenant_id, op_ref, _cache_kind(variant))
    vault.put(
        key, token.encode("utf-8"), actor=actor, source_system="api",
        tenant_id=tenant_id, ttl_seconds=max(1, int(ttl_seconds)),
    )
    if worker_id:
        vault.bind_worker(key, worker_id, bound_by=actor)
    return key


def load_cached_token(
    vault: Any, *, tenant_id: str, op_ref: str, variant: str = "", **access: Any,
) -> str | None:
    """Read the cached minted token (for this config ``variant``), or ``None`` when absent
    OR expired/revoked. The cache is non-authoritative — ANY vault denial (incl. the
    ``expired`` PermissionError) means "re-acquire", so it is swallowed here (unlike
    :func:`load_api_secret`)."""
    key = api_secret_key(tenant_id, op_ref, _cache_kind(variant))
    try:
        blob = vault.get(key, tenant_id=tenant_id, **access)
    except PermissionError as exc:
        # Still "re-acquire" for the caller, but say WHY: a silent denial surfaced only
        # as "missing credential" downstream (run_647a081c…: "session not bound to this
        # worker"). The key + reason carry no secret.
        logger.info("cached token %s unreadable: %s", key, exc)
        return None
    if not blob:
        return None
    return blob.decode("utf-8") if isinstance(blob, bytes) else str(blob)


__all__ = [
    "api_secret_key", "put_api_secret", "load_api_secret",
    "cache_access_token", "load_cached_token",
]
