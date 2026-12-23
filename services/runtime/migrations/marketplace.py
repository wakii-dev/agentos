"""Marketplace / domain-pack tables — publish → install → upgrade → uninstall.

v3 closes the loop (OQ-20, B 2026-10-14 §8). v2 had a listing that could reach
``pending_review`` but had **no path to ``published``**, an install row that
**materialized nothing**, and an approve step that never loaded the pack. The
missing piece was lineage: without a record of WHAT an install created, there is
nothing for an upgrade to replace or an uninstall to remove, so both operations
could only be guessed at.

Tables
------
* ``marketplace_listing`` — what a publisher offers, per version.
* ``marketplace_install`` — one tenant's installation of a listing, now with a
  lifecycle (``status``), an upgrade pointer (``previous_install_id`` /
  ``upgraded_from_version``) and ``uninstalled_at``.
* ``marketplace_install_entities`` — **the lineage**: one row per object the
  install materialized (a workflow, a skill, a skill type, a worker, a knowledge
  collection), so an upgrade can replace exactly those and an uninstall can remove
  exactly those. ``state`` distinguishes still-live from replaced/removed, so
  history survives (soft delete, never a hard DELETE).
* ``marketplace_review`` — one rating per tenant per listing.
* ``marketplace_revenue_ledger`` — provisioned for revenue-share accounting
  (publisher_share / fpt_share per billing period). Not yet written or read by
  application code; kept so paid-marketplace billing lands without another
  migration.

Every CHECK is explicitly named and rendered from ``_status_vocab`` (B-P0-2) —
v2's were anonymous inline lists, so there was no stable name to reconcile.
``publisher_id`` and ``tenant_id`` are TEXT because they hold a verified-identity
subject and a chain slug respectively, never a UUID. Idempotent.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk

POSTGRES_MARKETPLACE = [
    f"""
    CREATE TABLE IF NOT EXISTS marketplace_listing (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        publisher_id TEXT NOT NULL,
        pack_id TEXT NOT NULL,
        version TEXT NOT NULL,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        vertical TEXT NOT NULL,
        region_code TEXT NOT NULL DEFAULT 'vn',
        pricing_model TEXT NOT NULL DEFAULT 'free'
            {_chk('marketplace_listing', 'pricing_model')},
        price NUMERIC(12,2) NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'draft'
            {_chk('marketplace_listing', 'status')},
        ratings_avg NUMERIC(3,2) NOT NULL DEFAULT 0,
        ratings_count INTEGER NOT NULL DEFAULT 0,
        install_count INTEGER NOT NULL DEFAULT 0,
        fpt_verified BOOLEAN NOT NULL DEFAULT FALSE,
        published_by TEXT,
        published_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_listing_vertical ON marketplace_listing(vertical)",
    "CREATE INDEX IF NOT EXISTS idx_listing_status ON marketplace_listing(status)",
    "CREATE INDEX IF NOT EXISTS idx_listing_publisher ON marketplace_listing(publisher_id)",
    "CREATE INDEX IF NOT EXISTS idx_listing_pack_version "
    "ON marketplace_listing(pack_id, version)",
    f"""
    CREATE TABLE IF NOT EXISTS marketplace_install (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id TEXT NOT NULL,
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
        version TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'installed'
            {_chk('marketplace_install', 'status')},
        installed_by TEXT,
        installed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        config_overrides JSONB NOT NULL DEFAULT '{{}}',
        auto_update BOOLEAN NOT NULL DEFAULT TRUE,
        previous_install_id UUID REFERENCES marketplace_install(id),
        upgraded_from_version TEXT,
        uninstalled_at TIMESTAMPTZ,
        uninstalled_by TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_install_tenant ON marketplace_install(tenant_id)",
    # One LIVE install per (tenant, listing). Partial — the v2 index was total,
    # which made uninstall-then-reinstall impossible and erased upgrade history.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_install_tenant_listing_live "
    "ON marketplace_install(tenant_id, listing_id) WHERE status = 'installed'",
    "CREATE INDEX IF NOT EXISTS idx_install_previous "
    "ON marketplace_install(previous_install_id) WHERE previous_install_id IS NOT NULL",
    # ── Lineage: what the install actually created ────────────────────────────
    f"""
    CREATE TABLE IF NOT EXISTS marketplace_install_entities (
        id BIGSERIAL PRIMARY KEY,
        install_id UUID NOT NULL REFERENCES marketplace_install(id),
        tenant_id TEXT NOT NULL,
        entity_kind TEXT NOT NULL {_chk('marketplace_install_entities', 'entity_kind')},
        entity_id TEXT NOT NULL,
        entity_version TEXT NOT NULL DEFAULT '',
        state TEXT NOT NULL DEFAULT 'materialized'
            {_chk('marketplace_install_entities', 'state')},
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT uq_install_entity UNIQUE (install_id, entity_kind, entity_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_install_entities_install "
    "ON marketplace_install_entities(install_id, state)",
    "CREATE INDEX IF NOT EXISTS idx_install_entities_lookup "
    "ON marketplace_install_entities(tenant_id, entity_kind, entity_id)",
    """
    CREATE TABLE IF NOT EXISTS marketplace_review (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
        tenant_id TEXT NOT NULL,
        rating INTEGER NOT NULL CONSTRAINT chk_marketplace_review_rating
            CHECK (rating BETWEEN 1 AND 5),
        comment TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_review_tenant_listing "
    "ON marketplace_review(tenant_id, listing_id)",
    """
    CREATE TABLE IF NOT EXISTS marketplace_revenue_ledger (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        listing_id UUID NOT NULL REFERENCES marketplace_listing(id),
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
    """Apply the marketplace tables. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_MARKETPLACE:
            cur.execute(ddl)
    conn.commit()
