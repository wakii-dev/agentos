"""Persona names unique PER TENANT, not across every tenant (digital-worker-factory OQ-1b).

Why this exists
---------------
``uq_workers_display_name_ci`` was ``UNIQUE (LOWER(display_name)) WHERE display_name
<> ''`` — GLOBAL. A worker pack shared by head office (factory R-14) installs one
instance per tenant, so the second tenant's "An Phép" collided and the loader had to
glue the tenant onto the name ("An Phépfptshop"). Two tenants are two rosters: a person
in Long Châu never sees FPTShop's workers, so the persona name only has to be unique
inside one tenant.

The new index is ``uq_workers_tenant_display_name_ci (tenant_id, LOWER(display_name))``
with the SAME predicate (``display_name <> ''``): the sentinel workers
(``__governance__``, ``__unattributed__``) and unnamed bootstrap workers keep
``display_name = ''`` and stay exempt. ``agentos_core`` (``_core_ddl_workforce``) creates
it on a fresh database; this pass converts an existing one.

Idempotent, no exception guard (rules §5.3): ``CREATE … IF NOT EXISTS`` then
``DROP INDEX IF EXISTS`` — a second pass changes nothing. Creating the per-tenant
index can never fail on data the global index accepted (globally unique ⇒ unique per
tenant), so the order is safe; the narrower index is in place before the wider one
goes, and there is no window without a uniqueness guarantee.
"""
from __future__ import annotations

import logging

logger = logging.getLogger("agentos.runtime.migrations.worker_persona_per_tenant")

#: The index this pass removes (global persona uniqueness).
GLOBAL_INDEX = "uq_workers_display_name_ci"
#: The index that replaces it. Single owner of the DDL text: ``_core_ddl_workforce``
#: imports :data:`CREATE_PER_TENANT_INDEX` so a fresh and a converted DB are identical.
PER_TENANT_INDEX = "uq_workers_tenant_display_name_ci"

CREATE_PER_TENANT_INDEX = (
    f"CREATE UNIQUE INDEX IF NOT EXISTS {PER_TENANT_INDEX} "
    "ON workers (tenant_id, LOWER(display_name)) WHERE display_name != ''"
)

STATEMENTS: tuple[str, ...] = (
    CREATE_PER_TENANT_INDEX,
    f"DROP INDEX IF EXISTS {GLOBAL_INDEX}",
)


def apply_postgres(conn) -> None:
    """Swap the global persona-name index for the per-tenant one. Idempotent."""
    with conn.cursor() as cur:
        for ddl in STATEMENTS:
            cur.execute(ddl)
    conn.commit()
    logger.debug("worker_persona_per_tenant: %s in place, %s dropped",
                 PER_TENANT_INDEX, GLOBAL_INDEX)


__all__ = ["CREATE_PER_TENANT_INDEX", "GLOBAL_INDEX", "PER_TENANT_INDEX", "STATEMENTS",
           "apply_postgres"]
