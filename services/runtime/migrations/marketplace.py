"""Marketplace tables migration — WS 4.2.

Tables: marketplace_listing, marketplace_install, marketplace_review, marketplace_revenue_ledger.
All idempotent (IF NOT EXISTS).
"""
from __future__ import annotations

POSTGRES_MARKETPLACE = [
    """
    CREATE TABLE IF NOT EXISTS marketplace_listing (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        -- B3: publisher_id is the verified-identity subject (a Keycloak
        -- preferred_username / sub), NOT a UUID — store as TEXT so real
        -- principals persist. (was ``UUID NOT NULL``.)
        publisher_id TEXT NOT NULL,
        pack_id TEXT NOT NULL,
        version TEXT NOT NULL,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        vertical TEXT NOT NULL,
        region_code TEXT NOT NULL DEFAULT 'vn',
        pricing_model TEXT NOT NULL DEFAULT 'free'
            CHECK (pricing_model IN ('free','one_time','subscription','usage','revenue_share')),
        price NUMERIC(12,2) NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft','pending_review','published','suspended','archived')),
        ratings_avg NUMERIC(3,2) NOT NULL DEFAULT 0,
        ratings_count INTEGER NOT NULL DEFAULT 0,
        install_count INTEGER NOT NULL DEFAULT 0,
        fpt_verified BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_listing_vertical ON marketplace_listing(vertical)",
    "CREATE INDEX IF NOT EXISTS idx_listing_status ON marketplace_listing(status)",
    "CREATE INDEX IF NOT EXISTS idx_listing_publisher ON marketplace_listing(publisher_id)",
    """
    CREATE TABLE IF NOT EXISTS marketplace_install (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        -- B3: tenant_id is the chain (e.g. 'fptshop' / 'long_chau') from the
        -- verified identity, NOT a UUID — store as TEXT. (was ``UUID NOT NULL``.)
        tenant_id TEXT NOT NULL,
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
        version TEXT NOT NULL,
        installed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        config_overrides JSONB NOT NULL DEFAULT '{}',
        auto_update BOOLEAN NOT NULL DEFAULT TRUE
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_install_tenant ON marketplace_install(tenant_id)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_install_tenant_listing ON marketplace_install(tenant_id, listing_id)",
    """
    CREATE TABLE IF NOT EXISTS marketplace_review (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
        -- B3: tenant_id is the chain string from the verified identity (TEXT).
        tenant_id TEXT NOT NULL,
        rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
        comment TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_review_tenant_listing ON marketplace_review(tenant_id, listing_id)",
    # NOTE: provisioned-ahead — `marketplace_revenue_ledger` is created but not yet
    # written or read by any application code (no INSERT/SELECT; marketplace_store.py
    # touches only listing/install/review). It is the planned sink for WS 4.2
    # revenue-share accounting (publisher_share / fpt_share per billing period).
    # Kept so paid-marketplace billing lands without a follow-up migration; do NOT
    # drop until that feature is cut or shipped.
    """
    CREATE TABLE IF NOT EXISTS marketplace_revenue_ledger (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
        -- B3: tenant_id is the chain string from the verified identity (TEXT).
        tenant_id TEXT NOT NULL,
        period TEXT NOT NULL,
        amount_charged NUMERIC(12,2) NOT NULL DEFAULT 0,
        publisher_share NUMERIC(12,2) NOT NULL DEFAULT 0,
        fpt_share NUMERIC(12,2) NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_ledger_listing ON marketplace_revenue_ledger(listing_id)",
    "CREATE INDEX IF NOT EXISTS idx_ledger_period ON marketplace_revenue_ledger(period)",
]


def apply_postgres(conn) -> None:
    """Apply marketplace tables. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_MARKETPLACE:
            cur.execute(ddl)
    conn.commit()
