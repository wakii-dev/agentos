"""KB policy-chatbot schema (spec ``docs/specs/kb-policy-chatbot.html`` T-1).

Extends the WS 2.4 knowledge layer (``knowledge_layer.py``: kb_collection /
kb_document / kb_chunk / kb_citation) — it does NOT create a second KB. Adds:

* Document lifecycle (ADR-0047): doc_code, title, status, effective window,
  supersedes, MinIO object key, source linkage. Soft-delete via ``status``.
  ``status='ocr_review'`` + ``provenance='ocr'`` (spec ``kb-ocr-scanned-pdf`` R-7)
  hold text a vision model produced from a scan OUT of retrieval until a human
  approves it — unverified OCR must never be the basis of an answer.
* Hybrid retrieval (ADR-0047): ``kb_chunk.tsv`` generated from
  ``kb_unaccent(section_path || text)`` with the ``simple`` config + GIN index,
  so "QĐ-2026-015" / "Điều 5" match lexically and accent-less typing still hits.
* Two independent axes (ADR-0054): **visibility** ``kb_document_audience`` (who
  may read) and **applicability** ``kb_scope`` + ``kb_applicability`` (what the
  content is valid for: tenant x business unit). Business unit is a per-tenant
  concept (Long Châu: Nhà thuốc / Vaccine / Xét nghiệm) — deliberately NOT the
  global functional ``org_units`` catalog nor the ``domains`` vertical catalog.
* Sources + incremental sync + sections (ADR-0055).
* Derived knowledge with an automatic publish gate (ADR-0055): ``kb_faq``,
  ``kb_fact``, ``kb_conflict``; intent examples for the T0 router (ADR-0048).
* Conversations, messages (verdict incl. ``needs_scope``), unanswered backlog.

Every table carries ``tenant_id`` (denormalised on children too) so RLS is one
uniform policy; ``kb_scope`` additionally allows ``tenant_id IS NULL`` (= FRT-wide).
RLS is ENABLED, not FORCED — same posture as ``knowledge_layer.py``: the active
guarantee stays the repository-layer ``WHERE tenant_id`` filter.

Idempotent: ``IF NOT EXISTS`` everywhere; constraints/policies guarded by catalog
checks. Requires ``knowledge_layer`` (and therefore pgvector) to have run first.
``kb_document.status`` defaults to ``'ready'`` so the existing synchronous
``KnowledgeIngestor.ingest`` keeps producing retrievable rows; the async
pipeline sets ``'processing'`` explicitly.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: ``kb_document.status`` vocabulary. ``ocr_review`` (spec ``kb-ocr-scanned-pdf``
#: R-7) is the gate for text produced by OCR: it is NOT ``ready``, so the retrieval
#: predicate (``hybrid._FILTERS`` / ``kb_answer_router``: ``d.status = 'ready'``)
#: cannot turn unverified OCR text into the basis of an answer until a human with
#: ``kb.admin`` approves it.
DOC_STATUSES = ("processing", "ready", "failed", "superseded", "archived", "ocr_review")
#: The FULL vocabulary ``kb_document_status_chk`` admits — :data:`DOC_STATUSES` plus the
#: two held-back states of ``kb-quality-wave-2`` (R-8 ``incomplete`` · R-17
#: ``link_only``; neither is ``ready`` ⇒ both stay out of retrieval). This module is
#: the constraint's ONE writer (spec ``kb-v2-port`` R-26: one final writer per widened
#: CHECK); ``kb_quality_wave2.WAVE2_DOC_STATUSES`` re-exports this tuple instead of
#: re-widening the constraint a second time.
DOC_CHECK_STATUSES = (*DOC_STATUSES, "incomplete", "link_only")
#: ``kb_document.provenance`` vocabulary (NULL = the ordinary text-layer path, i.e.
#: unchanged for every pre-existing row). Code-controlled: the only writer is
#: ``knowledge/doc_ingest.py::OCR_PROVENANCE``, and the CHECK below keeps a typo
#: from silently storing an unrecognised marker on content nobody verified.
DOC_PROVENANCES = ("ocr",)
#: ``kb_gate_log.subject_kind`` vocabulary. ``document`` (R-8) joins the derived
#: ``faq``/``fact`` kinds so the OCR review decision lands in the SAME oversight
#: journal as every other gate decision — the table already carries ``document_id``.
#: NOTE: the table is CREATEd in ``knowledge_policy_kb_derived._gate_log_ddl`` with
#: an inline 2-value CHECK; :func:`_gate_subject_ddl` replaces it with this set.
GATE_SUBJECT_KINDS = ("faq", "fact", "document")
DERIVED_STATUSES = ("candidate", "published", "rejected", "retracted", "archived")
# ``needs_clarify`` (R-31) MUST be here so a FRESH DB's kb_message CHECK accepts it
# at CREATE time; aligns with ``kb_answer_store.WRITABLE_VERDICTS``. DBs migrated
# before this was added keep relying on ``ensure_verdict_vocabulary`` (which is now a
# no-op on fresh DBs). No SCHEMA_VERSION bump: CREATE TABLE IF NOT EXISTS only shapes
# fresh DBs, so existing ones are unchanged (and the bridge still covers them).
VERDICTS = ("answered", "abstained", "verify_failed", "needs_scope", "needs_clarify")
INGEST_JOB_STATUSES = ("processing", "ready", "failed", "duplicate")

#: Version stamp of the KB schema this module (TOGETHER WITH ``knowledge_layer``)
#: produces. ``schema_complete`` skips the whole KB DDL when the DB already
#: carries this version, so:
#:
#: **BUMP THIS on ANY DDL change to ``knowledge_layer.py`` OR this module** — a new
#: column, a replaced CHECK, a new index, a new policy. Forgetting the bump means
#: existing databases silently keep the old shape forever (the structural probe
#: below only enumerates a few sentinel objects and cannot see what it does not
#: know about). The stamp is the authoritative "has the latest DDL run?" answer;
#: the structural checks stay as a second signal for a manually mutated DB.
#:
#: History: 1 = initial T-1 schema · 2 = senior-review pass 1 (version stamp table)
#: · 3 = kb_message.scope_id (answer-level applicability provenance, R-17)
#: · 4 = kb_message.standalone_question + clarify_options (R-29/R-31)
#: · 5 = derived-knowledge lifecycle + in-document dates (T-17/T-20/T-21):
#:       kb_document.doc_date{,_kind,_span}, kb_faq edit/review columns,
#:       kb_faq_revision, kb_faq_feedback, kb_gate_log, kb_conflict.kind/detail
#:       (see ``knowledge_policy_kb_derived``).
#: · 6 = multisource ingest (T-15/T-16, R-19): kb_source.sync_cursor/last_synced_at/
#:       collection_name/created_by, kb_sync_state.external_updated_at/_title/
#:       last_error, kb_sync_run (sync report journal), kb_document.sync_run_id
#:       (see ``knowledge_policy_kb_sources``).
#: · 7 = OCR review gate (spec kb-ocr-scanned-pdf T-5): kb_document.provenance,
#:       DOC_STATUSES += 'ocr_review' (the status CHECK is REPLACED, not just added),
#:       kb_gate_log.subject_kind widened to GATE_SUBJECT_KINDS. In v3 (spec
#:       kb-v2-port T-2) the status CHECK is written ONCE with
#:       :data:`DOC_CHECK_STATUSES` (wave-2 states included).
SCHEMA_VERSION = 7

_HNSW = "WITH (m = 16, ef_construction = 64)"


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def _embedding_dim() -> int:
    from .knowledge_layer import _embedding_dim as kb_dim

    return kb_dim()


def _unaccent_ddl() -> list[str]:
    # unaccent() is STABLE (dictionary lookup); an IMMUTABLE wrapper pinned to the
    # public dictionary is the documented way to use it in a generated column/index.
    return [
        "CREATE EXTENSION IF NOT EXISTS unaccent",
        """
        CREATE OR REPLACE FUNCTION kb_unaccent(text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$
        """,
    ]


def _check(table: str, name: str, expr: str) -> str:
    return f"""
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = '{name}') THEN
            ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expr});
        END IF;
    END $$
    """


def _document_ddl() -> list[str]:
    cols = [
        "doc_code TEXT",
        "title TEXT NOT NULL DEFAULT ''",
        "status TEXT NOT NULL DEFAULT 'ready'",
        "effective_from DATE",
        "effective_to DATE",
        "supersedes_id BIGINT REFERENCES kb_document(id)",
        "object_key TEXT",
        "mime_type TEXT",
        "error_code TEXT",
        "owner_contact TEXT",
        "source_id BIGINT",
        "external_id TEXT",
        # v7: NULL for every row ingested through the ordinary text-layer path;
        # 'ocr' marks text a vision model produced from a scan (spec R-7).
        "provenance TEXT",
        "updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()",
    ]
    ddl = [f"ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS {c}" for c in cols]
    ddl += [
        # The status vocabulary GROWS over time (v7 added 'ocr_review') and ``_check``
        # only ADDS a MISSING constraint — it cannot widen one that already exists, so
        # an already-migrated DB would keep rejecting the new value forever. DROP the
        # old definition first, exactly like the kb_ingest_job replacement in
        # ``knowledge_policy_kb_tables``. Both statements are idempotent, and the
        # version stamp means the pair runs once per database.
        "ALTER TABLE kb_document DROP CONSTRAINT IF EXISTS kb_document_status_chk",
        _check("kb_document", "kb_document_status_chk",
               f"status IN ({_in(DOC_CHECK_STATUSES)})"),
        _check("kb_document", "kb_document_provenance_chk",
               f"provenance IS NULL OR provenance IN ({_in(DOC_PROVENANCES)})"),
        _check("kb_document", "kb_document_effective_chk",
               "effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from"),
        "CREATE INDEX IF NOT EXISTS idx_kb_document_status ON kb_document(collection_id, status)",
        "CREATE INDEX IF NOT EXISTS idx_kb_document_code ON kb_document(doc_code)",
    ]
    return ddl


def _gate_subject_ddl() -> list[str]:
    """Widen ``kb_gate_log.subject_kind`` to :data:`GATE_SUBJECT_KINDS` (v7).

    ``kb_gate_log`` is CREATEd by ``knowledge_policy_kb_derived._gate_log_ddl`` with
    an INLINE ``CHECK (subject_kind IN ('faq', 'fact'))`` — auto-named by Postgres
    (``kb_gate_log_subject_kind_check``) and unreachable for ``CREATE TABLE IF NOT
    EXISTS``. The OCR review gate (spec ``kb-ocr-scanned-pdf`` R-8) journals a
    decision whose subject IS a document, so the vocabulary is replaced here with a
    named constraint. MUST run AFTER ``derived_ddl()`` (the table may not exist yet).
    """
    return [
        "ALTER TABLE kb_gate_log DROP CONSTRAINT IF EXISTS kb_gate_log_subject_kind_check",
        _check("kb_gate_log", "kb_gate_log_subject_kind_chk",
               f"subject_kind IN ({_in(GATE_SUBJECT_KINDS)})"),
    ]


def _chunk_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS section_path TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS page_from INTEGER",
        "ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS section_id BIGINT",
        """
        ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS tsv tsvector
        GENERATED ALWAYS AS (
            to_tsvector('simple'::regconfig,
                        kb_unaccent(coalesce(section_path, '') || ' ' || coalesce(text, '')))
        ) STORED
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_chunk_tsv ON kb_chunk USING gin (tsv)",
    ]


