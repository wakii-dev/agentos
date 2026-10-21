"""The v2 KB source shape at ``origin/ci`` @ ``a51e47ba`` — on top of ``source_schema``.

``source_schema.MINIMAL_DDL`` was introspected at the import commit ``54d9eed``. v2
then grew the KB by migration (diff report §a): six column sets, the vectors the
plan now carries, and twelve tables. This module adds exactly that growth, the way v2
itself did — ``ALTER TABLE … ADD COLUMN`` plus ``CREATE TABLE`` — so the fixture is
the shape the ETL meets on a real v2 database, including the GENERATED columns the
plan must explicitly declare as dropped (R-25).

Fixture only: GENERATED columns are plain columns here (only their presence matters
to the coverage check) and vectors are ``vector(768)`` like both real schemas. The
tables the plan does not migrate (``NOT_MIGRATED``) carry an abbreviated column list:
the ETL only counts their rows.
"""
from __future__ import annotations

KB_V2_DDL: tuple[str, ...] = (
    "CREATE EXTENSION IF NOT EXISTS vector",
    # ── GENERATED in v2 too; present so coverage must declare them ──────────
    "ALTER TABLE workflows ADD COLUMN IF NOT EXISTS input_count INT",
    "ALTER TABLE workflows ADD COLUMN IF NOT EXISTS step_count INT",
    "ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS tsv TSVECTOR",
    "ALTER TABLE kb_entity ADD COLUMN IF NOT EXISTS name_folded TEXT",
    "ALTER TABLE kb_intent_example ADD COLUMN IF NOT EXISTS text_folded TEXT",
    # ── vectors (R-28) ───────────────────────────────────────────────────────
    "ALTER TABLE kb_chunk ADD COLUMN IF NOT EXISTS embedding vector(768)",
    "ALTER TABLE kb_faq ADD COLUMN IF NOT EXISTS embedding vector(768)",
    "ALTER TABLE kb_intent_example ADD COLUMN IF NOT EXISTS embedding vector(768)",
    "ALTER TABLE kb_intent_example ADD COLUMN IF NOT EXISTS embedding_folded vector(768)",
    # ── Δ columns on shared tables (diff report §a) ──────────────────────────
    """
    ALTER TABLE kb_document
        ADD COLUMN IF NOT EXISTS provenance TEXT,
        ADD COLUMN IF NOT EXISTS allow_download BOOLEAN NOT NULL DEFAULT true,
        ADD COLUMN IF NOT EXISTS external_url TEXT,
        ADD COLUMN IF NOT EXISTS category_id BIGINT,
        ADD COLUMN IF NOT EXISTS quality_flags JSONB NOT NULL DEFAULT '[]'::jsonb,
        ADD COLUMN IF NOT EXISTS broken_space_ratio REAL
    """,
    """
    ALTER TABLE kb_faq
        ADD COLUMN IF NOT EXISTS review_note TEXT,
        ADD COLUMN IF NOT EXISTS approval_stage_id BIGINT,
        ADD COLUMN IF NOT EXISTS section_ord INTEGER,
        ADD COLUMN IF NOT EXISTS source_unanswered_id BIGINT,
        ADD COLUMN IF NOT EXISTS near_dup_of BIGINT,
        ADD COLUMN IF NOT EXISTS near_dup_score REAL,
        ADD COLUMN IF NOT EXISTS needs_dup_review BOOLEAN NOT NULL DEFAULT false
    """,
    # ── v2-only tables that migrate ──────────────────────────────────────────
    """
    CREATE TABLE IF NOT EXISTS kb_category (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT, slug TEXT NOT NULL, label TEXT NOT NULL,
        ord INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        owner_contact TEXT, owner_department_slug TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_approval_stage (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT, stage_key TEXT NOT NULL,
        label TEXT NOT NULL, role TEXT NOT NULL, can_edit BOOLEAN NOT NULL DEFAULT false,
        ord INTEGER NOT NULL, granularity TEXT NOT NULL DEFAULT 'per_question',
        status TEXT NOT NULL DEFAULT 'active',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        category_id BIGINT, sod_mode TEXT NOT NULL DEFAULT 'off'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_unanswered (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL,
        question_redacted TEXT NOT NULL, reason TEXT NOT NULL, stopped_at_tier TEXT,
        top_score REAL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        resolved_at TIMESTAMPTZ, category_id BIGINT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_category_suggestion (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, document_id BIGINT,
        suggested_slug TEXT NOT NULL, chosen_slug TEXT, verdict TEXT NOT NULL,
        actor TEXT NOT NULL, model TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_faq_variant (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, faq_id BIGINT NOT NULL,
        text TEXT NOT NULL, source TEXT NOT NULL, embedding vector(768),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_shorthand (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT, term TEXT NOT NULL,
        expansion TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'abbreviation',
        status TEXT NOT NULL DEFAULT 'active', source TEXT NOT NULL DEFAULT 'admin',
        note TEXT NOT NULL DEFAULT '', created_by TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        source_document_id BIGINT, group_id BIGINT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_table (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, section_id BIGINT,
        table_key TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', measure TEXT, unit TEXT,
        axes JSONB NOT NULL DEFAULT '[]'::jsonb, row_count INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'candidate', quarantine_reason TEXT,
        source_hash TEXT NOT NULL DEFAULT '',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_table_row (
        id BIGSERIAL PRIMARY KEY, table_id BIGINT NOT NULL, tenant_id TEXT NOT NULL,
        keys JSONB NOT NULL, keys_folded JSONB NOT NULL, value_text TEXT NOT NULL,
        value_num NUMERIC, evidence_span TEXT NOT NULL DEFAULT '',
        row_ord INTEGER NOT NULL DEFAULT 0
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_gate_log (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, subject_kind TEXT NOT NULL,
        subject_id BIGINT, document_id BIGINT, section_path TEXT NOT NULL DEFAULT '',
        decision TEXT NOT NULL, reason_code TEXT NOT NULL DEFAULT '',
        detail TEXT NOT NULL DEFAULT '', gate_version TEXT NOT NULL DEFAULT '',
        actor TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        approval_stage_id BIGINT, actor_role TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_conversation (
        id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, user_sub TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '', scope_id BIGINT,
        status TEXT NOT NULL DEFAULT 'active',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_message (
        id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, tenant_id TEXT NOT NULL,
        role TEXT NOT NULL, content TEXT NOT NULL,
        citations JSONB NOT NULL DEFAULT '[]'::jsonb, verdict TEXT, tier TEXT,
        intent TEXT, feedback SMALLINT, feedback_note TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), scope_id BIGINT,
        standalone_question TEXT, clarify_options JSONB, feedback_reason TEXT,
        outcome TEXT, outcome_reason TEXT, next_step JSONB, category_id BIGINT,
        department_codes TEXT[]
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS kb_citation (
        id BIGSERIAL PRIMARY KEY, run_id TEXT NOT NULL, chunk_id BIGINT NOT NULL,
        score REAL NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS guard_policy (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT, surface TEXT NOT NULL,
        version INTEGER NOT NULL DEFAULT 1, categories JSONB NOT NULL DEFAULT '[]'::jsonb,
        allow_examples JSONB NOT NULL DEFAULT '[]'::jsonb,
        fail_closed BOOLEAN NOT NULL DEFAULT true, support_contact TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active', updated_by TEXT NOT NULL DEFAULT 'seed',
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS guard_event (
        id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, surface TEXT NOT NULL,
        direction TEXT NOT NULL, category TEXT NOT NULL DEFAULT '', action TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'model', text_redacted TEXT NOT NULL DEFAULT '',
        model TEXT NOT NULL DEFAULT '', latency_ms INTEGER, turn_id TEXT,
        policy_version INTEGER NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'active',
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    # ── v2 tables the plan does NOT migrate (NOT_MIGRATED; abbreviated) ───────
    "CREATE TABLE IF NOT EXISTS kb_ingest_job (id TEXT PRIMARY KEY, tenant_id TEXT)",
    "CREATE TABLE IF NOT EXISTS kb_source (id BIGSERIAL PRIMARY KEY, tenant_id TEXT)",
    "CREATE TABLE IF NOT EXISTS kb_sync_run (id BIGSERIAL PRIMARY KEY, source_id BIGINT)",
    "CREATE TABLE IF NOT EXISTS kb_sync_state (source_id BIGINT, external_id TEXT)",
    "CREATE TABLE IF NOT EXISTS kb_schema_state (singleton BOOLEAN PRIMARY KEY)",
)

__all__ = ["KB_V2_DDL"]
