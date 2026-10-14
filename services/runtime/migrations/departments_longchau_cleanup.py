"""Corrective migration — remove the mis-modeled ``longchau`` DEPARTMENT row.

Root cause: ``sot_closeout._DEPARTMENT_SEED`` historically carried a row
``{slug: "longchau", name: "Long Châu", ...}``. The ``departments`` catalog is
GLOBAL (no ``tenant_id`` — see ``departments_store.list_departments`` + ``GET
/departments``), so a TENANT brand placed in a DEPARTMENT slot surfaced a
confusing, structurally-empty "Long Châu" tab on the /templates "Menu công việc"
department-tab row for EVERY tenant (including FPTShop). It is NOT a data leak
(workflow cards are tenant-scoped via ``routes_workflows`` ``tenant_id`` filter) —
it is a taxonomy mistake: a tenant brand (chain ``long_chau``) ≠ a global
department.

The seed uses ``INSERT ... ON CONFLICT (slug) DO NOTHING``, so simply removing the
tuple from ``_DEPARTMENT_SEED`` does NOT delete the row from a DB that was already
seeded (deployed envs). This migration deletes it explicitly.

Idempotent: a re-run deletes nothing (the row is already gone). Postgres-only (the
in-memory TestStore re-seeds from the now-corrected ``seed_departments()`` so it
never had the row). After the DELETE commits we bust the unified ``departments``
``sot_cache`` namespace so the tab disappears WITHOUT a full restart — the migration
bypasses the store (which is the normal invalidation path), so we invalidate here.

NOTE: this targets ONLY the DEPARTMENT slug ``longchau``. The TENANT chain
``long_chau`` and the tax-reconciliation domain/chain ``longchau`` are different,
legitimate concepts and are untouched.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# Single corrective statement. Parameterised slug; idempotent (re-run deletes 0).
_DELETE_LONGCHAU_DEPARTMENT = "DELETE FROM departments WHERE slug = %s"


def apply_postgres(conn) -> None:
    """Delete the stray ``longchau`` department row, then bust the departments
    cache so the change is visible immediately on every replica (no restart).
    Idempotent."""
    with conn.cursor() as cur:
        cur.execute(_DELETE_LONGCHAU_DEPARTMENT, ("longchau",))
    conn.commit()
    _invalidate_departments_cache()


def _invalidate_departments_cache() -> None:
    """Bust the unified ``departments`` sot_cache namespace after the DELETE (the
    migration bypasses ``departments_store``, which is the usual invalidation path).
    Best-effort + fail-safe: a cache fault never fails the migration (the row is
    already deleted + committed; the short L1 TTL + L2 backstop bound any residual
    staleness). Mirrors ``departments_store._invalidate_caches``."""
    try:
        from ..sot_cache import invalidate
        invalidate("departments")
    except Exception as exc:  # noqa: BLE001 - invalidation is best-effort
        logger.debug(
            "departments_longchau_cleanup: cache invalidate best-effort failed: %s",
            exc,
        )