def _kb_base_present(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.kb_chunk') IS NOT NULL AS ok")
        row = cur.fetchone()
    return bool(row["ok"] if isinstance(row, dict) else row[0])


_EXPECTED_COLUMNS = (
    ("kb_document", "external_id"), ("kb_document", "status"), ("kb_chunk", "tsv"),
    ("kb_chunk", "section_id"), ("kb_ingest_job", "document_id"),
    # v5 sentinels (derived-knowledge lifecycle + in-document dates).
    ("kb_document", "doc_date"), ("kb_faq", "needs_review"),
    # v6 sentinels (multisource ingest: source watermark + sync report journal).
    ("kb_source", "sync_cursor"), ("kb_sync_run", "counts"),
    # v7 sentinel (OCR review gate).
    ("kb_document", "provenance"),
)


def schema_complete(conn) -> bool:
    """Read-only catalog probe: is the KB schema (base layer + this migration)
    already fully in place at the configured embedding dim?

    ``migrations.apply`` runs on EVERY ``Store()`` construction (boot AND per-call
    helpers such as the ai_invocations audit). Re-issuing ``ALTER TABLE … ENABLE
    ROW LEVEL SECURITY`` / ``ADD COLUMN IF NOT EXISTS`` takes AccessExclusiveLock
    even when it changes nothing, so a live KB chat turn holding row locks made the
    audit's re-migration wait for ``lock_timeout`` (observed: 60 s stall + error).
    When this returns True the DDL is skipped entirely — no locks taken.

    Two independent signals, BOTH required:

    1. the **version stamp** (:data:`SCHEMA_VERSION` in ``kb_schema_state``) — the
       authoritative answer, so adding DDL later only needs a version bump and can
       never be skipped on an already-migrated DB just because the sentinel objects
       below happen to exist;
    2. a small **structural probe** (RLS enabled + policies + sentinel columns +
       ``kb_unaccent`` + the HNSW index + the embedding dim) — catches a DB whose
       objects were mutated out of band, and keeps the configured
       ``embedding_dim`` honoured.
    """
    from .knowledge_policy_kb_tables import RLS_TABLES

    dim = _embedding_dim()
    tables = (*RLS_TABLES, "kb_scope", "kb_collection", "kb_document", "kb_chunk")
    with conn.cursor() as cur:
        cur.execute(
            "SELECT "
            " (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            "   WHERE n.nspname = 'public' AND c.relname = ANY(%(t)s) AND c.relrowsecurity) AS rls,"
            " (SELECT count(*) FROM pg_policies WHERE tablename = ANY(%(t)s)) AS pol,"
            " (SELECT count(*) FROM information_schema.columns WHERE table_schema = 'public'"
            "   AND (table_name, column_name) IN (SELECT * FROM unnest(%(ct)s::text[], %(cc)s::text[]))) AS cols,"
            " (SELECT count(*) FROM pg_proc WHERE proname = 'kb_unaccent') AS fn,"
            " (SELECT count(*) FROM pg_indexes WHERE indexname = 'idx_kb_chunk_embedding'"
            "   AND indexdef ILIKE '%%hnsw%%') AS hnsw,"
            " (SELECT count(*) FROM pg_attribute WHERE attname = 'embedding' AND atttypmod = %(dim)s"
            "   AND attrelid IN ('kb_chunk'::regclass, 'kb_faq'::regclass,"
            "                    'kb_intent_example'::regclass)) AS dims,"
            " (SELECT coalesce(max(version), 0) FROM kb_schema_state) AS ver",
            {"t": list(tables), "dim": dim,
             "ct": [c[0] for c in _EXPECTED_COLUMNS], "cc": [c[1] for c in _EXPECTED_COLUMNS]},
        )
        row = cur.fetchone()
    get = (lambda k, i: row[k]) if isinstance(row, dict) else (lambda k, i: row[i])
    # RLS tables of THIS migration + kb_scope + the 3 base tables that carry RLS.
    rls_expected = len(RLS_TABLES) + 1 + 3
    return (get("ver", 6) >= SCHEMA_VERSION
            and get("rls", 0) >= rls_expected and get("pol", 1) >= rls_expected
            and get("cols", 2) == len(_EXPECTED_COLUMNS) and get("fn", 3) >= 1
            and get("hnsw", 4) == 1 and get("dims", 5) == 3)


