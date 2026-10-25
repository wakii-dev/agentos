"""``chat_attachments`` — the ownership record of a file attached to a Cowork chat
(spec cowork-sheet-row-enrich H8, R-1).

Harness mapping (rules §0): **Security** (an attachment is addressable only by its
owner, inside the ONE conversation it was attached to) + **Context** (the row is
what lets a chat turn ground itself on the stored file — the bytes live in MinIO
under ``object_key``, never in this table and never on the API pod's disk).

* :func:`create` — written by ``POST /uploads`` (``conversation_id`` branch) AFTER the
  object write succeeded; mints ``att_`` + 16 hex. The id is opaque: never a filename.
* :func:`get_owned` — the ``/chat`` attachment turn's only lookup. A wrong tenant, a
  wrong owner, another conversation, an unknown id and a ``removed`` row are ALL the
  same ``None`` — the caller answers one 404 and cannot be used to probe existence.

Tenant isolation: every query filters ``tenant_id`` explicitly (RLS is the
declarative backstop, ``migrations/chat_attachments.py``). SQL is parameterised.
Functions take a psycopg connection (``dict_row``) — the chat surface's SQL runs on
``_kb_db.kb_connection`` (the pooled ``Store._conn`` door), like ``chat_confirm``.
"""
from __future__ import annotations

import secrets
from typing import Any

ATTACHMENT_PREFIX = "att_"
#: ``att_`` + 16 lowercase hex — the shape :func:`mint_attachment_id` produces and the
#: ``/chat`` body validates (a malformed id never reaches SQL).
ATTACHMENT_ID_PATTERN = r"^att_[0-9a-f]{16}$"
STATUS_ACTIVE = "active"
_COLUMNS = ("attachment_id, tenant_id, user_sub, conversation_id, object_key, "
            "filename, bytes, sha256, created_at, status")


def mint_attachment_id() -> str:
    return f"{ATTACHMENT_PREFIX}{secrets.token_hex(8)}"


def create(
    conn: Any, *, tenant_id: str, user_sub: str, conversation_id: str,
    object_key: str, filename: str, size_bytes: int, sha256: str,
) -> str:
    """Insert one ``active`` attachment row; return its ``attachment_id``.

    Every identity field is required — an empty tenant/owner/conversation would make
    a row nobody can address (or, worse, one every empty-owner caller could), so it
    fails loud instead of being stored."""
    for name, value in (("tenant_id", tenant_id), ("user_sub", user_sub),
                        ("conversation_id", conversation_id),
                        ("object_key", object_key), ("filename", filename),
                        ("sha256", sha256)):
        if not str(value or "").strip():
            raise ValueError(f"chat attachment: {name} is required")
    attachment_id = mint_attachment_id()
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO chat_attachments (attachment_id, tenant_id, user_sub, "
            "conversation_id, object_key, filename, bytes, sha256) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (attachment_id, tenant_id, user_sub, conversation_id, object_key,
             filename, int(size_bytes), sha256))
    return attachment_id


def get_owned(
    conn: Any, *, tenant_id: str, user_sub: str, conversation_id: str,
    attachment_id: str,
) -> dict[str, Any] | None:
    """The ``active`` row of ``attachment_id`` owned by (tenant, user) in THIS
    conversation, else ``None`` (one answer for every refusal — see module doc)."""
    if not (tenant_id and user_sub and conversation_id and attachment_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_COLUMNS} FROM chat_attachments WHERE attachment_id = %s "
            "AND tenant_id = %s AND user_sub = %s AND conversation_id = %s "
            "AND status = %s",
            (attachment_id, tenant_id, user_sub, conversation_id, STATUS_ACTIVE))
        row = cur.fetchone()
    return dict(row) if row is not None else None


__all__ = ["ATTACHMENT_ID_PATTERN", "ATTACHMENT_PREFIX", "STATUS_ACTIVE", "create",
           "get_owned", "mint_attachment_id"]
