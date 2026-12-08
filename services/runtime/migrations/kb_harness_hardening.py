"""Migration: ONE idempotent schema change set for ``docs/specs/kb-harness-hardening.html``.

Stage 0 of the wave. Every table / column / CHECK the stage-1 and stage-2 slices
need lands HERE, so no slice adds a second migration. The full DDL contract (types,
allowed values, consumers) is ``docs/_handoff/kb-harness-hardening-stage-0-done.md``
— read that before coding against these columns. Requirement → object:

* **R-1** an infrastructure failure must be *distinguishable* from "no document says
  so". Both vocabularies a turn's terminal state is written into are widened with
  :data:`INFRA_ERROR` — ``kb_message.verdict`` (``kb_message_verdict_check``, the
  frame's verdict) **and** ``kb_message.outcome`` (``kb_message_outcome_chk``, the
  ``finally`` write). Both, because the invariant ``kb_turn_outcome.recording``
  rests on is "a finished turn's outcome IS the verdict of its ``done`` frame": if
  only one side accepted the value, the other would raise a CheckViolation inside
  the ``finally`` and the turn would be lost exactly like E-13. No new
  ``kb_unanswered.reason`` value is invented — R-1's rule is that an infra turn
  writes NO backlog row at all, which no DDL can express, only the answer path.
* **R-4** **needs no DDL** and that is a verified fact, not an omission:
  ``kb_document.error_code`` and ``kb_ingest_job.error_code`` are plain ``TEXT``
  with no CHECK (``knowledge_policy_kb._document_ddl`` ·
  ``knowledge_policy_kb_tables._tables_ddl``), and ``'failed'`` is already in BOTH
  status vocabularies (:data:`~knowledge_policy_kb.DOC_STATUSES` ·
  :data:`~knowledge_policy_kb.INGEST_JOB_STATUSES`), so
  ``status='failed' + error_code='ingest_interrupted'`` is storable today.
  ``test_kb_harness_hardening_schema.TestIngestInterrupted`` pins that, so a later
  wave cannot narrow it without a red test.
* **R-5** :func:`_faq_variant_ddl` — ``kb_faq_variant``, one embedded row per *way of
  asking*. The ways themselves already exist as ``kb_faq.paraphrases`` (JSONB, added
  by ``knowledge_policy_kb_derived``); what did not exist is a VECTOR for them, which
  is the whole G5(a) gap: only the original ``kb_faq.embedding`` was ever scored.
  Deliberately a child TABLE, not an array column: pgvector indexes a column, so N
  ways of asking need N rows for the HNSW index to serve ``max(sim)``.
* **R-11** :func:`_faq_dup_ddl` — ``kb_faq.near_dup_of`` / ``near_dup_score`` /
  ``needs_dup_review``. A *review flag*, never a delete: R-11's rule is "two FAQs that
  read alike but grant different things must BOTH survive".
* **R-13** :func:`_message_ddl` — ``kb_message.category_id`` / ``department_codes``,
  the two statistics dimensions TD-0455 will report on.

Shape notes that outlive this file:

* :func:`schema_complete` is a LOCK-FREE probe and :func:`apply_postgres` returns at
  once when it holds — ``migrations.apply`` runs on EVERY ``Store()`` construction and
  a re-issued ``ALTER TABLE`` takes AccessExclusiveLock even when it changes nothing
  (the pattern that once stalled a live KB turn). Its column list is DERIVED from the
  DDL (:data:`_NEW_COLUMNS`) so it cannot drift, and the widened verdict vocabulary is
  probed by constraint DEFINITION, not name: ``kb_message_verdict_check`` is created
  inline by ``knowledge_policy_kb_tables`` and REPLACED once here (the runtime bridge
  ``kb_answer_store.ensure_verdict_vocabulary`` is then a no-op). v3 port (spec
  ``kb-v2-port`` R-26): ``kb_message_outcome_chk`` is no longer re-widened here — its
  ONE writer, ``kb_quality_wave2``, writes the final set incl. ``infra_error``.
* Single half, pgvector presence-probed: every object here hangs off ``kb_faq`` /
  ``kb_message``, which do not exist without pgvector, so the whole module skips
  (with a warning) rather than half-applying — the degrade ``kb_entity_layer``
  already uses.
* Idempotent throughout: safe on every boot, and it never touches a row — no
  backfill belongs here. Re-embedding the existing FAQs' ways of asking (R-5) is a
  countable CLI pass with a dry-run (``knowledge/reembed.py``, stage 1-E), because it
  calls the embedding provider: a boot must never do that.
"""
from __future__ import annotations

import logging
from typing import Any

