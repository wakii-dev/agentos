"""Table + RLS + version-stamp DDL for the KB policy-chatbot schema.

Split out of :mod:`services.runtime.migrations.knowledge_policy_kb` purely for the
500-LOC code-health budget — ``knowledge_policy_kb`` stays the single entry point
(``apply_postgres`` / ``schema_complete``) and this module holds the statement
lists it executes. Nothing here runs on its own.

Contract notes that outlive the split:

* every statement is idempotent (``IF NOT EXISTS`` / catalog-guarded ``DO`` block),
  so ``apply_postgres`` can run on every boot;
* :data:`RLS_TABLES` is the set of tables carrying a direct ``tenant_id`` column
  and therefore one uniform RLS policy. ``kb_scope`` is handled separately
  (``tenant_id IS NULL`` = FRT-wide) and ``kb_schema_state`` deliberately has NO
  policy: it is schema metadata, identical for every tenant.
"""
from __future__ import annotations

from .knowledge_policy_kb import (
    DERIVED_STATUSES,
    INGEST_JOB_STATUSES,
    SCHEMA_VERSION,
    VERDICTS,
    _check,
    _in,
)
from .knowledge_policy_kb_derived import DERIVED_RLS_TABLES as _DERIVED_RLS_TABLES
from .knowledge_policy_kb_sources import SOURCE_RLS_TABLES as _SOURCE_RLS_TABLES

_HNSW = "WITH (m = 16, ef_construction = 64)"


