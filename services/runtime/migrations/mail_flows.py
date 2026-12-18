"""Storage for an idempotent mail dispatch and its optional reply tracking row.

Both tables carry the shared tenant RLS pair (``_tenant_rls``; declarative, TD-0437).
Idempotent (``IF NOT EXISTS`` + guarded policy)."""
from ._tenant_rls import tenant_rls_statements

DDL = (
    """
    CREATE TABLE IF NOT EXISTS mail_sends (
        tenant_id TEXT NOT NULL,
        request_id TEXT NOT NULL,
        input_hash TEXT NOT NULL,
        run_id TEXT NOT NULL,
        status TEXT NOT NULL,
        result JSONB,
        claimed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (tenant_id, request_id)
    )
    """,
    "ALTER TABLE mail_sends ADD COLUMN IF NOT EXISTS claimed_at TIMESTAMPTZ NOT NULL DEFAULT now()",
    """
    CREATE TABLE IF NOT EXISTS mail_pending (
        tenant_id TEXT NOT NULL,
        request_id TEXT NOT NULL,
        mailbox TEXT NOT NULL,
        conversation_id TEXT NOT NULL,
        internet_message_id TEXT NOT NULL,
        sent_at TIMESTAMPTZ NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        next_scan_at TIMESTAMPTZ NOT NULL,
        recipients JSONB NOT NULL,
        result_target TEXT NOT NULL,
        correlation_id TEXT NOT NULL,
        result JSONB,
        delivered_at TIMESTAMPTZ,
        scan_failures INTEGER NOT NULL DEFAULT 0,
        failed_at TIMESTAMPTZ,
        PRIMARY KEY (tenant_id, request_id),
        FOREIGN KEY (tenant_id, request_id) REFERENCES mail_sends (tenant_id, request_id)
    )
    """,
    # A dev DB migrated by an earlier revision of this branch has the table without them.
    "ALTER TABLE mail_pending ADD COLUMN IF NOT EXISTS scan_failures INTEGER NOT NULL DEFAULT 0",
    "ALTER TABLE mail_pending ADD COLUMN IF NOT EXISTS failed_at TIMESTAMPTZ",
    # #3047 (AD-46): the sent mail's subject, handed to the result flow with the reply.
    "ALTER TABLE mail_pending ADD COLUMN IF NOT EXISTS subject TEXT",
    "DROP INDEX IF EXISTS mail_pending_due_idx",
    """
    CREATE INDEX IF NOT EXISTS mail_pending_open_idx
    ON mail_pending (tenant_id, next_scan_at, request_id)
    WHERE delivered_at IS NULL AND failed_at IS NULL
    """,
    *tenant_rls_statements("mail_sends"),
    *tenant_rls_statements("mail_pending"),
)
