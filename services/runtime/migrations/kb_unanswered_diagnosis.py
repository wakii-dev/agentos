"""Migration: ``kb_unanswered.diagnosis`` — WHY a question was not answered, as DATA (R-1/R-2).

**Why.** Until now a backlog row carried one ``reason`` string; finding out what
retrieval, the FAQ tier and the gates actually saw meant re-running the cascade by
hand in a pod (RCA 2026-10-29, spec ``kb-learning-loop``). The cascade now carries a
:class:`~services.runtime.ai.kb_turn_trace.TurnTrace`, and the row stores it:

* ``diagnosis JSONB`` — ``kb_unanswered_diagnosis.build`` output: the trace's
  ``to_dict()`` (ids, scores, enums, counts — never question or passage text, every
  string leaf re-checked by ``kb_turn_trace.redaction_safe``) plus the row's own
  ``reason`` / ``stopped_at_tier`` / ``verdict`` and the per-turn rerank status;
* ``diagnosis_group TEXT`` — the deterministic group code of
  ``kb_unanswered_groups.classify`` (the rules are versioned DATA,
  ``ai/kb_unanswered_groups.fixture.json``); no DB CHECK on purpose: the vocabulary
  grows by editing that file, and a second copy here would drift;
* ``diagnosis_version TEXT`` — ``<trace v>/<rules version>``, so a row classified by an
  older rule set can be told apart (and re-classified) later.

All three are NULL on rows written before this migration and on rows whose diagnosis
write failed (best-effort: the refusal itself is never retracted). The index serves
the admin "group × day" counts (``GET /kb/unanswered/groups``).

Idempotent (``ADD COLUMN IF NOT EXISTS`` / ``CREATE INDEX IF NOT EXISTS``),
:func:`schema_complete` is a lock-free probe so the every-boot run is a no-op, and it
self-skips without the KB layer (``kb_unanswered`` is created with it).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

TABLE = "kb_unanswered"
COLUMNS: tuple[tuple[str, str], ...] = (
    ("diagnosis", "JSONB"),
    ("diagnosis_group", "TEXT"),
    ("diagnosis_version", "TEXT"),
)
INDEX = "idx_kb_unanswered_diagnosis_group"


def _ddl() -> list[str]:
    return [
        *(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS {name} {kind}"
          for name, kind in COLUMNS),
        f"CREATE INDEX IF NOT EXISTS {INDEX} "
        f"ON {TABLE} (tenant_id, diagnosis_group, created_at DESC)",
    ]


def _one(conn: Any, sql: str, params: tuple) -> Any:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    if row is None:
        return None
    return row[0] if isinstance(row, (tuple, list)) else next(iter(row.values()))


def schema_complete(conn: Any) -> bool:
    """Lock-free probe: KB layer absent, or the three columns + the index exist."""
    if _one(conn, "SELECT to_regclass(%s)", (f"public.{TABLE}",)) is None:
        return True
    have = _one(conn, "SELECT count(*) FROM information_schema.columns "
                      "WHERE table_schema = 'public' AND table_name = %s "
                      "AND column_name = ANY(%s)", (TABLE, [c for c, _ in COLUMNS]))
    index = _one(conn, "SELECT to_regclass(%s)", (f"public.{INDEX}",))
    return int(have or 0) == len(COLUMNS) and index is not None


def apply_postgres(conn: Any) -> None:
    """Add the diagnosis columns + group index to ``kb_unanswered``. Idempotent."""
    if schema_complete(conn):
        return
    with conn.cursor() as cur:
        for ddl in _ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_unanswered: diagnosis columns ready (kb-learning-loop R-1)")


__all__ = ["COLUMNS", "INDEX", "TABLE", "apply_postgres", "schema_complete"]
