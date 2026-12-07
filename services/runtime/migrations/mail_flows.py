"""Storage for an idempotent mail dispatch and its optional reply tracking row."""

DDL = (
    """
    CREATE TABLE IF NOT EXISTS mail_sends (
        tenant_id TEXT NOT NULL,
        request_id TEXT NOT NULL,
        input_hash TEXT NOT NULL,
        run_id TEXT NOT NULL,
        status TEXT NOT NULL,
        result JSONB,
        PRIMARY KEY (tenant_id, request_id)
    )
    """,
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
        PRIMARY KEY (tenant_id, request_id),
        FOREIGN KEY (tenant_id, request_id) REFERENCES mail_sends (tenant_id, request_id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS mail_pending_due_idx
    ON mail_pending (tenant_id, next_scan_at, request_id) WHERE delivered_at IS NULL
    """,
)