def _schema_complete_safe(conn) -> bool:
    """``schema_complete`` that treats "a probed relation does not exist yet" as
    incomplete (fresh DB) instead of an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except psycopg.errors.UndefinedTable:
        conn.rollback()
        return False


def apply_postgres(conn) -> None:
    """Apply the KB policy-chatbot schema. Idempotent.

    Skips (with a warning) when the base knowledge layer is absent — that only
    happens when pgvector is unavailable, the same degrade ``knowledge_layer``
    already applies. A missing ``unaccent`` extension is NOT silently tolerated
    once the base layer exists: hybrid retrieval depends on it, so the error
    propagates (contrib ships with the Bitnami/standard Postgres images).
    """
    from .knowledge_policy_kb_derived import derived_ddl
    from .knowledge_policy_kb_sources import sources_ddl
    from .knowledge_policy_kb_tables import _rls_ddl, _stamp_ddl, _tables_ddl

    if not _kb_base_present(conn):
        logger.warning("knowledge_policy_kb: kb_chunk missing (pgvector unavailable) — skipped")
        return
    dim = _embedding_dim()
    with conn.cursor() as cur:
        # Order matters: base columns/tables → v5 columns on top of them → v6
        # source/sync tables → the v7 kb_gate_log vocabulary (the table is created
        # by ``derived_ddl``) → RLS last (a policy may only be created once its
        # table exists).
        for ddl in (*_unaccent_ddl(), *_document_ddl(), *_chunk_ddl(),
                    *_tables_ddl(dim), *derived_ddl(), *sources_ddl(),
                    *_gate_subject_ddl(), *_rls_ddl()):
            cur.execute(ddl)
        # Stamp LAST: the version may only claim "all of the above ran".
        cur.execute(_stamp_ddl())
    conn.commit()


def __getattr__(name: str):
    """Back-compat surface: ``RLS_TABLES`` moved to ``knowledge_policy_kb_tables``
    in the 500-LOC split but is still read through this module (tests, docs)."""
    if name in ("RLS_TABLES", "_rls_ddl", "_stamp_ddl", "_tables_ddl"):
        from . import knowledge_policy_kb_tables as _t

        return getattr(_t, name)
    raise AttributeError(name)


__all__ = [
    "DERIVED_STATUSES", "DOC_CHECK_STATUSES", "DOC_PROVENANCES", "DOC_STATUSES",
    "GATE_SUBJECT_KINDS",
    "INGEST_JOB_STATUSES", "SCHEMA_VERSION",
    "VERDICTS", "apply_postgres", "schema_complete",
]
