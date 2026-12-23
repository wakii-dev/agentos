"""Durable, tenant-scoped reconciliation projection read model (ER-2)."""
from __future__ import annotations


POSTGRES_DDL = (
    """
    CREATE TABLE IF NOT EXISTS reconciliation_projections (
        tenant_id       TEXT        NOT NULL,
        run_id          TEXT        NOT NULL,
        step_id         TEXT        NOT NULL,
        schema_version  INTEGER     NOT NULL CHECK (schema_version > 0),
        projection_revision INTEGER NOT NULL DEFAULT 1 CHECK (projection_revision > 0),
        status          TEXT        NOT NULL DEFAULT 'building'
                                   CHECK (status IN ('building','ready','failed','deleted')),
        summary_json    JSONB,
        coverage_json   JSONB,
        rows_inline_json JSONB,
        rows_object_ref JSONB,
        row_count       BIGINT      NOT NULL DEFAULT 0 CHECK (row_count >= 0),
        checksum_sha256 TEXT,
        failure_code    TEXT,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        deleted_at      TIMESTAMPTZ,
        PRIMARY KEY (tenant_id, run_id, step_id, schema_version, projection_revision),
        CONSTRAINT chk_reconciliation_projection_rows_location
          CHECK (rows_inline_json IS NULL OR rows_object_ref IS NULL),
        CONSTRAINT chk_reconciliation_projection_deleted_at
          CHECK ((status = 'deleted') = (deleted_at IS NOT NULL)),
        CONSTRAINT chk_reconciliation_projection_ready_payload
          CHECK (status <> 'ready' OR
                 (summary_json IS NOT NULL AND coverage_json IS NOT NULL
                  AND checksum_sha256 IS NOT NULL)),
        CONSTRAINT chk_reconciliation_projection_failure
          CHECK (status <> 'failed' OR failure_code IS NOT NULL)
    )
    """,
    """
    ALTER TABLE reconciliation_projections
      ADD COLUMN IF NOT EXISTS projection_revision INTEGER NOT NULL DEFAULT 1
      CHECK (projection_revision > 0)
    """,
    """
    DO $$
    DECLARE key_definition TEXT;
    DECLARE key_name TEXT;
    BEGIN
      SELECT conname, pg_get_constraintdef(oid) INTO key_name, key_definition
        FROM pg_constraint
       WHERE conrelid = 'reconciliation_projections'::regclass
         AND contype = 'p';
      IF key_definition NOT LIKE '%projection_revision%' THEN
        EXECUTE format('ALTER TABLE reconciliation_projections DROP CONSTRAINT %I', key_name);
        ALTER TABLE reconciliation_projections
          ADD CONSTRAINT reconciliation_projections_pkey
          PRIMARY KEY (tenant_id, run_id, step_id, schema_version, projection_revision);
      END IF;
    END $$
    """,
    """
    CREATE TABLE IF NOT EXISTS reconciliation_projection_revisions (
        tenant_id       TEXT        NOT NULL,
        run_id          TEXT        NOT NULL,
        projection_revision INTEGER NOT NULL CHECK (projection_revision > 0),
        status          TEXT        NOT NULL DEFAULT 'building'
                                   CHECK (status IN ('building','ready','failed','deleted')),
        failure_code    TEXT,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        deleted_at      TIMESTAMPTZ,
        PRIMARY KEY (tenant_id, run_id, projection_revision),
        CHECK (status <> 'failed' OR failure_code IS NOT NULL),
        CHECK ((status = 'deleted') = (deleted_at IS NOT NULL))
    )
    """,
    """
    INSERT INTO reconciliation_projection_revisions
      (tenant_id, run_id, projection_revision, status, failure_code)
    SELECT tenant_id, run_id, projection_revision,
           CASE WHEN BOOL_AND(status = 'ready') THEN 'ready'
                WHEN BOOL_OR(status = 'failed') THEN 'failed'
                ELSE 'building' END,
           CASE WHEN BOOL_OR(status = 'failed') THEN 'legacy_projection_failed' END
      FROM reconciliation_projections
     WHERE status <> 'deleted'
     GROUP BY tenant_id, run_id, projection_revision
    ON CONFLICT (tenant_id, run_id, projection_revision) DO NOTHING
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_reconciliation_projection_revisions_latest
      ON reconciliation_projection_revisions
         (tenant_id, run_id, projection_revision DESC)
      WHERE status = 'ready'
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_reconciliation_projections_run
      ON reconciliation_projections (tenant_id, run_id, step_id)
      WHERE status <> 'deleted'
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_reconciliation_projections_deleted
      ON reconciliation_projections (deleted_at)
      WHERE status = 'deleted'
    """,
)


def apply_postgres(conn) -> None:
    """Create the ER-2 table and indexes; safe to run repeatedly."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
