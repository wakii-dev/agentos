"""Fourth statement-list module of the KB policy schema — multisource ingest (v6).

Split out of :mod:`knowledge_policy_kb` for the 500-LOC code-health budget;
``knowledge_policy_kb.apply_postgres`` stays the single entry point.

What v6 adds, and why each piece exists (spec T-15/T-16, R-19, ADR-0055 §1/§2):

* **``kb_source`` sync bookkeeping** — ``sync_cursor`` (the opaque cursor /
  ``updated_since`` watermark a declarative connector resumes from) and
  ``last_synced_at``. The watermark MUST live on the source, not on
  ``kb_sync_state``: that table is keyed per external record, so it can answer
  "did THIS record change?" but not "where do I resume the listing?".
* **``kb_sync_run``** — one row per sync attempt with the report ADR-0055 §2
  requires ("mỗi lần sync có báo cáo"): counts (new / updated / unchanged /
  archived / failed), the cursor window it covered, and the per-record errors.
  This is the sync counterpart of ``kb_gate_log``: an automatic pipeline with no
  human in the loop needs a journal, otherwise a source that silently stopped
  returning records is indistinguishable from a source with no changes.
* **``kb_sync_state.external_updated_at``** — the record's own modification
  timestamp as reported by the source. The CHEAP change check (before spending a
  download) compares ``external_version``/``external_updated_at``; the
  AUTHORITATIVE one is ``content_hash`` after the bytes are in hand.
* **``kb_document.sync_run_id``** — lineage: which sync run produced this version
  (nguồn → văn bản → mục → chunk → FAQ/dữ kiện).

Every statement is idempotent (``IF NOT EXISTS`` / catalog-guarded ``DO`` block).
Nothing here runs on its own.
"""
from __future__ import annotations

from .knowledge_policy_kb import _check, _in

#: ``kb_sync_run.status`` vocabulary. ``partial`` = the run finished but at least
#: one record failed — distinct from ``failed`` (the run itself could not list the
#: source at all), because the two need different operator responses.
SYNC_RUN_STATUSES = ("running", "ok", "partial", "failed")

#: ``kb_sync_run.trigger`` vocabulary. ``webhook`` is reserved for the push path
#: ADR-0055 §1 leaves optional; nothing writes it yet (see TD on scheduling).
SYNC_TRIGGERS = ("manual", "schedule", "webhook")

#: Per-record outcomes counted in ``kb_sync_run.counts``. ONE definition shared by
#: the DDL comment, the runner and the UI so the report keys cannot drift.
SYNC_OUTCOMES = ("new", "updated", "unchanged", "archived", "failed")

#: Tables added by v6 that carry a direct ``tenant_id`` → one uniform RLS policy.
#: Consumed by ``knowledge_policy_kb_tables.RLS_TABLES``.
SOURCE_RLS_TABLES = ("kb_sync_run",)


def _source_ddl() -> list[str]:
    return [
        # Resume watermark for incremental listing (ADR-0055 §2).
        "ALTER TABLE kb_source ADD COLUMN IF NOT EXISTS sync_cursor TEXT",
        "ALTER TABLE kb_source ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ",
        # Which collection ingested documents land in (a source feeds ONE collection
        # so an operator can retire a source's content as a unit).
        "ALTER TABLE kb_source ADD COLUMN IF NOT EXISTS collection_name TEXT NOT NULL DEFAULT 'policy'",
        "ALTER TABLE kb_source ADD COLUMN IF NOT EXISTS created_by TEXT NOT NULL DEFAULT ''",
        "CREATE INDEX IF NOT EXISTS idx_kb_source_active "
        "ON kb_source(tenant_id, status, updated_at DESC)",
    ]


def _sync_state_ddl() -> list[str]:
    return [
        # The source's own "modified at" — the cheap pre-download change check.
        "ALTER TABLE kb_sync_state ADD COLUMN IF NOT EXISTS external_updated_at TIMESTAMPTZ",
        # Title/uri kept for the report + for an archived record whose document row
        # is the only place the human-readable name would otherwise survive.
        "ALTER TABLE kb_sync_state ADD COLUMN IF NOT EXISTS external_title TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE kb_sync_state ADD COLUMN IF NOT EXISTS last_error TEXT",
        "CREATE INDEX IF NOT EXISTS idx_kb_sync_state_live "
        "ON kb_sync_state(source_id, last_seen_at DESC) WHERE deleted_at IS NULL",
    ]


def _sync_run_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_sync_run (
            id           BIGSERIAL PRIMARY KEY,
            source_id    BIGINT NOT NULL REFERENCES kb_source(id),
            tenant_id    TEXT NOT NULL,
            status       TEXT NOT NULL DEFAULT 'running'
                         CHECK (status IN ({_in(SYNC_RUN_STATUSES)})),
            trigger      TEXT NOT NULL DEFAULT 'manual'
                         CHECK (trigger IN ({_in(SYNC_TRIGGERS)})),
            workflow_id  TEXT NOT NULL DEFAULT '',
            since_cursor TEXT,
            next_cursor  TEXT,
            counts       JSONB NOT NULL DEFAULT '{{}}',
            errors       JSONB NOT NULL DEFAULT '[]',
            error_code   TEXT,
            started_by   TEXT NOT NULL DEFAULT '',
            started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            finished_at  TIMESTAMPTZ
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_kb_sync_run_recent "
        "ON kb_sync_run(tenant_id, source_id, started_at DESC)",
        # At most ONE run in flight per source: a second "sync now" while the first
        # is still paging would double-ingest every changed record and race on the
        # cursor. Enforced in the SCHEMA (a partial unique index) rather than only in
        # the route, so a retried workflow or a second API replica cannot slip past.
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_sync_run_inflight "
        "ON kb_sync_run(source_id) WHERE status = 'running'",
        _check("kb_sync_run", "kb_sync_run_finished_chk",
               "finished_at IS NULL OR finished_at >= started_at"),
    ]


def _document_lineage_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_document ADD COLUMN IF NOT EXISTS sync_run_id BIGINT",
        "CREATE INDEX IF NOT EXISTS idx_kb_document_source "
        "ON kb_document(source_id, external_id) WHERE source_id IS NOT NULL",
    ]


def sources_ddl() -> list[str]:
    """All v6 statements, in dependency order (columns before indexes on them)."""
    return [
        *_source_ddl(), *_sync_state_ddl(), *_sync_run_ddl(), *_document_lineage_ddl(),
    ]


__all__ = [
    "SOURCE_RLS_TABLES", "SYNC_OUTCOMES", "SYNC_RUN_STATUSES", "SYNC_TRIGGERS",
    "sources_ddl",
]
