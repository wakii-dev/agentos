"""Migration: tenants registry table (tenant-management-db-sot R-1).

The ``tenants`` table is the **source of truth for which tenants EXIST** plus
their admin metadata (display name, brand, status). It is a *registry*, NOT the
security boundary — request→tenant binding stays the verified JWT ``chain`` claim
via ``auth.tenant_of(p)``. Creating a row here does NOT provision Keycloak and is
NOT trusted as an auth source (see spec §4.1).

Mirrors the ``domain_pack_review`` / ``multi_tenant`` migrations: one idempotent
DDL list applied via ``apply_postgres(conn)`` and wired into
``migrations/__init__.apply`` the same way. Safe to re-run.

Seed: the canonical slugs MATCH the JWT ``chain`` claim values carried by the
dev users in ``auth.py`` (``fptshop`` / ``long_chau``) plus the ``frt`` hub. The
FE historically used ``longchau`` — the canonical slug is the BE chain value
``long_chau`` (the FE must adopt it). Metadata mirrors the ``TENANT_META`` table
that used to be hardcoded in the legacy v2 FE app; that tree was deleted from this
repo (TD-0407), so this table is now the only source.

``parent_slug`` (ADR-0074, spec ``kb-v2-port`` R-19 / OQ-6) is the **read-side**
parent relationship: a document issued by the holding company (``frt``) is stored
once and read by every subsidiary instead of being copied into each one. It is DATA
on purpose — changing who the parent is must be an ``UPDATE``, never a deploy, and no
company slug may appear in a read path. The only consumer is
``services/runtime/knowledge/tenant_scope.py``; it never widens a WRITE. A self-parent
is refused here (CHECK); a longer cycle is refused by the admin write path
(``/admin/tenants``, T-16) and is harmless to the reader (``WITH RECURSIVE … UNION``
stops on a repeat).
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS tenants (
        slug         TEXT PRIMARY KEY,
        display_name TEXT NOT NULL,
        sub_label    TEXT NOT NULL DEFAULT '',
        logo         TEXT NOT NULL DEFAULT '',
        brand_color  TEXT NOT NULL DEFAULT '',
        timezone     TEXT NOT NULL DEFAULT 'Asia/Ho_Chi_Minh',
        status       TEXT NOT NULL DEFAULT 'active'
                     CHECK (status IN ('active', 'inactive')),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # config-sot P3 / fix B5: timezone is the per-tenant reporting/schedule TZ
    # (read by config.tenant_timezone). ADD COLUMN keeps an already-created
    # tenants table forward-compatible (idempotent — IF NOT EXISTS).
    "ALTER TABLE tenants ADD COLUMN IF NOT EXISTS timezone TEXT NOT NULL "
    "DEFAULT 'Asia/Ho_Chi_Minh'",
    "CREATE INDEX IF NOT EXISTS idx_tenants_status ON tenants(status)",
    # Idempotent seed — canonical slugs match the JWT chain claim values.
    # Vietnamese labels are i18n display strings (allowed in seed data).
    """
    INSERT INTO tenants (slug, display_name, sub_label, logo, brand_color, status)
    VALUES
      ('frt',       'AgentOS', 'FRT · Hội sở',    'F',  '', 'active'),
      ('fptshop',   'AgentOS', 'FRT · FPT Shop',  'FS', '', 'active'),
      ('long_chau', 'AgentOS', 'FRT · Long Châu', 'LC', '', 'active')
    ON CONFLICT (slug) DO NOTHING
    """,
    # ADR-0074: read-side parent + its ONE-SHOT seed (fptshop/long_chau → frt, B
    # decision D-1 / OQ-6), in one block keyed on the column's absence. v2 re-ran the
    # seed on every boot guarded only by ``parent_slug IS NULL``, which silently
    # re-parented a tenant an admin had deliberately UN-parented (set to NULL) on the
    # next pod restart. Seeding only when the column is created makes it a seed, never
    # an override; NULL = no parent for any tenant added later.
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_attribute
                       WHERE attrelid = 'tenants'::regclass AND attname = 'parent_slug'
                         AND attnum > 0 AND NOT attisdropped) THEN
            ALTER TABLE tenants ADD COLUMN parent_slug TEXT;
            UPDATE tenants SET parent_slug = 'frt', updated_at = NOW()
            WHERE slug IN ('fptshop', 'long_chau')
              AND EXISTS (SELECT 1 FROM tenants p WHERE p.slug = 'frt');
        END IF;
    END $$
    """,
    # Constraints AFTER the seed so the FK target rows exist. Both guarded by a
    # catalog probe because Postgres has no ADD CONSTRAINT IF NOT EXISTS.
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
                       WHERE conname = 'tenants_parent_not_self') THEN
            ALTER TABLE tenants ADD CONSTRAINT tenants_parent_not_self
                CHECK (parent_slug IS NULL OR parent_slug <> slug);
        END IF;
    END $$
    """,
    """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
                       WHERE conname = 'tenants_parent_slug_fkey') THEN
            ALTER TABLE tenants ADD CONSTRAINT tenants_parent_slug_fkey
                FOREIGN KEY (parent_slug) REFERENCES tenants(slug);
        END IF;
    END $$
    """,
    "CREATE INDEX IF NOT EXISTS idx_tenants_parent ON tenants(parent_slug)",
]


def apply_postgres(conn) -> None:
    """Apply the tenants registry DDL + seed. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
