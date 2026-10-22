r"""Migration: compare the T0 intent kNN on ONE text surface (spec kb-harness-wave-3 R-15, T-6).

Closes **TD-0468 + TD-0475**. ``kb_answer_router`` scores a question against
``kb_intent_example.embedding``, which is the vector of **accented** Vietnamese text
(``intent_seed`` seeds accented examples and grows them from accented FAQ questions).
An employee who types without diacritics is therefore compared ACROSS surfaces: every
similarity drops, and — the part that costs a turn — the drop is **not uniform across
labels**, so the RANKING between intents stops meaning anything (measured: *"toi muon
dc ho tro xac nhan thoi gian cong tac tai cong ty"* scored ``smalltalk = 0.880`` and
was greeted; *"muc ho tro xang xe luan chuyen la bao nhieu"* ended at
``T0_smalltalk``).

This module adds the second surface so both sides can be folded:

* ``kb_intent_example.text_folded`` — **GENERATED ALWAYS … STORED**, exactly
  :data:`_FOLD_SQL`. The same expression ``kb_entity.name_folded`` uses, so the DB and
  :func:`services.runtime.ai.kb_scope.fold` cannot drift: the one Python folder is the
  only thing the router folds a QUESTION with, and the column is the only thing an
  EXAMPLE is folded with. ``test_kb_intent_folded_schema`` pins them character by
  character — a drift is a red test, never a silently depressed score.
* ``kb_intent_example.embedding_folded vector(<embedding_dim>)`` — the vector of that
  folded text, written by ``intent_seed`` (both vectors per row) and rebuilt by
  ``knowledge/reembed.py`` (the ONE owner of "which text is embedded how").
* ``idx_kb_intent_embedding_folded`` — HNSW, **partial** on
  ``embedding_folded IS NOT NULL``, matching the router's folded-lane predicate so
  the ANN probe keeps an index path while the backfill is still incomplete (partial
  HNSW verified against pgvector 0.8.2 via Context7, 2026-10-19).

Shape notes that outlive this file:

* The column is GENERATED rather than written by the application ON PURPOSE: a folded
  copy maintained in Python would need every writer (seed, FAQ sync, admin edit,
  backfill) to remember it, and the first one that forgets produces a row the folded
  lane silently cannot see.
* :func:`schema_complete` is a LOCK-FREE catalog probe and :func:`apply_postgres`
  returns immediately when it is satisfied (same posture as
  ``kb_feedback_wave.schema_complete``): ``migrations.apply`` runs on every ``Store()``
  construction, and re-issuing ``ALTER TABLE … ADD COLUMN IF NOT EXISTS`` takes
  AccessExclusiveLock even when it changes nothing. The probe enumerates precisely
  what this module creates, so unlike a version stamp it cannot drift from the DDL.
* Idempotent throughout (``ADD COLUMN IF NOT EXISTS`` / ``CREATE INDEX IF NOT
  EXISTS``) and self-skipping when the KB layer is absent (no pgvector ⇒ no
  ``kb_intent_example``, no ``kb_unaccent``), exactly like ``kb_entity_layer``.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _HNSW, _embedding_dim

logger = logging.getLogger(__name__)

#: The folded-surface expression. **Must stay character-identical** to
#: ``kb_entity.name_folded`` and to :func:`services.runtime.ai.kb_scope.fold`:
#: lower + unaccent (incl. đ→d, via the IMMUTABLE ``kb_unaccent`` wrapper) + collapse
#: whitespace + trim. Changing it is changing the identity of every folded vector, so
#: it lives here as ONE constant that the parity test reads.
_FOLD_SQL = r"regexp_replace(btrim(kb_unaccent(lower(text))), '\s+', ' ', 'g')"

#: Columns this module adds — also the :func:`schema_complete` probe list.
_EXPECTED_COLUMNS = (("kb_intent_example", "text_folded"),
                     ("kb_intent_example", "embedding_folded"))

#: Indexes this module creates (probed by name: a dropped index is a latency
#: regression on the hot T0 path, not a cosmetic difference).
_EXPECTED_INDEXES = ("idx_kb_intent_embedding_folded",)


def _folded_ddl() -> list[str]:
    """``text_folded`` (GENERATED) + ``embedding_folded`` + the partial HNSW index."""
    dim = _embedding_dim()
    return [
        "ALTER TABLE kb_intent_example ADD COLUMN IF NOT EXISTS text_folded TEXT "
        f"GENERATED ALWAYS AS ({_FOLD_SQL}) STORED",
        "ALTER TABLE kb_intent_example ADD COLUMN IF NOT EXISTS embedding_folded "
        f"vector({dim})",
        # PARTIAL on the router's own predicate (``embedding_folded IS NOT NULL``):
        # the folded lane only ever scores rows that carry the second vector, so the
        # index stays usable — and small — while the backfill rolls through a corpus
        # of 1575 (fptshop) / 2536 (long_chau) rows.
        "CREATE INDEX IF NOT EXISTS idx_kb_intent_embedding_folded "
        "ON kb_intent_example USING hnsw (embedding_folded vector_cosine_ops) "
        f"{_HNSW} WHERE embedding_folded IS NOT NULL",
    ]


def _base_present(conn: Any) -> bool:
    """Is ``kb_intent_example`` + the ``kb_unaccent`` IMMUTABLE wrapper there at all?

    Both come from ``knowledge_policy_kb``; absent only when pgvector was unavailable
    and the whole KB layer was skipped, in which case this module skips too (the same
    graceful degrade ``kb_entity_layer`` and ``kb_feedback_wave`` use).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (to_regclass('public.kb_intent_example') IS NOT NULL) AS tbl, "
            "       (SELECT count(*) FROM pg_proc WHERE proname = 'kb_unaccent') AS fn")
        row = cur.fetchone()
    tbl = bool(row["tbl"] if isinstance(row, dict) else row[0])
    fn = int(row["fn"] if isinstance(row, dict) else row[1])
    return tbl and fn >= 1


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: are both columns AND the index already in place?

    Read-only and exact — it enumerates every object this module produces, so it
    cannot report "complete" for a database missing any of them (including one that
    has the columns but lost the index to a manual DROP).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM information_schema.columns"
            "   WHERE table_schema = 'public'"
            "     AND (table_name, column_name) IN"
            "         (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_indexes"
            "   WHERE schemaname = 'public' AND indexname = ANY(%(idx)s)) AS idx",
            {"ct": [c[0] for c in _EXPECTED_COLUMNS],
             "cc": [c[1] for c in _EXPECTED_COLUMNS],
             "idx": list(_EXPECTED_INDEXES)})
        row = cur.fetchone()
    get = (lambda k, i: row[k]) if isinstance(row, dict) else (lambda k, i: row[i])
    return (int(get("cols", 0)) == len(_EXPECTED_COLUMNS)
            and int(get("idx", 1)) == len(_EXPECTED_INDEXES))


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` that reads "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply the R-15 folded-surface schema. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    if not _base_present(conn):
        logger.warning(
            "kb_intent_folded: kb_intent_example/kb_unaccent missing (pgvector "
            "unavailable) — folded intent surface skipped")
        return
    with conn.cursor() as cur:
        for ddl in _folded_ddl():
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_intent_folded: text_folded + embedding_folded + partial HNSW ready")


__all__ = ["apply_postgres", "schema_complete", "_FOLD_SQL"]
