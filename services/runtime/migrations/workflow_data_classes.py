"""Migration: ``workflows.data_classes`` — the data classes a workflow declares (factory GOV2).

The worker-pack loader writes each pack workflow's ``data_classes`` (R-15, NĐ 13) here, so
governance reads a DB column, never the pack file at runtime (rules §5.1): the data-class
LLM guard (``runtime.ai.llm_data_class_guard``) and artifact retention
(``runtime.artifact_retention``). Kept OUT of ``definition_json`` on purpose: adding it there
would change the definition hash of every already-published pack version.

Idempotent (``ADD COLUMN IF NOT EXISTS``); after ``agentos_core`` (``workflows``).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def statements() -> tuple[str, ...]:
    return (
        "ALTER TABLE workflows ADD COLUMN IF NOT EXISTS data_classes JSONB "
        "NOT NULL DEFAULT '[]'::jsonb",
    )


def apply_postgres(conn) -> None:
    """Apply the column. Idempotent."""
    with conn.cursor() as cur:
        for sql in statements():
            cur.execute(sql)
    conn.commit()
    logger.info("workflow_data_classes schema applied")


__all__ = ["apply_postgres", "statements"]
