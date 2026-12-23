"""Generic ``tenant_config`` read/write helpers (admin-tenant-feature-flags R-2).

A single, store-agnostic place for the ``tenant_config (tenant_id, key, value)``
upsert + read. Before this module the upsert SQL lived inline in
``routes_metrics._upsert_config`` and the read lived in
``metrics.value_service.AssumptionsProvider._read`` — two copies of the same
dialect-aware, parameterised SQL. This module is the shared owner; the metrics
route now delegates its upsert here (DRY).

DESIGN
  * ``get_value(store, tenant_id, key) -> str | None`` — mirrors ``_read``:
    tolerates the table being absent (pre-migration) by returning ``None`` rather
    than raising, and treats ``NULL`` / empty string as "unset". Only DB-layer
    errors are swallowed; an unexpected error surfaces (§4.1).
  * ``set_value(store, tenant_id, key, value)`` — idempotent upsert keyed on the
    ``UNIQUE(tenant_id, key)`` constraint. ``value`` is coerced to ``str`` — the
    column is TEXT, so callers store ``"true"``/``"false"`` for booleans and parse
    on read.

All SQL is parameterised; ``tenant_id`` / ``key`` / ``value`` are bound, never
interpolated. The caller owns auth + which keys are writable (the flag registry
whitelists keys before any ``set_value``).
"""
from __future__ import annotations

import logging
from typing import Any

from ._store_base import now_iso

logger = logging.getLogger("agentos.runtime.tenant_config_store")

# DB-layer errors we tolerate when the optional ``tenant_config`` table is absent
# (pre-migration). Narrowed from a bare ``except Exception`` so genuine bugs still
# surface (§4.1).
_db_error_types: list[type[BaseException]] = []
try:  # psycopg (Postgres) — always present for the real store.
    import psycopg as _psycopg

    _db_error_types.append(_psycopg.Error)
except ImportError:  # pragma: no cover - psycopg is a hard dependency in prod
    pass
_DB_ERRORS: tuple[type[BaseException], ...] = tuple(_db_error_types)


def get_value(store: Any, tenant_id: str, key: str) -> str | None:
    """Read one ``tenant_config`` value for ``(tenant_id, key)``.

    Returns the stored string, or ``None`` if the row is absent, the value is
    ``NULL``/empty, or the table does not exist yet (pre-migration). Mirrors
    ``AssumptionsProvider._read`` so reads behave identically everywhere.

    CACHED (Phase-3a cache hardening, option a): the read goes through the unified
    ``sot_cache`` under the ``tenant_config`` namespace with a TENANT-SCOPED key
    (``f"{tenant_id}\\x1f{key}"`` — no cross-tenant collision). This removes the
    per-call Postgres hit on the flag-read hot path (``config_flags._tenant_flag_override``
    → here, including the activate path) AND makes the ``invalidate("tenant_config")``
    already called by :func:`set_value` LIVE — an admin flag change now takes effect
    immediately on every replica instead of being a dangling no-op.

    FAIL-SAFE: a cache fault degrades to a direct ``loader()`` (the DB read) — correct,
    just uncached; the loader itself tolerates a missing table (returns ``None``).
    ``tenant_config`` is feature flags / tunables (NOT a security namespace), so the
    default 300s TTL is the backstop; an explicit ``invalidate`` makes writes instant.
    """
    def _loader() -> str | None:
        return _read_value(store, tenant_id, key)

    try:
        from .sot_cache import cached_get

        # Tenant-scoped composite key prevents cross-tenant collisions; matches the
        # L1/L2 key scheme (``namespace\x1fkey``). None (unset) is cached too, so an
        # unset flag stops re-hitting the DB every call.
        return cached_get("tenant_config", f"{tenant_id}\x1f{key}", _loader)
    except Exception as exc:  # noqa: BLE001 - cache layer unavailable → read DB directly
        logger.debug("tenant_config: cache unavailable for (%s, %s), reading DB: %s",
                     tenant_id, key, exc)
        return _read_value(store, tenant_id, key)