from ._kb_vocab import HARDENING_TURN_OUTCOMES, HARDENING_VERDICTS, INFRA_ERROR
from .knowledge_policy_kb import _HNSW, _check, _embedding_dim, _in

logger = logging.getLogger(__name__)

# ``INFRA_ERROR`` (R-1: the turn ended because a leg of the harness FAILED, not because
# the corpus has no answer — ``abstained`` would be a lie about our own outage),
# ``HARDENING_VERDICTS`` and ``HARDENING_TURN_OUTCOMES`` live in ``_kb_vocab`` and are
# re-exported here (v2 import surface). v3 (spec ``kb-v2-port`` R-26): this module is
# the ONE replacement writer of ``kb_message_verdict_check``; ``kb_message_outcome_chk``
# is written ONCE, already final with ``infra_error``, by ``kb_quality_wave2``.
#: ``kb_faq_variant.source``: ``question`` = the FAQ's own ``question`` text,
#: ``paraphrase`` = one entry of ``kb_faq.paraphrases``. Closed, because the T1 score
#: is ``max()`` over these rows and an unrecognised provenance would make "which way
#: of asking won" unanswerable.
VARIANT_SOURCES = ("question", "paraphrase")

#: ``(table, column-definition)`` — the ONE list of columns this wave adds; both the
#: ``ALTER TABLE`` statements and the :func:`schema_complete` probe come from it, so
#: the probe cannot drift.
#:
#: ``near_dup_of`` is ``ON DELETE SET NULL``: the partner FAQ may be deleted, and a
#: RESTRICT would turn that into a hard error while a dangling id would show HR a pair
#: whose other half no longer exists. Nulling the pointer leaves ``needs_dup_review``
#: standing — a flag HR can still clear, which is why there is deliberately NO
#: "flag ⇒ pointer" pairing CHECK (it would make the partner's delete fail).
_NEW_COLUMNS: tuple[tuple[str, str], ...] = (
    ("kb_faq", "near_dup_of BIGINT REFERENCES kb_faq(id) ON DELETE SET NULL"),
    ("kb_faq", "near_dup_score REAL"),
    ("kb_faq", "needs_dup_review BOOLEAN NOT NULL DEFAULT FALSE"),
    ("kb_message", "category_id BIGINT REFERENCES kb_category(id)"),
    ("kb_message", "department_codes TEXT[]"),
    # D-8 (spec kb-faq-generation-coverage, #2817): how the turn's question was resolved
    # (rewrite outcome/source + slot spans), written once at emit_done; NULL = not recorded.
    ("kb_message", "turn_state JSONB"),
)
_EXPECTED_COLUMNS = tuple((t, c.split()[0]) for t, c in _NEW_COLUMNS)

#: Named CHECKs installed here (the REPLACED ``kb_message_verdict_check`` is probed by
#: DEFINITION separately — a name cannot prove it was widened).
_EXPECTED_CONSTRAINTS = (
    "kb_faq_variant_source_chk", "kb_faq_variant_text_chk",
    "kb_faq_near_dup_self_chk", "kb_faq_near_dup_score_chk",
    "kb_faq_needs_dup_review_chk", "kb_message_department_codes_chk",
)

#: ``(constraint, token)``: the token MUST appear in the constraint definition,
#: proving THIS wave widened the vocabulary and the earlier owner has not narrowed it
#: back. ``kb_message_verdict_check`` is the auto-generated name of the INLINE CHECK
#: in ``knowledge_policy_kb_tables`` — the same name ``kb_answer_store``'s runtime
#: bridge keys on, so widening it under that name keeps the bridge a no-op instead of
#: a second authority.
_EXPECTED_VOCABULARY = (("kb_message_verdict_check", INFRA_ERROR),)

#: Tables this migration needs. Absent ⇒ pgvector unavailable ⇒ whole module skipped.
_KB_TABLES = ("kb_faq", "kb_message", "kb_category")
_VARIANT_TABLE = "kb_faq_variant"
_VARIANT_POLICY = "kb_faq_variant_tenant"


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _add_columns(*tables: str) -> list[str]:
    """``ADD COLUMN IF NOT EXISTS`` for the :data:`_NEW_COLUMNS` of ``tables``."""
    return [f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c}"
            for t, c in _NEW_COLUMNS if t in tables]


