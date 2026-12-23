"""Period dataset store + catalog — domain-owned schema (spec: dataset-persist-activity).

Creates two tables that back the ``dataset_register`` + ``dataset_persist`` activities
(implements T-2 "idempotent ingest" of the parent ``period-dataset-retention`` spec):

  * ``domain.dataset_catalog`` — the dataset registry. One row per distinct source,
    identified by ``UNIQUE (tenant, portal, column_signature)`` (the "register-or-get"
    key). Holds the dataset DEFINITION (natural_key / business_date map / PII policy /
    retention policy) set at CREATE time. ``natural_key`` etc. are ORDINARY columns —
    declaring them differently on a later run does NOT fork a new dataset (identity is
    the column signature, not the key). ``dataset_id`` is system-generated
    ``'<tenant>:<portal>:<uuid>'`` — never user-typed.

  * ``domain.period_dataset_records`` — the versioned, partitioned data plane. Every
    ingested frame row lands here. PARTITION BY RANGE (business_date), monthly, so a
    one-month query prunes to one partition and retention can DETACH/DROP a whole month
    cheaply (parent spec R-7). All business columns live in ``payload`` jsonb (generic,
    no per-case columns — R-5). Restatement-safe: ``version`` in the PK keeps prior
    versions; the ``dataset_persist`` activity does a read-modify-write (no
    ``ON CONFLICT``) — see the activity for the write policy.

Ordering (see ``migrations/__init__``): this migration is wired AFTER
``portal_catalog_tenant`` because ``dataset_catalog``'s composite FK
``(tenant, portal) -> portal_catalog (tenant_id, source_system)`` references the
per-tenant PK that migration installs. Running earlier would fail (no such unique key).

FK rationale (A3b): a hard FK guarantees a dataset can only register against a portal
that already exists in the tenant's ``portal_catalog`` — a bad/unknown portal is
rejected at the DB, not merely by app code.

Idempotent: every statement uses IF NOT EXISTS; safe to re-run.
"""
from __future__ import annotations

POSTGRES_DDL = [
    # ── Dataset catalog ───────────────────────────────────────────────────────
    # Identity = (tenant, portal, column_signature). natural_key / business_date_map /
    # pii_policy / retention_policy are ORDINARY (definition) columns, set at CREATE.
    # dimension/measure are NOT stored here — grouping/reading is the report layer's
    # concern (parent spec R-3), open-ended per workflow.
    """
    CREATE TABLE IF NOT EXISTS domain.dataset_catalog (
        dataset_id        TEXT        PRIMARY KEY,
        tenant            TEXT        NOT NULL,
        portal            TEXT        NOT NULL,
        column_signature  TEXT        NOT NULL,
        columns_raw       JSONB       NOT NULL DEFAULT '[]'::jsonb,
        natural_key       JSONB       NOT NULL DEFAULT '[]'::jsonb,
        business_date_map JSONB       NOT NULL DEFAULT '{}'::jsonb,
        pii_policy        JSONB,
        retention_policy  JSONB,
        owner             TEXT,
        workflow_id       TEXT,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT dataset_catalog_identity UNIQUE (tenant, portal, column_signature)
    )
    """,
    # Composite FK → the per-tenant portal_catalog PK (A3b). Added separately because
    # PostgreSQL has no ``ADD CONSTRAINT IF NOT EXISTS`` syntax. ``_FK_DDL`` below uses
    # a catalog guard while keeping the required constraint fail-closed.

    # ── Period dataset records (partitioned data plane) ─────────────────────────
    # Monthly RANGE partitions on business_date. The parent (this DDL) carries no
    # partitions; ``dataset_persist`` ensures the month partition exists before writing
    # (dynamic CREATE ... PARTITION OF). UNIQUE/PK on a partitioned table MUST include
    # the partition key (business_date) — Postgres constraint.
    """
    CREATE TABLE IF NOT EXISTS domain.period_dataset_records (
        tenant_id      TEXT        NOT NULL,
        dataset_id     TEXT        NOT NULL,
        source         TEXT        NOT NULL,
        business_date  DATE        NOT NULL,
        natural_key    TEXT        NOT NULL,
        version        INT         NOT NULL DEFAULT 1,
        payload        JSONB       NOT NULL,
        checksum       TEXT,
        written_by     TEXT,
        run_id         TEXT,
        status         TEXT        NOT NULL DEFAULT 'active',
        ingested_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, dataset_id, business_date, natural_key, version)
    ) PARTITION BY RANGE (business_date)
    """,
    # Lookup for "latest version of a key" (the read-modify-write in dataset_persist)
    # and for catalog-scoped reads. Created on the partitioned parent → propagates to
    # every partition.
    """
    CREATE INDEX IF NOT EXISTS idx_pdr_key_version
    ON domain.period_dataset_records (tenant_id, dataset_id, business_date, natural_key, version DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_pdr_run_id
    ON domain.period_dataset_records (run_id)
    WHERE run_id IS NOT NULL
    """,
]

# Guarded composite FK. Missing/invalid prerequisites still raise and roll back the
# entire migration; only an already-present constraint is an idempotent no-op.
_FK_DDL = """
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
          FROM pg_constraint
         WHERE conname = 'dataset_catalog_portal_fk'
           AND conrelid = 'domain.dataset_catalog'::regclass
    ) THEN
        IF NOT EXISTS (
            SELECT 1
              FROM pg_constraint c
             WHERE c.conname = 'dataset_catalog_portal_fk'
               AND c.conrelid = 'domain.dataset_catalog'::regclass
               AND c.contype = 'f'
               AND c.confrelid = 'portal_catalog'::regclass
               AND c.confdeltype = 'r'
               AND c.conkey = ARRAY[
                   (SELECT attnum FROM pg_attribute
                     WHERE attrelid = c.conrelid AND attname = 'tenant'),
                   (SELECT attnum FROM pg_attribute
                     WHERE attrelid = c.conrelid AND attname = 'portal')
               ]::smallint[]
               AND c.confkey = ARRAY[
                   (SELECT attnum FROM pg_attribute
                     WHERE attrelid = c.confrelid AND attname = 'tenant_id'),
                   (SELECT attnum FROM pg_attribute
                     WHERE attrelid = c.confrelid AND attname = 'source_system')
               ]::smallint[]
        ) THEN
            RAISE EXCEPTION
                'dataset_catalog_portal_fk exists with an unexpected definition';
        END IF;
    ELSE
        ALTER TABLE domain.dataset_catalog
            ADD CONSTRAINT dataset_catalog_portal_fk
            FOREIGN KEY (tenant, portal)
            REFERENCES portal_catalog (tenant_id, source_system)
            ON DELETE RESTRICT;
    END IF;
END
$$
"""


def apply_postgres(conn) -> None:
    """Create the period dataset store atomically, including its required portal FK.

    A missing ``portal_catalog`` table or composite key is a migration-order/schema
    defect, not an optional legacy mode. Roll back and propagate every such failure so
    service readiness cannot succeed with weaker referential integrity. The catalog
    guard in ``_FK_DDL`` makes a second successful run a clean no-op.
    """
    try:
        with conn.cursor() as cur:
            for ddl in POSTGRES_DDL:
                cur.execute(ddl)
            cur.execute(_FK_DDL)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