def _read_value(store: Any, tenant_id: str, key: str) -> str | None:
    """Direct (uncached) ``tenant_config`` read — the cache loader. Tolerates the
    table being absent (pre-migration) by returning ``None``."""
    sql = "SELECT value FROM tenant_config WHERE tenant_id = %s AND key = %s"
    try:
        with store._conn() as c:
            row = store._fetchone(c, sql, (tenant_id, key))
    except _DB_ERRORS:
        # tenant_config table absent (pre-migration) → treat as unconfigured.
        return None
    if not row:
        return None
    val = dict(row).get("value")
    return val if val not in (None, "") else None


def list_prefixed(store: Any, tenant_id: str, prefix: str) -> dict[str, str]:
    """Every non-empty ``tenant_config`` value of ``tenant_id`` whose key starts with
    ``prefix`` (``LIKE`` with ``%``/``_``/``\\`` escaped — ``intent.derive_hosts.`` itself
    contains ``_``). Cached under the same ``tenant_config`` namespace as :func:`get_value`
    (key ``<tenant>\\x1f<prefix>*``), so :func:`set_value`'s tenant-slice invalidation covers it.
    Missing table (pre-migration) ⇒ ``{}``."""
    pattern = (prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
               + "%")

    def _loader() -> dict[str, str]:
        sql = ("SELECT key, value FROM tenant_config WHERE tenant_id = %s "
               "AND key LIKE %s ESCAPE '\\'")
        try:
            with store._conn() as c:
                rows = store._fetchall(c, sql, (tenant_id, pattern))
        except _DB_ERRORS:
            return {}
        return {str(dict(r)["key"]): str(dict(r)["value"]) for r in rows or ()
                if dict(r).get("value") not in (None, "")}

    try:
        from .sot_cache import cached_get

        return cached_get("tenant_config", f"{tenant_id}\x1f{prefix}*", _loader)
    except Exception as exc:  # noqa: BLE001 - cache layer unavailable → read DB directly
        logger.debug("tenant_config: cache unavailable for (%s, %s*), reading DB: %s",
                     tenant_id, prefix, exc)
        return _loader()


def set_value(store: Any, tenant_id: str, key: str, value: Any) -> None:
    """Idempotent upsert of ``value`` into ``tenant_config`` for ``(tenant_id,
    key)`` (parameterised). ``value`` is coerced to ``str`` — the column is TEXT,
    so booleans are persisted as ``"true"``/``"false"`` and parsed back on read
    by the caller."""
    now = now_iso()
    sql = (
        "INSERT INTO tenant_config (tenant_id, key, value, created_at, updated_at) "
        "VALUES (%s,%s,%s,%s,%s) "
        "ON CONFLICT (tenant_id, key) DO UPDATE SET value=EXCLUDED.value, "
        "updated_at=EXCLUDED.updated_at"
    )
    with store._conn() as c:
        store._exec(c, sql, (tenant_id, key, str(value), now, now))
    _invalidate_tenant_config_caches(tenant_id, key)


def _invalidate_tenant_config_caches(tenant_id: str, key: str) -> None:
    """Bust the unified sot_cache for any namespace that derives from this
    ``tenant_config`` (tenant_id, key) AFTER the write, so an admin change takes
    effect immediately on every replica (no TTL wait).

    EVERY ``tenant_config`` row now feeds the ``tenant_config`` cache namespace,
    because :func:`get_value` (the single read door — admin flags, ROI assumptions,
    rate-limit overrides) caches under that namespace keyed by ``(tenant_id, key)``.
    So we ALWAYS bust ``tenant_config``. A ``rate_limit.*`` key ALSO feeds the
    rate-limiter's own ``rate_limit`` cache namespace, so we additionally bust that.

    We invalidate the whole tenant slice of each affected namespace (key=None →
    version bump) — cheap and keeps the wiring at this single write chokepoint, so
    EVERY tenant_config write path (admin flags, rate-limit, metrics assumptions)
    invalidates without per-route plumbing. Best-effort: a cache fault never fails
    the write."""
    try:
        from .sot_cache import invalidate

        # The unified flag/config read path (get_value) caches EVERY key under the
        # tenant_config namespace → always bust it so a write is immediately live.
        invalidate("tenant_config")
        # rate_limit.* additionally feeds the rate-limiter's own cache namespace.
        if (key or "").startswith("rate_limit."):
            invalidate("rate_limit")
    except Exception:  # noqa: BLE001 - invalidation is best-effort; the write already committed
        pass