def _faq_variant_ddl(dim: int) -> list[str]:
    """``kb_faq_variant`` — one embedded way of asking per row (R-5).

    ``ON DELETE CASCADE`` (not ``SET NULL``, the choice everywhere else here): a
    variant has no meaning without its FAQ, and an orphan carrying an embedding would
    stay in the ANN index and could win T1 for an answer that no longer exists —
    silent-wrong of the worst kind. Same embedder, same prefix and the same dim as
    ``kb_faq.embedding`` (``faq_store.embed_question``, ``kind='query'``), because the
    router compares BOTH against one query vector; a second dim would not be a
    degraded score, it would be a runtime error.
    """
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_faq_variant (
            id         BIGSERIAL PRIMARY KEY,
            tenant_id  TEXT NOT NULL,
            faq_id     BIGINT NOT NULL REFERENCES kb_faq(id) ON DELETE CASCADE,
            text       TEXT NOT NULL,
            source     TEXT NOT NULL DEFAULT 'paraphrase',
            embedding  vector({dim}),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (faq_id, text)
        )
        """,
        _check(_VARIANT_TABLE, "kb_faq_variant_source_chk",
               f"source IN ({_in(VARIANT_SOURCES)})"),
        # A blank way of asking embeds to a meaningless vector that still competes in
        # the ANN scan. ``btrim`` is given the FULL whitespace set explicitly: its
        # default trims SPACES only, so a tab/newline-only text passes a plain
        # ``btrim(text) <> ''`` (verified — the test for it was red until this cast a
        # wider net). ``UNIQUE (faq_id, text)`` (the ``kb_intent_example`` shape) makes
        # the stage-1 backfill exactly idempotent AND countable via
        # ``ON CONFLICT DO NOTHING`` + ``rowcount``.
        _check(_VARIANT_TABLE, "kb_faq_variant_text_chk",
               r"btrim(text, E' \t\r\n') <> ''"),
        f"CREATE INDEX IF NOT EXISTS idx_kb_faq_variant_embedding ON kb_faq_variant "
        f"USING hnsw (embedding vector_cosine_ops) {_HNSW}",
        # Serving binds the reader's VISIBLE tenant set and joins back to the FAQ
        # (``kb_answer_router._FAQ_SQL``); the backfill walks it per tenant.
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_variant_servable "
        "ON kb_faq_variant (tenant_id, faq_id) WHERE embedding IS NOT NULL",
    ]


def _faq_variant_rls_ddl() -> list[str]:
    """Same posture as ``kb_faq`` (``tenant_id`` NOT NULL ⇒ no shared-NULL rows):
    read and write confined to the caller's own tenant."""
    return [
        f"ALTER TABLE {_VARIANT_TABLE} ENABLE ROW LEVEL SECURITY",
        f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{_VARIANT_TABLE}'
                             AND policyname = '{_VARIANT_POLICY}') THEN
                CREATE POLICY {_VARIANT_POLICY} ON {_VARIANT_TABLE}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """,
    ]


def _faq_dup_ddl() -> list[str]:
    """Near-duplicate review flag (R-11) — a signal for HR, never an edit."""
    return [
        *_add_columns("kb_faq"),
        # A FAQ cannot duplicate itself: a self-pair would show HR a review item with
        # nothing to compare and double every count.
        _check("kb_faq", "kb_faq_near_dup_self_chk",
               "near_dup_of IS NULL OR near_dup_of <> id"),
        # Cosine SIMILARITY, so [-1, 1] — not [0, 1]: pgvector's cosine distance runs
        # to 2. The bound still catches the class the range exists for (a threshold of
        # 0.90 compared against a 90 that passes everything).
        _check("kb_faq", "kb_faq_near_dup_score_chk",
               "near_dup_score IS NULL "
               "OR (near_dup_score >= -1 AND near_dup_score <= 1)"),
        # Fail-loud pairing: a flag with no number is unactionable — HR cannot judge
        # "how alike" without it. The POINTER is deliberately not required (see
        # :data:`_NEW_COLUMNS`: ``ON DELETE SET NULL`` may clear it).
        _check("kb_faq", "kb_faq_needs_dup_review_chk",
               "needs_dup_review IS FALSE OR near_dup_score IS NOT NULL"),
        # HR's worklist: "which FAQs need a duplicate check", per tenant.
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_needs_dup_review "
        "ON kb_faq (tenant_id, near_dup_score DESC) WHERE needs_dup_review",
    ]


def _message_ddl() -> list[str]:
    """Per-turn statistics dimensions (R-13) + the infra verdict/outcome (R-1).

    ``department_codes`` is an ARRAY of SSO codes (an employee can sit in more than
    one unit) and carries codes only, never names — R-13's "mã SSO, không tên".
    """
    return [
        *_add_columns("kb_message"),
        # One representation of "unknown" (NULL). An empty array would be a second
        # one, and every ``category/department IS NOT NULL`` count would quietly
        # include turns that know nothing. NULL/blank members are rejected for the
        # same reason: they aggregate into a bucket with no name.
        _check("kb_message", "kb_message_department_codes_chk",
               "department_codes IS NULL OR ("
               "array_position(department_codes, NULL) IS NULL "
               "AND array_length(department_codes, 1) IS NOT NULL "
               "AND NOT ('' = ANY(department_codes)))"),
        # R-13's report reads "turns by category, newest first", per tenant — the
        # ``idx_kb_unanswered_category`` shape.
        "CREATE INDEX IF NOT EXISTS idx_kb_message_category "
        "ON kb_message (tenant_id, category_id, created_at DESC) "
        "WHERE category_id IS NOT NULL",
        # R-1. The inline ``kb_message_verdict_check`` (created with the table) is
        # REPLACED once (``_check`` only ADDS a MISSING constraint and cannot widen one).
        # ``kb_message_outcome_chk`` already admits ``infra_error`` (kb_quality_wave2).
        "ALTER TABLE kb_message DROP CONSTRAINT IF EXISTS kb_message_verdict_check",
        _check("kb_message", "kb_message_verdict_check",
               f"verdict IS NULL OR verdict IN ({_in(HARDENING_VERDICTS)})"),
    ]


def _kb_base_present(conn: Any) -> bool:
    """Are the KB tables this migration hangs off there at all?"""
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL",
                    (list(_KB_TABLES),))
        return int(cur.fetchone()["n"]) == len(_KB_TABLES)


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact — every column, named CHECK, both widened vocabularies, the
    variant table at the CONFIGURED embedding dim, and its RLS policy. The dim is
    part of the probe for the same reason ``knowledge_policy_kb`` probes it: a
    ``vector(768)`` table on a 1024-dim deployment fails at query time, not here.

    TOTAL on any database where :func:`_kb_base_present` holds — it reads only system
    catalogs and resolves the variant table with ``to_regclass`` (NULL when absent)
    rather than ``::regclass`` (which raises). That is why there is no
    ``_schema_complete_safe`` wrapper here: a pre-wave DB answers ``False``, it does
    not throw.
    """
    dim = _embedding_dim()
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM information_schema.columns"
            "   WHERE table_schema = 'public'"
            "     AND (table_name, column_name) IN"
            "         (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_constraint"
            "   WHERE contype = 'c' AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM unnest(%(vn)s::text[], %(vt)s::text[]) v(n, t)"
            "   WHERE EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conname = v.n"
            "     AND pg_get_constraintdef(c.oid) LIKE '%%' || v.t || '%%')) AS vocab,"
            " (SELECT count(*) FROM pg_attribute WHERE attname = 'embedding'"
            "   AND atttypmod = %(dim)s"
            "   AND attrelid = to_regclass('public.' || %(var)s)) AS dims,"
            " (SELECT count(*) FROM pg_class c JOIN pg_namespace n"
            "     ON n.oid = c.relnamespace WHERE n.nspname = 'public'"
            "   AND c.relname = %(var)s AND c.relrowsecurity) AS rls,"
            " (SELECT count(*) FROM pg_policies WHERE tablename = %(var)s"
            "   AND policyname = %(pol)s) AS pol",
            {"ct": [c[0] for c in _EXPECTED_COLUMNS], "dim": dim,
             "cc": [c[1] for c in _EXPECTED_COLUMNS],
             "cons": list(_EXPECTED_CONSTRAINTS), "var": _VARIANT_TABLE,
             "vn": [v[0] for v in _EXPECTED_VOCABULARY], "pol": _VARIANT_POLICY,
             "vt": [v[1] for v in _EXPECTED_VOCABULARY]})
        row = cur.fetchone()
    return (row["cols"] == len(_EXPECTED_COLUMNS)
            and row["cons"] == len(_EXPECTED_CONSTRAINTS)
            and row["vocab"] == len(_EXPECTED_VOCABULARY)
            and row["dims"] == 1 and row["rls"] == 1 and row["pol"] == 1)


def apply_postgres(conn: Any) -> None:
    """Apply the ``kb-harness-hardening`` schema. Idempotent — safe on every boot."""
    if not _kb_base_present(conn):
        logger.warning("kb_harness_hardening: kb_faq/kb_message/kb_category missing "
                       "(pgvector unavailable) — skipped")
        return
    if schema_complete(conn):
        return
    dim = _embedding_dim()
    with conn.cursor() as cur:
        # Order: the variant table, then its RLS (a policy may only be created once
        # its table exists), then the two column sets.
        for ddl in (*_faq_variant_ddl(dim), *_faq_variant_rls_ddl(),
                    *_faq_dup_ddl(), *_message_ddl()):
            cur.execute(ddl)
    conn.commit()


__all__ = ["HARDENING_TURN_OUTCOMES", "HARDENING_VERDICTS", "INFRA_ERROR",
           "VARIANT_SOURCES", "apply_postgres", "schema_complete"]
