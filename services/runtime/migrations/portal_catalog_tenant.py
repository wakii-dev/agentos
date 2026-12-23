"""Tenant-scope ``portal_catalog`` — one copy of every portal per tenant (TD-0140).

WHY
---
``portal_catalog`` was the last shared-by-accident table on the session path: a single
row per ``source_system``, no tenant column, read by every tenant. That was tolerable
while the catalog held five seeded rows nobody could change. Self-service registration
(spec ``portal-catalog-self-service``) makes it a user-writable surface, and the shared
row is then a cross-tenant control channel — the row carries the two values that decide
how a session is probed:

* ``login_url`` — the probe TARGET for every session whose provenance is ``catalog``;
* ``success_pattern`` — the oracle that decides ALIVE.

One tenant editing either would change the liveness verdict for another tenant's
sessions. It also made host de-duplication global, so registering a portal could be
REFUSED because a different tenant had already claimed that host.

WHAT
----
Owner decision 2026-07-31: **a copy per tenant**, not a shared/global row. Isolation is
absolute — every tenant curates its own ``success_pattern`` — which matches how the rest
of the session path is scoped and needs no precedence rule between "global" and "own".

Steps, all idempotent. The ORDER matters and is not the obvious one:

1. add ``tenant_id``;
2. claim every existing row for the first tenant, so no row is NULL;
3. swap the primary key ``(source_system)`` → ``(tenant_id, source_system)``;
4. only NOW fan the rows out to the remaining tenants;
5. make ``tenant_id`` NOT NULL.

Fanning out before step 3 is the natural way to write this and it does not work: the old
primary key is still ``(source_system)`` at that point, so the second tenant's copy of
``alepay`` violates it. The key has to be widened before a portal may exist more than
once, and it cannot be widened while ``tenant_id`` is NULL (a PRIMARY KEY implies NOT
NULL) — hence claim, widen, then fan out.

THE TENANT SET
--------------
Not just ``tenants.slug``. ``SessionVault.put`` writes ``tenant_id or "__legacy__"``, so
sessions predating the tenant registry carry ``__legacy__``; if that value had no catalog
rows, every legacy session would resolve NO portal and type as unprobeable — turning a
data migration into an outage on the run gate. The target set is therefore the UNION of
the registry, every tenant that actually owns a session, and ``__legacy__``.

Like ``sessions_target_source``, no step is wrapped in an exception swallower: a lock
timeout here must fail the deploy loudly rather than report success over a half-migrated
catalog.
"""
from __future__ import annotations

LEGACY_TENANT = "__legacy__"


def _first(row):
    """First column of a fetched row, whichever row factory the caller configured.

    The application's connections use ``dict_row`` (``SessionVault._conn``) while a bare
    psycopg connection yields tuples, and migrations run under BOTH — the test harness
    hands this module a dict-row connection. Indexing ``row[0]`` therefore raises
    ``KeyError: 0`` in exactly one of the two, which is a failure mode this repo has hit
    before, so read positionally in a way that works for either.
    """
    if row is None:
        return None
    if isinstance(row, dict):
        return next(iter(row.values()), None)
    return row[0]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        # Existence probed WITHOUT selecting a value, so no row-factory assumption is
        # needed here at all (mirrors sessions_target_source's verification style).
        cur.execute("SELECT 1 FROM pg_class WHERE oid = to_regclass('portal_catalog')")
        if cur.fetchone() is None:  # pragma: no cover - base schema creates it first
            return

        # 1. Additive column.
        cur.execute("ALTER TABLE portal_catalog ADD COLUMN IF NOT EXISTS tenant_id TEXT")

        # Every tenant that can own a session. NOT just ``tenants.slug`` — see the module
        # docstring on ``__legacy__``.
        cur.execute(
            """
            SELECT slug FROM (
                SELECT slug FROM tenants
                UNION SELECT DISTINCT tenant_id AS slug FROM sessions
                UNION SELECT %s AS slug
            ) t
            WHERE slug IS NOT NULL AND btrim(slug) <> ''
            ORDER BY slug
            """,
            (LEGACY_TENANT,),
        )
        tenants = [t for t in (_first(r) for r in cur.fetchall()) if t]
        if not tenants:  # pragma: no cover - LEGACY_TENANT is always in the union
            tenants = [LEGACY_TENANT]

        # 2. Claim every unscoped row for the first tenant, so nothing is NULL and the
        #    widened PRIMARY KEY below can be created.
        cur.execute(
            "UPDATE portal_catalog SET tenant_id = %s WHERE tenant_id IS NULL",
            (tenants[0],),
        )

        # 3. Swap the primary key. The old PK name is whatever Postgres generated for
        #    ``source_system TEXT PRIMARY KEY``; resolve it rather than assuming.
        cur.execute(
            """
            SELECT conname FROM pg_constraint
             WHERE conrelid = to_regclass('portal_catalog') AND contype = 'p'
            """
        )
        pk_name = _first(cur.fetchone())
        if pk_name is not None:
            cur.execute(
                "SELECT a.attname FROM pg_constraint c "
                "JOIN unnest(c.conkey) k(attnum) ON TRUE "
                "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum "
                "WHERE c.conname = %s",
                (pk_name,),
            )
            pk_cols = sorted(_first(r) for r in cur.fetchall())
            if pk_cols != ["source_system", "tenant_id"]:
                cur.execute(
                    f'ALTER TABLE portal_catalog DROP CONSTRAINT "{pk_name}"'
                )
                pk_name = None
        if pk_name is None:
            cur.execute(
                "ALTER TABLE portal_catalog "
                "ADD CONSTRAINT portal_catalog_pkey PRIMARY KEY (tenant_id, source_system)"
            )

        # 4. Fan out — only now that a portal is allowed to exist once per tenant.
        #    ``NOT EXISTS`` rather than ``ON CONFLICT DO NOTHING`` so a rerun after a
        #    partial deploy re-copies exactly the rows that are still missing.
        for tenant in tenants[1:]:
            cur.execute(
                """
                INSERT INTO portal_catalog (source_system, display_name, login_url,
                                            success_pattern, created_by, entities,
                                            created_at, updated_at, tenant_id)
                SELECT src.source_system, src.display_name, src.login_url,
                       src.success_pattern, src.created_by, src.entities,
                       src.created_at, NOW(), %s
                  FROM portal_catalog src
                 WHERE src.tenant_id = %s
                   AND NOT EXISTS (
                       SELECT 1 FROM portal_catalog dst
                        WHERE dst.tenant_id = %s
                          AND dst.source_system = src.source_system
                   )
                """,
                (tenant, tenants[0], tenant),
            )

        # 5. Now that no row can be NULL, make that the schema's promise.
        cur.execute("ALTER TABLE portal_catalog ALTER COLUMN tenant_id SET NOT NULL")

        # Prove it, rather than trusting the statements above to have taken effect —
        # a silently half-migrated catalog would make every catalog-provenance session
        # unprobeable, which is precisely the outage this file must not cause.
        cur.execute(
            "SELECT 1 FROM pg_attribute "
            "WHERE attrelid = to_regclass('portal_catalog') AND attname = 'tenant_id' "
            "AND attnum > 0 AND NOT attisdropped AND attnotnull"
        )
        if cur.fetchone() is None:
            raise RuntimeError(
                "portal_catalog.tenant_id is absent or still nullable after its own "
                "migration — refusing to report success; the session probe resolves its "
                "target and success pattern through this table"
            )
