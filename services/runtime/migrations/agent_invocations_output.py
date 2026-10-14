"""Add ``agent_invocations.output_json`` — persist the real invocation output.

MR-D / P0-5. The at-least-once idempotency cache (``AgentRuntime.invoke`` keyed
on ``invocation_id = sha256(run_id:task_id:attempt)``) used to short-circuit a
repeated invocation by returning a ``{_cached: True}`` sentinel, which DROPS the
originally-computed output. Because the output was never persisted in a
re-readable form, a Temporal at-least-once retry yielded an empty/sentinel
result and downstream steps (reconciliation) silently operated on nothing.

This column stores the JSON-serialized output of a SUCCEEDED invocation so a
cache hit can return the REAL prior output instead of a sentinel.

Stored as TEXT (JSON string), nullable for back-compat: legacy rows written
before this migration have ``output_json IS NULL`` — the cache path treats a
NULL as "no re-readable output" and falls back to re-running rather than
returning empty data.
"""
from __future__ import annotations

POSTGRES_DDL = [
    """
    DO $$ BEGIN
        ALTER TABLE agent_invocations ADD COLUMN IF NOT EXISTS output_json TEXT;
    EXCEPTION WHEN duplicate_column OR undefined_table THEN NULL;
    END $$
    """,
]


def apply_postgres(conn) -> None:
    with conn.cursor() as cur:
        for ddl in POSTGRES_DDL:
            cur.execute(ddl)
    conn.commit()
