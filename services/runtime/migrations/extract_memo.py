"""``extract_memo`` — a remembered ``extract`` answer per input (spec ams-w1-stable-rule-detect
D-1, #3082).

One row = the model's structured output (``tool_input``) for ONE byte-identical
model input: tenant + ``memo_key`` (sha256 of model, system prompt, tool schema and the
REDACTED document). The stored output holds only redaction tokens, never the original
PII (R-4); the caller restores PII per run, as for a live call.

Idempotent (``IF NOT EXISTS``); standalone tenant table (declarative RLS, ``_tenant_rls``).
"""
from __future__ import annotations

from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS extract_memo (
        tenant_id   TEXT NOT NULL,
        memo_key    TEXT NOT NULL,                -- sha256 hex of the model input
        tool_input  JSONB NOT NULL,
        model       TEXT NOT NULL DEFAULT '',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (tenant_id, memo_key)
    )
    """,
    *tenant_rls_statements("extract_memo"),
)


def apply_postgres(conn) -> None:
    """Apply the table and its tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
