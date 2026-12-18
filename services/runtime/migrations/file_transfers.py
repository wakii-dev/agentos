"""``file_transfers`` — one row per file a person sends from a folder on their machine to an
outside system (spec ``cowork-folder-transfer`` D-9, D-10, D-11) — and the column that says
what a machine's build understands (``edge_devices.features``, D-13).

The row is the memory that makes a folder of any size resumable: a laptop that went to
sleep, a worker that restarted or a second run over the same folder all read it before they
send anything. Its unique key is the file as the person sees it (who, which workflow, which
destination, name, size, modified time), NOT the run — that is what stops a second run from
sending the same file twice.

* ``state`` — ``pending`` → ``sending`` (a link was requested; from here a lost answer can
  mean "sent") → ``uploaded`` → (``confirmed``, when the workflow asks the destination to
  take the file, D-26) → ``moved``. ``failed`` = known not to have been sent, may be
  tried again. ``uncertain`` = the machine cannot tell; re-sent only when the destination
  itself answers that it never came (D-27), else a person checks there (OQ-4).
* ``receipt`` — what the destination named the file when it gave the link (its file id, not
  a secret): a confirmation after a restart needs it.
* ``wire_id`` — the name the machine knows the file by once it was sent again (NULL =
  ``transfer_id``): the machine never sends twice under one name.
* the presigned link is NEVER stored here.
* ``name_key`` — the NFC form of ``name``: macOS may hand back the same Vietnamese name
  decomposed, and it is still the same file.

``edge_jobs.kind`` gains ``file_list`` / ``file_upload`` / ``file_move`` in
``_status_vocab``; ``edge_jobs_teach_kinds`` already re-renders that CHECK from the
vocabulary, so an existing database converges there. Idempotent; tenant RLS.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk, constraint_name
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE edge_devices ADD COLUMN IF NOT EXISTS features JSONB "
    "NOT NULL DEFAULT '[]'::jsonb",
    f"""
    CREATE TABLE IF NOT EXISTS file_transfers (
        transfer_id  TEXT PRIMARY KEY,                        -- 'ft_' + 16 hex
        tenant_id    TEXT NOT NULL,
        workflow_id  TEXT NOT NULL,
        user_sub     TEXT NOT NULL,
        destination  TEXT NOT NULL,                           -- which outside system + shelf
        name         TEXT NOT NULL,                           -- as the disk spells it
        name_key     TEXT NOT NULL,
        bytes        BIGINT NOT NULL,
        modified_at  BIGINT NOT NULL,                         -- epoch milliseconds
        state        TEXT NOT NULL DEFAULT 'pending'
                     {_chk('file_transfers', 'state')},
        attempt      INTEGER NOT NULL DEFAULT 0,
        run_id       TEXT NOT NULL,                           -- the last run that handled it
        step_id      TEXT NOT NULL,
        device_id    TEXT,
        job_id       TEXT,
        error_code   TEXT,
        uploaded_at  TIMESTAMPTZ,
        moved_at     TIMESTAMPTZ,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_file_transfers_file UNIQUE
            (tenant_id, workflow_id, user_sub, destination, name_key, bytes, modified_at)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_file_transfers_run ON file_transfers (run_id, step_id)",
    "ALTER TABLE file_transfers ADD COLUMN IF NOT EXISTS receipt JSONB",
    "ALTER TABLE file_transfers ADD COLUMN IF NOT EXISTS wire_id TEXT",
    # A database made before ``confirmed``: the set only grows, so the re-ADD cannot fail.
    f"ALTER TABLE file_transfers DROP CONSTRAINT IF EXISTS "
    f"{constraint_name('file_transfers', 'state')}",
    f"ALTER TABLE file_transfers ADD {_chk('file_transfers', 'state')}",
    *tenant_rls_statements("file_transfers"),
    # R-9: a presigned link is a secret with no use once its job has ended. A trigger and not
    # a line in each writer, because a job ends in many places (report, run end, deadline,
    # revocation) and one of them forgetting would leave the link at rest.
    """
    CREATE OR REPLACE FUNCTION trg_edge_jobs_drop_link() RETURNS trigger AS $$
    BEGIN
        NEW.payload := NEW.payload - 'external_upload';
        RETURN NEW;
    END;
    $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS edge_jobs_drop_link ON edge_jobs",
    """
    CREATE TRIGGER edge_jobs_drop_link BEFORE UPDATE OF status ON edge_jobs
    FOR EACH ROW WHEN (NEW.status NOT IN ('queued', 'leased', 'running')
                       AND NEW.payload ? 'external_upload')
    EXECUTE FUNCTION trg_edge_jobs_drop_link()
    """,
)


def apply_postgres(conn) -> None:
    """Apply the column, the table, its index and the tenant policy. Safe to repeat."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
