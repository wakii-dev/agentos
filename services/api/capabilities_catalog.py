"""Shared capability-catalog read (DRY — single source for the read logic).

The capability catalog is read-only GLOBAL metadata (no PII, not tenant-scoped).
Two routers expose it:

  * ``GET /admin/capabilities`` (routes_registry_admin) — gated ``capabilities.admin``
    (platform-admin) for the admin catalog screen.
  * ``GET /capabilities`` (routes_workers) — any authenticated caller, so a non-admin
    proposing a new worker type can SEE the existing capability vocabulary.

Both call :func:`list_capabilities` here so the read logic is NOT duplicated.

The read tries the DB ``capabilities`` table first (parameterless SELECT) and
degrades to deriving the distinct set from the live worker registry on any DB
error — fail-safe so the catalog is never empty.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.api.capabilities_catalog")


def _get_store():
    from .app import get_store
    return get_store()


def list_capabilities() -> list[dict]:
    """Distinct capability catalog rows ``{name, description, risk_level}``.

    Tries the ``capabilities`` table first (parameterless SELECT), then degrades
    to the registry-derived set. Read-only — never mutates any state.
    """
    store = _get_store()
    try:
        with store._conn() as c:  # noqa: SLF001 - read-only catalog query
            rows = store._fetchall(  # noqa: SLF001
                c, "SELECT name, description, risk_level FROM capabilities ORDER BY name")
        out = [dict(r) for r in rows]
        if out:
            return out
    except Exception as exc:  # noqa: BLE001 - fail-safe: derive from registry
        logger.warning("capabilities table read failed (%s) — deriving from registry", exc)
    # Fallback: derive the distinct capability set from the live worker roster.
    from ..runtime.workers.registry import worker_registry
    seen: dict[str, dict] = {}
    for spec in worker_registry.list_all():
        for cap in getattr(spec, "capabilities", []) or []:
            if cap.name not in seen:
                seen[cap.name] = {
                    "name": cap.name,
                    "description": getattr(cap, "description", "") or "",
                    "risk_level": "normal",
                }
    return sorted(seen.values(), key=lambda r: r["name"])
