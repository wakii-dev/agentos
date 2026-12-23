"""``chat_attachments`` — a file a person dropped into a Cowork conversation (spec
cowork-sheet-row-enrich H8, R-1).

The bytes live in MinIO only (``object_key``); this row is what makes the file
ADDRESSABLE from a chat turn: ``/chat`` receives ``{kind: "attachment",
attachment_id}`` and the turn handler resolves the id here, scoped to the owner
(``tenant_id`` + ``user_sub``) and to the ONE conversation it was attached to — a
wrong owner or another conversation is ``404 ATTACHMENT_NOT_FOUND``, never a read.

* ``attachment_id`` — ``'att_' + 16 hex``, server-minted (opaque; never a filename).
* ``filename`` — the sanitised display name the person sees on the chip; never used
  as a storage path (the object key is server-built).
* ``bytes`` / ``sha256`` — what was stored, so a later run proves it read the same file.
* ``status`` — soft-delete (``active`` → ``removed``); the row and object stay for audit.

Vocabulary from ``_status_vocab`` (named CHECK). Idempotent (``IF NOT EXISTS``);
standalone tenant table (declarative RLS, ``_tenant_rls``).
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS chat_attachments (
        attachment_id    TEXT PRIMARY KEY,                    -- 'att_' + 16 hex
        tenant_id        TEXT NOT NULL,
        user_sub         TEXT NOT NULL,
        conversation_id  TEXT NOT NULL,
        object_key       TEXT NOT NULL,
        filename         TEXT NOT NULL,
        bytes            BIGINT NOT NULL,
        sha256           TEXT NOT NULL,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        status           TEXT NOT NULL DEFAULT 'active'
                         {_chk('chat_attachments', 'status')},
        CONSTRAINT chk_chat_attachments_bytes CHECK (bytes >= 0)
    )
    """,
    # The turn handler's only lookup: "this person's attachments in this conversation".
    "CREATE INDEX IF NOT EXISTS idx_chat_attachments_owner_conversation "
    "ON chat_attachments (tenant_id, user_sub, conversation_id)",
    *tenant_rls_statements("chat_attachments"),
)


def apply_postgres(conn) -> None:
    """Apply the table, its index and the tenant policy. Safe to call repeatedly."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