def _tables_ddl(dim: int) -> list[str]:
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_document_audience (
            document_id BIGINT NOT NULL REFERENCES kb_document(id),
            tenant_id   TEXT NOT NULL,
            kind        TEXT NOT NULL CHECK (kind IN ('all', 'group', 'role')),
            value       TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (document_id, kind, value)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_scope (
            id                      BIGSERIAL PRIMARY KEY,
            tenant_id               TEXT,
            business_unit           TEXT,
            label                   TEXT NOT NULL,
            aliases                 TEXT[] NOT NULL DEFAULT '{}',
            source_department_codes TEXT[] NOT NULL DEFAULT '{}',
            status                  TEXT NOT NULL DEFAULT 'active'
                                    CHECK (status IN ('active', 'archived')),
            created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CHECK (business_unit IS NULL OR tenant_id IS NOT NULL)
        )
        """,
        # One row per (tenant, BU) incl. the NULL "whole tenant" / "whole FRT" rows.
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_scope_tenant_bu
        ON kb_scope (coalesce(tenant_id, ''), coalesce(business_unit, ''))
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_applicability (
            subject_kind TEXT NOT NULL CHECK (subject_kind IN ('document', 'faq', 'fact')),
            subject_id   BIGINT NOT NULL,
            scope_id     BIGINT NOT NULL REFERENCES kb_scope(id),
            tenant_id    TEXT NOT NULL,
            PRIMARY KEY (subject_kind, subject_id, scope_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_applicability_scope ON kb_applicability(scope_id, subject_kind)",
        """
        CREATE TABLE IF NOT EXISTS kb_source (
            id             BIGSERIAL PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            name           TEXT NOT NULL,
            kind           TEXT NOT NULL CHECK (kind IN ('upload', 'url', 'connector')),
            config         JSONB NOT NULL DEFAULT '{}',
            credential_ref TEXT,
            schedule       TEXT,
            status         TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active', 'paused', 'archived')),
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, name)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_sync_state (
            source_id        BIGINT NOT NULL REFERENCES kb_source(id),
            tenant_id        TEXT NOT NULL,
            external_id      TEXT NOT NULL,
            external_version TEXT,
            content_hash     TEXT,
            document_id      BIGINT REFERENCES kb_document(id),
            last_seen_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            deleted_at       TIMESTAMPTZ,
            PRIMARY KEY (source_id, external_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_section (
            id           BIGSERIAL PRIMARY KEY,
            document_id  BIGINT NOT NULL REFERENCES kb_document(id),
            tenant_id    TEXT NOT NULL,
            section_path TEXT NOT NULL DEFAULT '',
            content_hash TEXT NOT NULL,
            ord          INTEGER NOT NULL DEFAULT 0,
            UNIQUE (document_id, ord)
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS kb_faq (
            id             BIGSERIAL PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            question       TEXT NOT NULL,
            answer         TEXT NOT NULL,
            answer_spans   JSONB NOT NULL DEFAULT '[]',
            source_document_id BIGINT REFERENCES kb_document(id),
            section_id     BIGINT REFERENCES kb_section(id),
            section_path   TEXT NOT NULL DEFAULT '',
            origin         TEXT NOT NULL DEFAULT 'generated' CHECK (origin IN ('generated', 'manual')),
            status         TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ({_in(DERIVED_STATUSES)})),
            effective_from DATE,
            effective_to   DATE,
            published_by   TEXT,
            published_at   TIMESTAMPTZ,
            reject_reason  TEXT,
            embedding      vector({dim}),
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_faq_status ON kb_faq(tenant_id, status)",
        f"CREATE INDEX IF NOT EXISTS idx_kb_faq_embedding ON kb_faq USING hnsw (embedding vector_cosine_ops) {_HNSW}",
        f"""
        CREATE TABLE IF NOT EXISTS kb_intent_example (
            id         BIGSERIAL PRIMARY KEY,
            tenant_id  TEXT NOT NULL,
            intent     TEXT NOT NULL,
            text       TEXT NOT NULL,
            origin     TEXT NOT NULL DEFAULT 'seed' CHECK (origin IN ('seed', 'generated')),
            embedding  vector({dim}),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, intent, text)
        )
        """,
        f"CREATE INDEX IF NOT EXISTS idx_kb_intent_embedding ON kb_intent_example USING hnsw (embedding vector_cosine_ops) {_HNSW}",
        f"""
        CREATE TABLE IF NOT EXISTS kb_fact (
            id            BIGSERIAL PRIMARY KEY,
            tenant_id     TEXT NOT NULL,
            attribute     TEXT NOT NULL,
            value         TEXT NOT NULL,
            unit          TEXT,
            value_type    TEXT NOT NULL CHECK (value_type IN ('number', 'date', 'duration', 'money', 'text')),
            section_id    BIGINT REFERENCES kb_section(id),
            evidence_span TEXT NOT NULL,
            status        TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ({_in(DERIVED_STATUSES)})),
            published_by  TEXT,
            published_at  TIMESTAMPTZ,
            reject_reason TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_fact_attr ON kb_fact(tenant_id, attribute, status)",
        """
        CREATE TABLE IF NOT EXISTS kb_conflict (
            id          BIGSERIAL PRIMARY KEY,
            tenant_id   TEXT NOT NULL,
            scope_id    BIGINT REFERENCES kb_scope(id),
            attribute   TEXT NOT NULL,
            subject_a   TEXT NOT NULL,
            subject_b   TEXT NOT NULL,
            status      TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved')),
            resolved_by TEXT,
            resolved_at TIMESTAMPTZ,
            created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (tenant_id, attribute, subject_a, subject_b)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS kb_conversation (
            id         TEXT PRIMARY KEY,
            tenant_id  TEXT NOT NULL,
            user_sub   TEXT NOT NULL,
            title      TEXT NOT NULL DEFAULT '',
            scope_id   BIGINT REFERENCES kb_scope(id),
            status     TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_conversation_user ON kb_conversation(tenant_id, user_sub, updated_at DESC)",
        f"""
        CREATE TABLE IF NOT EXISTS kb_message (
            id              TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES kb_conversation(id),
            tenant_id       TEXT NOT NULL,
            role            TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content         TEXT NOT NULL,
            citations       JSONB NOT NULL DEFAULT '[]',
            verdict         TEXT CHECK (verdict IS NULL OR verdict IN ({_in(VERDICTS)})),
            tier            TEXT,
            intent          TEXT,
            feedback        SMALLINT CHECK (feedback IS NULL OR feedback IN (-1, 1)),
            feedback_note   TEXT,
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_message_conv ON kb_message(conversation_id, created_at)",
        # Applicability the ANSWER was given for. The conversation also carries a
        # scope_id (the user's standing choice), but it changes over time, so a
        # reopened transcript must not relabel old answers with the current one.
        "ALTER TABLE kb_message ADD COLUMN IF NOT EXISTS scope_id BIGINT REFERENCES kb_scope(id)",
        # R-29/R-31 (rev 5): standalone rewrite of a follow-up + closed clarify options.
        "ALTER TABLE kb_message ADD COLUMN IF NOT EXISTS standalone_question TEXT",
        "ALTER TABLE kb_message ADD COLUMN IF NOT EXISTS clarify_options JSONB",
        """
        CREATE TABLE IF NOT EXISTS kb_unanswered (
            id                BIGSERIAL PRIMARY KEY,
            tenant_id         TEXT NOT NULL,
            question_redacted TEXT NOT NULL,
            reason            TEXT NOT NULL,
            stopped_at_tier   TEXT,
            top_score         REAL,
            created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            resolved_at       TIMESTAMPTZ
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_unanswered_open ON kb_unanswered(tenant_id, created_at DESC) WHERE resolved_at IS NULL",
        # Upload → ingest handoff (spec T-6). The API cannot return a document id
        # at upload time because ``kb_document`` is created INSIDE the Temporal
        # activity, so it returns this job id (= the Temporal workflow id) and the
        # row binds it to the MinIO object key it dispatched. GET /kb/jobs/{id}
        # then reads the authoritative state from ``kb_document`` via that key;
        # this row only has to answer "which upload was that, and whose tenant".
        """
        CREATE TABLE IF NOT EXISTS kb_ingest_job (
            id              TEXT PRIMARY KEY,
            tenant_id       TEXT NOT NULL,
            object_key      TEXT NOT NULL,
            filename        TEXT NOT NULL DEFAULT '',
            title           TEXT NOT NULL DEFAULT '',
            collection_name TEXT NOT NULL DEFAULT '',
            status          TEXT NOT NULL DEFAULT 'processing',
            error_code      TEXT,
            document_id     BIGINT,
            created_by      TEXT NOT NULL DEFAULT '',
            created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_ingest_job_tenant ON kb_ingest_job(tenant_id, created_at DESC)",
        # The activity writes the terminal outcome (incl. 'duplicate' + the existing
        # document id). Earlier dev DBs carried an inline 3-value CHECK — replace it.
        "ALTER TABLE kb_ingest_job ADD COLUMN IF NOT EXISTS document_id BIGINT",
        "ALTER TABLE kb_ingest_job DROP CONSTRAINT IF EXISTS kb_ingest_job_status_check",
        _check("kb_ingest_job", "kb_ingest_job_status_chk",
               f"status IN ({_in(INGEST_JOB_STATUSES)})"),
        # Schema version stamp (see SCHEMA_VERSION). Single row, no tenant_id → no
        # RLS: it is schema metadata, identical for every tenant.
        """
        CREATE TABLE IF NOT EXISTS kb_schema_state (
            singleton  BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
            version    INTEGER NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
    ]


def _stamp_ddl() -> str:
    """Record :data:`SCHEMA_VERSION`, never downgrading an existing stamp.

    ``GREATEST`` matters on a rollback: older code re-running its own (smaller)
    version must not claim the DB back down to its shape, because the newer DDL
    is a superset and is still present.
    """
    return f"""
    INSERT INTO kb_schema_state (singleton, version) VALUES (TRUE, {SCHEMA_VERSION})
    ON CONFLICT (singleton) DO UPDATE
        SET version = GREATEST(kb_schema_state.version, EXCLUDED.version),
            applied_at = NOW()
    """


# Tables with a direct tenant_id column → one uniform RLS policy each.
# v5 additions (kb_faq_revision / kb_faq_feedback / kb_gate_log) come from
# ``knowledge_policy_kb_derived`` and v6 (kb_sync_run) from
# ``knowledge_policy_kb_sources`` so each statement list stays side by side with
# the DDL that creates them.
RLS_TABLES = (
    "kb_document_audience", "kb_applicability", "kb_source", "kb_sync_state",
    "kb_section", "kb_faq", "kb_intent_example", "kb_fact", "kb_conflict",
    "kb_conversation", "kb_message", "kb_unanswered", "kb_ingest_job",
    *_DERIVED_RLS_TABLES,
    *_SOURCE_RLS_TABLES,
)


def _rls_ddl() -> list[str]:
    ddl: list[str] = []
    for table in RLS_TABLES:
        ddl += [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """]
    # kb_scope: NULL tenant = FRT-wide scope, readable by every tenant.
    ddl += ["ALTER TABLE kb_scope ENABLE ROW LEVEL SECURITY", """
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_policies
                       WHERE tablename = 'kb_scope' AND policyname = 'kb_scope_tenant') THEN
            CREATE POLICY kb_scope_tenant ON kb_scope
                USING (tenant_id IS NULL OR tenant_id = current_setting('app.tenant', true))
                WITH CHECK (tenant_id = current_setting('app.tenant', true));
        END IF;
    END $$
    """]
    return ddl


__all__ = ["RLS_TABLES", "_rls_ddl", "_stamp_ddl", "_tables_ddl"]
