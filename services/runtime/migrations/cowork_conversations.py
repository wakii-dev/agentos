"""Cowork conversations stored server-side (spec cowork-chat-sessions R-5, contract H1 §1).

Three standalone tenant tables, written ONLY by ``services/runtime/cowork_conversation_store``:

* ``cowork_conversations`` — one row per Cowork thread. ``conversation_id`` is the
  CLIENT's id (``conv_`` + 12 hex, validated by the store before any SQL); the row
  pins its owner (``tenant_id`` + ``owner_id``) on first write, so the same id under
  another owner is a 404, never a read. ``title_source`` says who named it (``auto``
  = the first user message, ``user`` = a rename). ``status`` is the soft delete
  (``active`` → ``hidden``). ``kb_conversation_id`` is the ONE ``kb_conversation``
  every KB question of this thread reuses (H1 §3).
* ``cowork_turns`` — the transcript: ``seq`` is monotonic per conversation (UNIQUE),
  ``role`` user / assistant / notice, ``text`` verbatim (OQ-3), ``cards`` a JSONB
  array of cards that passed ``chat_card_schema.validate_card`` (``thinking`` never
  stored). ``answers_turn_id`` (user turns only) is the ``of_turn`` of the
  ``confirm`` / ``form`` message the turn sent — the card it answers — so a reopened
  thread links an answer to its task block from data, never from the turn's words.
* ``cowork_conversation_links`` — what a turn started: a run, a teach session or a
  chat confirmation (``human_tasks``), so "Việc của tôi" can open the conversation.

Vocabularies from ``_status_vocab`` (named CHECKs). Timestamps ``TIMESTAMPTZ``.
Idempotent (``IF NOT EXISTS``); declarative tenant RLS via ``_tenant_rls``.
"""
from __future__ import annotations

from ._status_vocab import check_clause as _chk
from ._tenant_rls import tenant_rls_statements

STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS cowork_conversations (
        conversation_id     TEXT PRIMARY KEY,                 -- 'conv_' + 12 hex (client)
        tenant_id           TEXT NOT NULL,
        owner_id            TEXT NOT NULL,
        title               TEXT NOT NULL DEFAULT '',
        title_source        TEXT NOT NULL DEFAULT 'auto'
                            {_chk('cowork_conversations', 'title_source')},
        status              TEXT NOT NULL DEFAULT 'active'
                            {_chk('cowork_conversations', 'status')},
        kb_conversation_id  TEXT,
        created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        last_turn_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    # The sidebar read: "this person's active threads, newest turn first".
    "CREATE INDEX IF NOT EXISTS idx_cowork_conversations_owner_last "
    "ON cowork_conversations (tenant_id, owner_id, status, last_turn_at DESC)",
    f"""
    CREATE TABLE IF NOT EXISTS cowork_turns (
        turn_id          TEXT PRIMARY KEY,                    -- 'ctu_' + 16 hex (server)
        conversation_id  TEXT NOT NULL REFERENCES cowork_conversations(conversation_id),
        tenant_id        TEXT NOT NULL,
        seq              INTEGER NOT NULL,
        role             TEXT NOT NULL {_chk('cowork_turns', 'role')},
        text             TEXT NOT NULL DEFAULT '',
        cards            JSONB NOT NULL DEFAULT '[]'::jsonb,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_cowork_turns_seq UNIQUE (conversation_id, seq),
        CONSTRAINT chk_cowork_turns_cards CHECK (jsonb_typeof(cards) = 'array')
    )
    """,
    f"""
    CREATE TABLE IF NOT EXISTS cowork_conversation_links (
        conversation_id  TEXT NOT NULL REFERENCES cowork_conversations(conversation_id),
        tenant_id        TEXT NOT NULL,
        kind             TEXT NOT NULL {_chk('cowork_conversation_links', 'kind')},
        ref_id           TEXT NOT NULL,
        turn_id          TEXT REFERENCES cowork_turns(turn_id),
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (conversation_id, kind, ref_id)
    )
    """,
    # Added after the first deploy of the table, hence an ALTER (idempotent).
    "ALTER TABLE cowork_turns ADD COLUMN IF NOT EXISTS answers_turn_id TEXT",
    # "Việc của tôi" → which conversation started this run / teach session.
    "CREATE INDEX IF NOT EXISTS idx_cowork_links_ref "
    "ON cowork_conversation_links (tenant_id, kind, ref_id)",
    *tenant_rls_statements("cowork_conversations"),
    *tenant_rls_statements("cowork_turns"),
    *tenant_rls_statements("cowork_conversation_links"),
)


def apply_postgres(conn) -> None:
    """Apply the three tables, their indexes and tenant policies. Safe to repeat."""
    with conn.cursor() as cur:
        for statement in STATEMENTS:
            cur.execute(statement)


__all__ = ["STATEMENTS", "apply_postgres"]
