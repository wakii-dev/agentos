"""``etl_id_map`` + per-entity watermark — the cutover's audit trail (ADR-0069 §4.1).

What these are FOR
==================
They are **not** how the job avoids duplicating rows — that is the natural-key upsert
in :mod:`services.runtime.etl_v2.engine`. They exist because a cutover needs two
things the upsert cannot give:

* **"which v2 row became which v3 row"** — ``etl_id_map`` answers it for the one
  entity whose id changes (``departments.slug`` → ``org_units.id``) and for every
  other entity as a cheap provenance record. ADR-0069 §5.3 makes rollback = re-open
  v2 writes + mark the v3 rows, never delete; that marking needs this map.
* **"what still needs moving in the short final pass"** — the watermark lets wave N's
  cutover re-run only rows changed since wave N-1 ("lượt đầu dài, lượt chốt ngắn").

Schema ownership (deviation, recorded)
--------------------------------------
These two tables are ETL-owned state, created here idempotently rather than in
``services/runtime/migrations/`` — that tree is owned by another agent in this wave
(T-33) and is explicitly out of this task's file boundary. The DDL is written to be
copy-pasteable into a migration; the handoff carries it as an INTEGRATION REQUEST so
the canonical path can take ownership. Both statements are ``IF NOT EXISTS`` and may
be replayed, exactly like every migration in this repo.
"""
from __future__ import annotations

import datetime as _dt

DDL: tuple[str, ...] = (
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
)


def ensure_tables(conn) -> None:
    """Create the ETL's own tables if absent. Idempotent, replay-safe."""
    with conn.cursor() as cur:
        for statement in DDL:
            cur.execute(statement)


def record_ids(conn, entity: str, pairs: list[tuple[str, str]]) -> int:
    """Upsert ``(src_id → dst_id)`` provenance for one batch. Returns rows touched.

    ``last_seen`` moves on every pass so a stale mapping (a v2 row deleted between
    waves) is visible as an old ``last_seen`` instead of disappearing silently.
    """
    if not pairs:
        return 0
    with conn.cursor() as cur:
        cur.executemany(
            """
            INSERT INTO etl_id_map (entity, src_id, dst_id)
            VALUES (%s, %s, %s)
            ON CONFLICT (entity, src_id) DO UPDATE
               SET dst_id = EXCLUDED.dst_id, last_seen = NOW()
            """,
            [(entity, src, dst) for src, dst in pairs],
        )
    return len(pairs)


def get_watermark(conn, entity: str) -> _dt.datetime | None:
    """Last successful watermark for ``entity``, or ``None`` (⇒ full pass)."""
    row = conn.execute(
        "SELECT watermark_value FROM etl_watermark WHERE entity = %s AND status = 'ok'",
        (entity,),
    ).fetchone()
    return row[0] if row and row[0] else None


def set_watermark(
    conn,
    entity: str,
    *,
    value: _dt.datetime | None,
    rows_read: int,
    rows_written: int,
    status: str = "ok",
) -> None:
    """Record the end of a pass for ``entity``.

    Only called after that entity reconciled, so a watermark never certifies a pass
    whose numbers did not match — the next run would otherwise skip the rows that
    failed to verify, turning one bad pass into permanent silent data loss.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO etl_watermark
                   (entity, last_run_at, watermark_value, rows_read, rows_written, status)
            VALUES (%s, NOW(), %s, %s, %s, %s)
            ON CONFLICT (entity) DO UPDATE
               SET last_run_at     = NOW(),
                   watermark_value = EXCLUDED.watermark_value,
                   rows_read       = EXCLUDED.rows_read,
                   rows_written    = EXCLUDED.rows_written,
                   status          = EXCLUDED.status
            """,
            (entity, value, rows_read, rows_written, status),
        )


__all__ = ["DDL", "ensure_tables", "get_watermark", "record_ids", "set_watermark"]
