"""Migration: ETL v2→v3 bookkeeping — ``etl_id_map`` + ``etl_watermark`` (T-33).

The ETL engine created these two tables itself
(``services/runtime/etl_v2/bookkeeping.py::DDL``) because ``migrations/**`` was
outside its file boundary. The schema owns them now (handoff etl IR #1); the DDL
text is copied VERBATIM from that module, so the two agree statement for
statement. ``bookkeeping.ensure_tables`` keeps working unchanged — every
statement is ``IF NOT EXISTS``, so once the migration has run, the ETL's own call
is simply a no-op.

What they are:

``etl_id_map``
    ``(entity, src_id) → dst_id`` — the durable identity bridge from a v2 row to
    the v3 row it became, so a second pass finds the SAME target instead of
    inserting a twin. Not a cache: dropping it would make the ETL
    non-idempotent for any entity whose v3 id is not derivable from the source
    key.
``etl_watermark``
    one row per entity: when it last ran, how far it got, how many rows moved,
    and whether that pass was clean. This is what makes an incremental window
    ("only rows newer than X") resumable after a failure.

Both tables are PLATFORM bookkeeping, not tenant data: a row records that a
MIGRATION moved an id, so there is no ``tenant_id`` and therefore no RLS policy
(the same posture as ``kb_schema_state``). Idempotent.
"""
from __future__ import annotations

POSTGRES_ETL_BOOKKEEPING = [
    """
    CREATE TABLE IF NOT EXISTS etl_id_map (
        entity     TEXT NOT NULL,
        src_id     TEXT NOT NULL,
        dst_id     TEXT NOT NULL,
        first_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_seen  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (entity, src_id)
    )
    """,
    # Reverse lookup: "which v2 row became this v3 row" — used by the verifier to
    # prove a target was not written twice from two different sources.
    "CREATE INDEX IF NOT EXISTS idx_etl_id_map_dst ON etl_id_map(entity, dst_id)",
    """
    CREATE TABLE IF NOT EXISTS etl_watermark (
        entity          TEXT PRIMARY KEY,
        last_run_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        watermark_value TIMESTAMPTZ,
        rows_read       BIGINT NOT NULL DEFAULT 0,
        rows_written    BIGINT NOT NULL DEFAULT 0,
        status          TEXT NOT NULL DEFAULT 'ok'
    )
    """,
]


def apply_postgres(conn) -> None:
    """Apply the ETL bookkeeping tables to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_ETL_BOOKKEEPING:
            cur.execute(ddl)
    conn.commit()


__all__ = ["POSTGRES_ETL_BOOKKEEPING", "apply_postgres"]
