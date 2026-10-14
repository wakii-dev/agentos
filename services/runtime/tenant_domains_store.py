"""Tenant↔domain binding store (config-sot P1, §3A).

Dual backend (Pg / in-memory), mirroring ``tenant_registry``. Declares WHICH
domains a tenant MAY use, and an optional per-tenant ``default_vertical`` flag.

SECURITY (spec §4.1, hard invariant): this table is NOT the security boundary.
Request→tenant binding stays the verified JWT ``chain`` claim via
``auth.tenant_of``. This binding only narrows the catalog a tenant sees; ABSENCE
of any row for a tenant means "may use any domain" — preserving the current
behaviour where every tenant could use every domain (no regression).

No seed (the migration seeds no rows). All SQL parameterised; ``enabled`` /
``default_vertical`` bound as Python ``bool``.
"""
from __future__ import annotations

import threading
from typing import Any

from ._store_base import now_iso, select_backend, PgConnMixin

_lock = threading.RLock()


class TenantDomainError(Exception):
    """Base class for tenant-domain errors."""


class TenantDomainValidationError(TenantDomainError):
    """Field failed validation (route → 422)."""


# ── Backends ─────────────────────────────────────────────────────────────────

class _InMemoryTenantDomainStore:
    def __init__(self) -> None:
        # keyed by (tenant_id, domain_id)
        self._rows: dict[tuple[str, str], dict[str, Any]] = {}

    def list_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        with _lock:
            rows = [dict(r) for (t, _), r in self._rows.items() if t == tenant_id]
        return sorted(rows, key=lambda r: r["domain_id"])

    def upsert(self, tenant_id: str, domain_id: str, *,
               enabled: bool, default_vertical: bool) -> dict[str, Any]:
        with _lock:
            key = (tenant_id, domain_id)
            existing = self._rows.get(key)
            now = now_iso()
            row = {
                "tenant_id": tenant_id,
                "domain_id": domain_id,
                "enabled": bool(enabled),
                "default_vertical": bool(default_vertical),
                "created_at": existing["created_at"] if existing else now,
                "updated_at": now,
            }
            self._rows[key] = row
            return dict(row)


class _PgTenantDomainStore(PgConnMixin):
    def list_for_tenant(self, tenant_id: str) -> list[dict[str, Any]]:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM tenant_domains WHERE tenant_id = %s ORDER BY domain_id",
                (tenant_id,))
            rows = cur.fetchall()
        return [_serialize(r) for r in rows]

    def upsert(self, tenant_id: str, domain_id: str, *,
               enabled: bool, default_vertical: bool) -> dict[str, Any]:
        with self._conn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tenant_domains "
                    "(tenant_id, domain_id, enabled, default_vertical) "
                    "VALUES (%s, %s, %s, %s) "
                    "ON CONFLICT (tenant_id, domain_id) DO UPDATE SET "
                    "  enabled = EXCLUDED.enabled, "
                    "  default_vertical = EXCLUDED.default_vertical, "
                    "  updated_at = NOW() "
                    "RETURNING *",
                    (tenant_id, domain_id, bool(enabled), bool(default_vertical)),
                )
                row = cur.fetchone()
            conn.commit()
        return _serialize(row)


def _serialize(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out.pop("id", None)
    for key in ("created_at", "updated_at"):
        val = out.get(key)
        if val is not None and not isinstance(val, str):
            out[key] = val.isoformat()
    return out


# ── Store singleton ──────────────────────────────────────────────────────────

_store: _PgTenantDomainStore | _InMemoryTenantDomainStore | None = None


def _get_store() -> _PgTenantDomainStore | _InMemoryTenantDomainStore:
    global _store
    if _store is None:
        _store = select_backend(_PgTenantDomainStore, _InMemoryTenantDomainStore)
    return _store


def reset_store() -> None:
    global _store
    with _lock:
        _store = None
    try:
        from .sot_cache import invalidate

        invalidate("tenant_domains")
    except Exception:  # noqa: BLE001 - best-effort cache bust on reset
        pass


# ── Public API ───────────────────────────────────────────────────────────────

def _load_for_tenant(tenant_id: str) -> list[dict[str, Any]]:
    """Durable list of a tenant's domain bindings. FAIL-SAFE → empty (no rows = may
    use any)."""
    try:
        return _get_store().list_for_tenant(tenant_id)
    except Exception:  # noqa: BLE001 - fail-safe: DB error → no bindings (open catalog)
        return []


def list_for_tenant(tenant_id: str) -> list[dict[str, Any]]:
    """List a tenant's domain bindings via the unified sot_cache ("tenant_domains"),
    degrading to a direct DB read when the cache is unavailable. FAIL-SAFE → empty
    (no rows = may use any). A binding write invalidates the tenant immediately."""
    tid = (tenant_id or "").strip()
    if not tid:
        return []
    from .sot_cache import cached_get

    return cached_get("tenant_domains", tid, lambda: _load_for_tenant(tid))


def allowed_domains(tenant_id: str) -> set[str] | None:
    """Return the set of ENABLED domain ids for a tenant, or ``None`` when the
    tenant has NO bindings (meaning "may use any" — preserve current behaviour).

    Fail-safe: a DB error returns ``None`` (open catalog), never an empty set that
    would wrongly lock a tenant out of every domain."""
    rows = list_for_tenant(tenant_id)
    if not rows:
        return None
    return {r["domain_id"] for r in rows if r.get("enabled")}


def get_default_vertical(tenant_id: str) -> str | None:
    """Return the domain marked ``default_vertical`` for a tenant, or None. The
    domain_id is returned (its vertical is resolved by the caller). Fail-safe."""
    for r in list_for_tenant(tenant_id):
        if r.get("default_vertical") and r.get("enabled"):
            return r["domain_id"]
    return None


def set_binding(tenant_id: str, domain_id: str, *,
                enabled: bool = True, default_vertical: bool = False) -> dict[str, Any]:
    """Enable/disable a domain for a tenant (upsert). Validates inputs."""
    tid = (tenant_id or "").strip()
    did = (domain_id or "").strip().lower()
    if not tid:
        raise TenantDomainValidationError("tenant_id is required")
    if not did:
        raise TenantDomainValidationError("domain_id is required")
    with _lock:
        result = _get_store().upsert(
            tid, did, enabled=bool(enabled), default_vertical=bool(default_vertical))
    # Invalidate AFTER the commit so the binding change is live immediately on every
    # replica (per-tenant; no TTL wait). Best-effort.
    try:
        from .sot_cache import invalidate

        invalidate("tenant_domains", tid)
    except Exception:  # noqa: BLE001 - invalidation is best-effort
        pass
    return result
