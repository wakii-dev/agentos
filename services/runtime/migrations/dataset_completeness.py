"""Fetch lifecycle and per-day coverage ledger for period datasets."""
from __future__ import annotations


POSTGRES_DDL = [
    """
    DO $$
    BEGIN
        IF EXISTS (
            SELECT 1 FROM pg_constraint
             WHERE conname = 'dataset_catalog_tenant_dataset_uniq'
               AND conrelid = 'domain.dataset_catalog'::regclass
        ) THEN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint c
                 WHERE c.conname = 'dataset_catalog_tenant_dataset_uniq'
                   AND c.conrelid = 'domain.dataset_catalog'::regclass
                   AND c.contype = 'u'
                   AND c.conkey = ARRAY[
                       (SELECT attnum FROM pg_attribute
                         WHERE attrelid = c.conrelid AND attname = 'tenant'),
                       (SELECT attnum FROM pg_attribute
                         WHERE attrelid = c.conrelid AND attname = 'dataset_id')
                   ]::smallint[]
            ) THEN
                RAISE EXCEPTION
                    'dataset catalog tenant/dataset constraint has unexpected definition';
            END IF;
        ELSE
            ALTER TABLE domain.dataset_catalog
                ADD CONSTRAINT dataset_catalog_tenant_dataset_uniq
                UNIQUE (tenant, dataset_id);
        END IF;
    END
    $$
    """,
    """
    CREATE TABLE IF NOT EXISTS domain.dataset_fetch_runs (
        fetch_id         TEXT        PRIMARY KEY,
        tenant_id       TEXT        NOT NULL,
        dataset_id      TEXT        NOT NULL,
        portal          TEXT        NOT NULL,
        workflow_id     TEXT,
        run_id          TEXT        NOT NULL,
        step_id         TEXT        NOT NULL,
        requested_start DATE        NOT NULL,
        requested_end   DATE        NOT NULL,
        status          TEXT        NOT NULL,
        receipt         JSONB,
        failure_code    TEXT,
        started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        completed_at    TIMESTAMPTZ,
        failed_at       TIMESTAMPTZ,
        CONSTRAINT dataset_fetch_runs_range_check
            CHECK (requested_start <= requested_end),
        CONSTRAINT dataset_fetch_runs_status_check
            CHECK (status IN ('running', 'complete', 'failed')),
        CONSTRAINT dataset_fetch_runs_identity_unique
            UNIQUE (fetch_id, tenant_id, dataset_id),
        CONSTRAINT dataset_fetch_runs_catalog_fk
            FOREIGN KEY (tenant_id, dataset_id)
            REFERENCES domain.dataset_catalog (tenant, dataset_id)
            ON DELETE RESTRICT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS domain.dataset_date_coverage (
        tenant_id       TEXT        NOT NULL,
        dataset_id      TEXT        NOT NULL,
        business_date   DATE        NOT NULL,
        fetch_id        TEXT        NOT NULL,
        rows_fetched    INT         NOT NULL DEFAULT 0,
        rows_inserted   INT         NOT NULL DEFAULT 0,
        rows_updated    INT         NOT NULL DEFAULT 0,
        rows_noop       INT         NOT NULL DEFAULT 0,
        rows_deduped    INT         NOT NULL DEFAULT 0,
        recorded_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (fetch_id, business_date),
        CONSTRAINT dataset_date_coverage_counts_check CHECK (
            rows_fetched >= 0 AND rows_inserted >= 0 AND rows_updated >= 0
            AND rows_noop >= 0 AND rows_deduped >= 0
            AND rows_fetched = rows_inserted + rows_updated + rows_noop + rows_deduped
        ),
        CONSTRAINT dataset_date_coverage_fetch_fk
            FOREIGN KEY (fetch_id, tenant_id, dataset_id)
            REFERENCES domain.dataset_fetch_runs (fetch_id, tenant_id, dataset_id)
            ON DELETE RESTRICT
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_dataset_coverage_lookup
    ON domain.dataset_date_coverage (tenant_id, dataset_id, business_date)
    """,
    """
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'domain_writer') THEN
            GRANT SELECT, INSERT, UPDATE ON domain.dataset_fetch_runs TO domain_writer;
            GRANT SELECT, INSERT ON domain.dataset_date_coverage TO domain_writer;
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'domain_reader') THEN
            GRANT SELECT ON domain.dataset_fetch_runs TO domain_reader;
            GRANT SELECT ON domain.dataset_date_coverage TO domain_reader;
        END IF;
    END
    $$
    """,
]


def apply_postgres(conn) -> None:
    """Install the additive ledger schema atomically and idempotently."""
    try:
        with conn.cursor() as cur:
            for ddl in POSTGRES_DDL:
                cur.execute(ddl)
        conn.commit()
    except Exception:
        conn.rollback()
        raise


__all__ = ["POSTGRES_DDL", "apply_postgres"]
