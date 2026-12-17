"""``work_intake*`` — "Đăng ký Oshin số" (spec work-intake T-2, R-2, R-3, R-4, R-7, R-8).

Three tenant tables, one platform-wide sequence (same shape as ``platform_feedback``):

* ``work_intake`` — one ticket of the ONE FRT-wide register. ``tenant_id`` is the
  submitter's tenant (the one source); ``code`` ``OS-0001…`` comes from
  ``work_intake_code_seq`` and is set at submit, so an abandoned draft burns no code
  (``NULL`` before). ``story`` / ``askback`` are the REDACTED structured story and the
  ask-back questions + answers; ``six_ro_overrides`` holds ONLY the Phiếu 6 RÕ fields a
  person edited by hand (the form itself is a projection, ``work_intake/six_ro.py``).
  ``teacher_sub`` / ``pic_sub`` are set only by the team (PATCH) and widen the read rule
  (``work_intake/store.py::_load``). ``embedding`` (pgvector, HNSW) is the ticket side of
  the duplicate check; ``revision`` is the optimistic-concurrency counter.
* ``work_intake_events`` — the timeline (created / status_changed / reply /
  duplicate_checked / duplicate_ack / lane_set / teach_linked / live_linked / updated).
* ``work_intake_attachments`` — a stored object per step (``step_key``; ``NULL`` = the
  whole ticket) and role (input / result / other), with the input link as typed
  (never fetched); soft-delete via ``status`` (``expired`` = the retention sweep).

Every CHECK is rendered from ``_status_vocab`` (one vocabulary; the runtime package
``work_intake`` reads the same tuples). RLS is declarative (``_tenant_rls``, TD-0437):
isolation rests on the store's read rule. Idempotent (``IF NOT EXISTS`` + catalog-guarded
policies). Wired in ``migrations/__init__._apply_all`` right after the intent gateway,
because the HNSW index needs the pgvector extension the knowledge layer / intent gateway
create first.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._status_vocab import constraint_name as _name
from ._tenant_rls import tenant_rls_statements
from .intent_gateway import _embedding_dim

TABLES = ("work_intake", "work_intake_events", "work_intake_attachments")

#: HNSW build parameters of the ticket embedding (spec §Design "Data model").
_HNSW = "WITH (m = 16, ef_construction = 64)"


def statements(dim: int) -> tuple[str, ...]:
    """Every DDL statement, in dependency order. ``dim`` = the embedding dimension
    (the same ``get_embedding_dim()`` the intent corpus uses — cosine across the two
    corpora is only meaningful in one space)."""
    if int(dim) <= 0:
        raise ValueError(f"embedding dim must be positive, got {dim!r}")
    return (
        "CREATE SEQUENCE IF NOT EXISTS work_intake_code_seq",
        f"""
        CREATE TABLE IF NOT EXISTS work_intake (
            intake_id         TEXT PRIMARY KEY,                    -- 'wi_' + 16 hex
            code              TEXT NULL UNIQUE,                    -- 'OS-' + seq, at submit
            tenant_id         TEXT NOT NULL,
            submitter_sub     TEXT NOT NULL,
            workplace_mode    TEXT NOT NULL {_chk('work_intake', 'workplace_mode')},
            workplace_chain   TEXT NULL,
            title             TEXT NOT NULL,
            status            TEXT NOT NULL DEFAULT 'draft' {_chk('work_intake', 'status')},
            lane              TEXT NULL {_chk('work_intake', 'lane')},
            story             JSONB NOT NULL DEFAULT '{{}}',
            askback           JSONB NOT NULL DEFAULT '{{}}',
            six_ro_overrides  JSONB NOT NULL DEFAULT '{{}}',
            embedding         vector({int(dim)}) NULL,
            embedding_hash    TEXT NULL,
            duplicate_check   JSONB NULL,
            duplicate_ack     JSONB NULL,
            duplicate_of      TEXT NULL,
            assignee_sub      TEXT NULL,
            teacher_sub       TEXT NULL,
            pic_sub           TEXT NULL,
            teach_session_id  TEXT NULL,
            workflow_id       TEXT NULL,
            revision          INT NOT NULL DEFAULT 1,
            submitted_at      TIMESTAMPTZ NULL,
            created_at        TIMESTAMPTZ NOT NULL,
            updated_at        TIMESTAMPTZ NOT NULL
        )
        """,
        # "Việc của tôi" (submitter view, keyset over updated_at, intake_id).
        "CREATE INDEX IF NOT EXISTS idx_work_intake_submitter "
        "ON work_intake (tenant_id, submitter_sub, updated_at DESC, intake_id DESC)",
        # Management queue (all tenants, filtered by status, newest submit first).
        "CREATE INDEX IF NOT EXISTS idx_work_intake_status "
        "ON work_intake (status, submitted_at DESC, intake_id DESC)",
        # Duplicate check, source B (other tickets by cosine).
        "CREATE INDEX IF NOT EXISTS idx_work_intake_embedding "
        f"ON work_intake USING hnsw (embedding vector_cosine_ops) {_HNSW}",
        f"""
        CREATE TABLE IF NOT EXISTS work_intake_events (
            event_id     TEXT PRIMARY KEY,                         -- 'wie_' + 16 hex
            intake_id    TEXT NOT NULL REFERENCES work_intake (intake_id),
            tenant_id    TEXT NOT NULL,
            actor_sub    TEXT NOT NULL,
            actor_kind   TEXT NOT NULL {_chk('work_intake_events', 'actor_kind')},
            kind         TEXT NOT NULL {_chk('work_intake_events', 'kind')},
            from_status  TEXT NULL,
            to_status    TEXT NULL,
            body         TEXT NULL,
            payload      JSONB NOT NULL DEFAULT '{{}}',
            created_at   TIMESTAMPTZ NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_work_intake_events_intake "
        "ON work_intake_events (intake_id, created_at)",
        f"""
        CREATE TABLE IF NOT EXISTS work_intake_attachments (
            attachment_id TEXT PRIMARY KEY,                        -- 'wia_' + 16 hex
            intake_id     TEXT NOT NULL REFERENCES work_intake (intake_id),
            event_id      TEXT NULL REFERENCES work_intake_events (event_id),
            tenant_id     TEXT NOT NULL,
            step_key      TEXT NULL,
            role          TEXT NOT NULL {_chk('work_intake_attachments', 'role')},
            object_key    TEXT NOT NULL,
            file_name     TEXT NOT NULL,
            content_type  TEXT NOT NULL,
            size_bytes    BIGINT NOT NULL,
            sha256        TEXT NOT NULL,
            source_link   TEXT NULL,
            status        TEXT NOT NULL DEFAULT 'active'
                          {_chk('work_intake_attachments', 'status')},
            created_at    TIMESTAMPTZ NOT NULL,
            CONSTRAINT chk_work_intake_attachments_size CHECK (size_bytes >= 0)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_work_intake_attachments_intake "
        "ON work_intake_attachments (intake_id, created_at)",
        # Retention sweep: ``status = 'active'`` keyset over (created_at, attachment_id).
        "CREATE INDEX IF NOT EXISTS idx_work_intake_attachments_status_created "
        "ON work_intake_attachments (status, created_at, attachment_id)",
        *(stmt for table in TABLES for stmt in tenant_rls_statements(table)),
        # workplace_mode ⊕ vaccine, lab: a FRESH database gets the wide CHECK inline above;
        # this DROP/ADD converges a database created before (the edge_jobs_teach_kinds
        # pattern, rendered from the vocabulary). The set only GROWS, so the ADD cannot
        # fail on existing rows.
        "ALTER TABLE work_intake DROP CONSTRAINT IF EXISTS "
        f"{_name('work_intake', 'workplace_mode')}",
        f"ALTER TABLE work_intake ADD {_chk('work_intake', 'workplace_mode')}",
        # workplace_chain: the tenant slug of the chain the work is for (NULL = the row's
        # own tenant_id, every row before #3322). Valid pairs: work_intake.TENANT_WORKPLACE_OPTIONS.
        "ALTER TABLE work_intake ADD COLUMN IF NOT EXISTS workplace_chain TEXT NULL",
        # D44 (#3358): every domain of the submitter, frozen at create (as platform_feedback
        # ``reporter_domains``); a lead reads the tickets it meets. Old rows = '{}' = only
        # ``view_all`` sees them. No index (small table; add one when measured slow).
        "ALTER TABLE work_intake "
        "ADD COLUMN IF NOT EXISTS submitter_domains TEXT[] NOT NULL DEFAULT '{}'",
    )


def apply_postgres(conn) -> None:
    """Apply the sequence, the three tables, their indexes and tenant policies.

    Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in statements(_embedding_dim()):
            cur.execute(statement)
    conn.commit()


__all__ = ["TABLES", "apply_postgres", "statements"]
