"""D2-HARNESS (tk_1c1c1de4ab): night-mode + retention per org —
org_settings (config nguồn sự thật duy nhất per org) + cột tickets
night_queued_at / retention_flagged_at / priority. Idempotent."""
from __future__ import annotations

POSTGRES_DDL = [
    """
    CREATE TABLE IF NOT EXISTS org_settings (
        org_id TEXT PRIMARY KEY,
        night_mode JSONB NOT NULL DEFAULT '{}'::jsonb,
        retention JSONB NOT NULL DEFAULT '{}'::jsonb,
        nda JSONB NOT NULL DEFAULT '{}'::jsonb,
        updated_at BIGINT NOT NULL DEFAULT 0
    );
    """,
    """
    ALTER TABLE org_settings ADD COLUMN IF NOT EXISTS nda JSONB NOT NULL DEFAULT '{}'::jsonb;
    """,
    """
    ALTER TABLE tickets ADD COLUMN IF NOT EXISTS night_queued_at BIGINT;
    """,
    """
    ALTER TABLE tickets ADD COLUMN IF NOT EXISTS retention_flagged_at BIGINT;
    """,
    """
    ALTER TABLE tickets ADD COLUMN IF NOT EXISTS priority SMALLINT NOT NULL DEFAULT 2;
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_tickets_retention_flag
    ON tickets (retention_flagged_at) WHERE retention_flagged_at IS NULL;
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
    # (tk_37e0947a30) D1-P2 chain — cùng đợt deploy, idempotent
    from .audit_pipeline_events import apply_postgres as apply_audit
    apply_audit(conn)
    from .org_brain import apply_postgres as apply_brain
    apply_brain(conn)
