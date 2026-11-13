"""Cowork conversations stored server-side — the ONE writer/reader of the H1 tables
(spec cowork-chat-sessions R-5, contract H1 §1–§4).

Harness mapping (rules §0): **Context** (a reopened thread is rebuilt from typed rows,
never from HTML; KB follow-ups see ONE ``kb_conversation`` per thread) + **Security**
(owner-only: every read and write filters ``tenant_id`` AND ``owner_id``; a foreign or
unknown id is the same ``None`` — the caller answers one 404 and cannot probe
existence) + **Observability** (a failed transcript write is counted, never raised into the
chat turn).

* :func:`record_exchange` — the gateway's write path (H1 §2), after the reply is
  decided: create the thread on its first turn (auto title), append the user turn and
  the assistant turn (final text + validated non-``thinking`` cards), link every run /
  teach session / confirmation the turn started.
* :func:`kb_conversation_for` / :func:`bind_kb_conversation` — H1 §3 KB reuse.
* :func:`list_page` / :func:`get_owned` / :func:`turns_page` / :func:`rename` /
  :func:`hide` — the H1 §4 reads and edits.

Tables: ``migrations/cowork_conversations.py``. SQL is parameterised; functions take a
psycopg connection with ``dict_row`` (the chat surface's ``kb_connection`` door).
"""
from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.cowork_conversation_store")

#: The client's thread id (``apps/cowork/src/api.ts``: ``conv_`` + 12 hex).
CONVERSATION_ID_PATTERN = r"^conv_[0-9a-f]{12}$"
_CONVERSATION_ID = re.compile(CONVERSATION_ID_PATTERN)
#: Auto title = the first user message, whitespace collapsed, ≤ 60 chars (H1 §2).
AUTO_TITLE_CHARS = 60
#: A rename (H1 §4 PATCH) is 1..120 characters.
MAX_TITLE_CHARS = 120
#: Sidebar page size (api-contract §3: default 50, max 200).
MAX_PAGE_LIMIT = 200
#: Transcript page ceiling.
MAX_TURN_LIMIT = 200
#: ``?q=`` is bounded: a needle longer than this is cut (it is a search box, not a doc).
MAX_QUERY_CHARS = 100
#: Teach link: ``chat_kinds.TEACH_PATH`` = ``/workflows/new/{session_id}``.
_TEACH_LINK = re.compile(r"^/workflows/new/([A-Za-z0-9_-]{1,64})$")
#: Cards whose ``run_id`` names a run the turn started or relayed.
_RUN_CARDS = ("run_status", "run_result", "error_recovery", "approval")

TRANSCRIPT_WRITES = Counter(
    "agentos_cowork_transcript_write_total",
    "Cowork transcript writes after a /chat turn (H1 §2), by outcome",
    ["outcome"],  # ok | invalid_id | foreign | failed
)


def is_conversation_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_CONVERSATION_ID.match(value))


def auto_title(text: str) -> str:
    """The first user message, whitespace collapsed, ≤ 60 characters, ``…`` when cut."""
    collapsed = " ".join(str(text or "").split())
    if len(collapsed) <= AUTO_TITLE_CHARS:
        return collapsed
    return collapsed[:AUTO_TITLE_CHARS - 1].rstrip() + "…"


def _turn_id() -> str:
    return f"ctu_{secrets.token_hex(8)}"


# ── cards + links (pure) ─────────────────────────────────────────────────────

def storable_cards(cards: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Cards worth keeping: every card that passes ``validate_card``, minus ``thinking``
    (a progress hint of a turn that is over). An invalid card is dropped and logged —
    it would not render on reopen either."""
    from services.runtime.ai.chat_card_schema import CARD_THINKING, validate_card

    out: list[dict[str, Any]] = []
    for card in cards or ():
        if not isinstance(card, Mapping) or card.get("card") == CARD_THINKING:
            continue
        try:
            out.append(validate_card(card))
        except (ValueError, TypeError) as exc:
            logger.warning("cowork transcript: dropped an invalid %r card: %s",
                           card.get("card"), exc)
    return out


def links_from_cards(cards: Iterable[Mapping[str, Any]]) -> list[tuple[str, str]]:
    """``(kind, ref_id)`` of what the cards show the turn started, de-duplicated, in order:
    ``run`` = a run card's ``run_id``; ``confirm`` = a ``confirm`` card's ``turn_id`` (the
    key of its ``human_tasks`` row, ``chat_confirm``); ``teach`` = the session id of a
    ``next_steps`` link to ``/workflows/new/<id>`` (``chat_kinds.teach_reply``)."""
    seen: list[tuple[str, str]] = []

    def add(kind: str, ref: Any) -> None:
        ref = str(ref or "").strip()
        if ref and (kind, ref) not in seen:
            seen.append((kind, ref))

    for card in cards or ():
        kind = card.get("card")
        if kind in _RUN_CARDS:
            add("run", card.get("run_id"))
        elif kind == "confirm":
            add("confirm", card.get("turn_id"))
        elif kind == "next_steps":
            for option in card.get("options") or ():
                match = _TEACH_LINK.match(str(option.get("id") or ""))
                if option.get("kind") == "link" and match:
                    add("teach", match.group(1))
    return seen


# ── write path (H1 §2) ───────────────────────────────────────────────────────

def _claim(conn: Any, *, tenant_id: str, owner_id: str, conversation_id: str,
           title_seed: str, lock: bool = True) -> dict[str, Any] | None:
    """Create the thread if new (and lock it when ``lock``). ``None`` when it belongs to
    someone else — then NOTHING was written (the insert was a no-op on conflict)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO cowork_conversations (conversation_id, tenant_id, owner_id, title) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (conversation_id) DO NOTHING",
            (conversation_id, tenant_id, owner_id, auto_title(title_seed)))
        cur.execute(
            "SELECT conversation_id, tenant_id, owner_id, title, title_source, status, "
            "kb_conversation_id FROM cowork_conversations WHERE conversation_id = %s"
            + (" FOR UPDATE" if lock else ""), (conversation_id,))
        row = cur.fetchone()
    if row is None or row["tenant_id"] != tenant_id or row["owner_id"] != owner_id:
        return None
    return dict(row)


def _append(cur: Any, *, conversation_id: str, tenant_id: str, role: str, text: str,
            cards: Sequence[Mapping[str, Any]], answers_turn_id: str | None = None) -> str:
    turn_id = _turn_id()
    cur.execute(
        "INSERT INTO cowork_turns (turn_id, conversation_id, tenant_id, seq, role, text, "
        "cards, answers_turn_id) SELECT %s, %s, %s, COALESCE(MAX(seq), 0) + 1, %s, %s, "
        "%s::jsonb, %s FROM cowork_turns WHERE conversation_id = %s",
        (turn_id, conversation_id, tenant_id, role, str(text or ""),
         json.dumps(list(cards), ensure_ascii=False, default=str), answers_turn_id,
         conversation_id))
    return turn_id


def record_exchange(
    conn: Any, *, tenant_id: str, owner_id: str, conversation_id: str,
    user_text: str, assistant_text: str, cards: Iterable[Mapping[str, Any]],
    notice: str = "", answers_turn_id: str | None = None,
) -> str | None:
    """Persist one /chat exchange; returns the assistant ``turn_id`` or ``None`` (not
    stored: a malformed id or someone else's thread). The thread row is locked
    (``FOR UPDATE``) while ``seq`` is assigned, so two turns cannot share a number.
    A blank user text (nothing to show) stores only the assistant side. A thread the
    owner hid becomes ``active`` again (posting to it means it is in use).
    ``answers_turn_id`` is stored on the user turn: the ``of_turn`` of the ``confirm`` /
    ``form`` message (the card it answers); blank ⇒ ``NULL``. Commits."""
    if not (tenant_id and owner_id) or not is_conversation_id(conversation_id):
        TRANSCRIPT_WRITES.labels(outcome="invalid_id").inc()
        return None
    kept = storable_cards(cards)
    row = _claim(conn, tenant_id=tenant_id, owner_id=owner_id,
                 conversation_id=conversation_id, title_seed=user_text)
    if row is None:
        conn.rollback()
        TRANSCRIPT_WRITES.labels(outcome="foreign").inc()
        return None
    with conn.cursor() as cur:
        if str(user_text or "").strip():
            _append(cur, conversation_id=conversation_id, tenant_id=tenant_id,
                    role="user", text=user_text, cards=(),
                    answers_turn_id=str(answers_turn_id or "").strip() or None)
        turn_id = _append(cur, conversation_id=conversation_id, tenant_id=tenant_id,
                          role="assistant", text=assistant_text, cards=kept)
        if str(notice or "").strip():
            _append(cur, conversation_id=conversation_id, tenant_id=tenant_id,
                    role="notice", text=notice, cards=())
        for kind, ref_id in links_from_cards(kept):
            cur.execute(
                "INSERT INTO cowork_conversation_links (conversation_id, tenant_id, kind, "
                "ref_id, turn_id) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (conversation_id, kind, ref_id) DO NOTHING",
                (conversation_id, tenant_id, kind, ref_id, turn_id))
        # An untitled thread (its first turn was a click) takes the first typed text.
        # A new turn posted to a hidden thread un-hides it (orchestrator decision,
        # handoff "STAGE PLAN UPDATE"): the person is using it again.
        cur.execute(
            "UPDATE cowork_conversations SET last_turn_at = NOW(), updated_at = NOW(), "
            "status = 'active', "
            "title = CASE WHEN title = '' AND title_source = 'auto' THEN %s ELSE title END "
            "WHERE conversation_id = %s", (auto_title(user_text), conversation_id))
    conn.commit()
    TRANSCRIPT_WRITES.labels(outcome="ok").inc()
    return turn_id


# ── KB reuse (H1 §3) ─────────────────────────────────────────────────────────

def kb_conversation_for(conn: Any, *, tenant_id: str, owner_id: str,
                        conversation_id: str) -> str | None:
    """The ``kb_conversation`` this thread already uses — only when it is still the
    caller's own ACTIVE KB conversation (archived in Portal ⇒ ``None``, a new one)."""
    if not is_conversation_id(conversation_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT k.id FROM cowork_conversations c JOIN kb_conversation k "
            "ON k.id = c.kb_conversation_id AND k.tenant_id = c.tenant_id "
            "WHERE c.conversation_id = %s AND c.tenant_id = %s AND c.owner_id = %s "
            "AND k.user_sub = %s AND k.status = 'active'",
            (conversation_id, tenant_id, owner_id, owner_id))
        row = cur.fetchone()
    return str(row["id"]) if row else None


def bind_kb_conversation(conn: Any, *, tenant_id: str, owner_id: str,
                         conversation_id: str, kb_conversation_id: str,
                         title_seed: str) -> bool:
    """Remember ``kb_conversation_id`` for this thread (creating the thread if it is new).
    ``False`` (nothing written) for a malformed id or someone else's thread. Runs on the
    KB turn's own connection, so it never rolls back (that would undo the turn's work)
    and takes no row lock; it commits like ``kb_answer_store.create_conversation``."""
    if not is_conversation_id(conversation_id):
        return False
    row = _claim(conn, tenant_id=tenant_id, owner_id=owner_id,
                 conversation_id=conversation_id, title_seed=title_seed, lock=False)
    if row is None:
        return False
    with conn.cursor() as cur:
        cur.execute("UPDATE cowork_conversations SET kb_conversation_id = %s "
                    "WHERE conversation_id = %s", (kb_conversation_id, conversation_id))
    conn.commit()
    return True


# ── reads + edits (H1 §4) ────────────────────────────────────────────────────

_BRIEF = "c.conversation_id, c.title, c.updated_at, c.last_turn_at"

#: ``?q=``: title OR any turn text, diacritic-insensitive (``kb_unaccent``, the KB
#: sidebar's folding); ``strpos`` so a typed ``%``/``_`` is not a wildcard.
_SEARCH_SQL = """
    (%(q)s::text IS NULL
     OR strpos(kb_unaccent(lower(c.title)), kb_unaccent(lower(%(q)s::text))) > 0
     OR EXISTS (SELECT 1 FROM cowork_turns t
                 WHERE t.conversation_id = c.conversation_id AND t.tenant_id = %(tenant)s
                   AND strpos(kb_unaccent(lower(t.text)), kb_unaccent(lower(%(q)s::text))) > 0))
"""


def list_page(conn: Any, *, tenant_id: str, owner_id: str, limit: int = 50,
              cursor: str | None = None, q: str | None = None) -> dict[str, Any]:
    """The caller's ACTIVE threads, newest turn first, keyset on
    ``(last_turn_at, conversation_id)`` with the KB sidebar's cursor codec
    (``kb_conversation_page``; a cursor the server did not mint ⇒ ``InvalidCursor``)."""
    from services.runtime.ai.kb_conversation_page import decode_cursor, encode_cursor

    page = max(1, min(int(limit), MAX_PAGE_LIMIT))
    after = decode_cursor(cursor) if cursor else None
    keyset = (" AND (c.last_turn_at, c.conversation_id) < (%(after_ts)s, %(after_id)s)"
              if after else "")
    needle = (q or "").strip()[:MAX_QUERY_CHARS] or None
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_BRIEF} FROM cowork_conversations c "
            "WHERE c.tenant_id = %(tenant)s AND c.owner_id = %(owner)s "
            f"AND c.status = 'active' AND {_SEARCH_SQL}{keyset} "
            "ORDER BY c.last_turn_at DESC, c.conversation_id DESC LIMIT %(limit)s",
            {"tenant": tenant_id, "owner": owner_id, "q": needle,
             "after_ts": after[0] if after else None,
             "after_id": after[1] if after else None, "limit": page + 1})
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > page
    rows = rows[:page]
    next_cursor = (encode_cursor(rows[-1]["last_turn_at"], rows[-1]["conversation_id"])
                   if has_more and rows else None)
    return {"conversations": rows, "next_cursor": next_cursor, "has_more": has_more}


def get_owned(conn: Any, *, tenant_id: str, owner_id: str,
              conversation_id: str) -> dict[str, Any] | None:
    """The caller's ACTIVE thread, else ``None`` (foreign / unknown / hidden / malformed)."""
    if not is_conversation_id(conversation_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_BRIEF}, c.title_source, c.created_at FROM cowork_conversations c "
            "WHERE c.conversation_id = %s AND c.tenant_id = %s AND c.owner_id = %s "
            "AND c.status = 'active'", (conversation_id, tenant_id, owner_id))
        row = cur.fetchone()
    return dict(row) if row else None


def turns_page(conn: Any, *, tenant_id: str, conversation_id: str, limit: int = 50,
               before: int | None = None) -> dict[str, Any]:
    """The NEWEST ``limit`` turns (``seq < before`` when given), ascending inside the
    page; ``has_more`` = older turns exist. The caller proved ownership first.
    ``answers_turn_id`` is ``None`` except on a user turn that answered a card."""
    page = max(1, min(int(limit), MAX_TURN_LIMIT))
    with conn.cursor() as cur:
        cur.execute(
            "SELECT turn_id, seq, role, text, cards, answers_turn_id, created_at "
            "FROM cowork_turns "
            "WHERE conversation_id = %s AND tenant_id = %s "
            "AND (%s::int IS NULL OR seq < %s::int) ORDER BY seq DESC LIMIT %s",
            (conversation_id, tenant_id, before, before, page + 1))
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > page
    rows = rows[:page]
    rows.reverse()
    return {"turns": rows, "has_more": has_more}


def rename(conn: Any, *, tenant_id: str, owner_id: str, conversation_id: str,
           title: str) -> dict[str, Any] | None:
    """Set a user title (``title_source='user'``); ``None`` when not the caller's.
    ``title`` is whitespace-collapsed; the route validated 1..120 characters."""
    if not is_conversation_id(conversation_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE cowork_conversations SET title = %s, title_source = 'user', "
            "updated_at = NOW() WHERE conversation_id = %s AND tenant_id = %s "
            "AND owner_id = %s AND status = 'active' "
            "RETURNING conversation_id, title, updated_at, last_turn_at",
            (" ".join(str(title).split()), conversation_id, tenant_id, owner_id))
        row = cur.fetchone()
    conn.commit()
    return dict(row) if row else None


def hide(conn: Any, *, tenant_id: str, owner_id: str, conversation_id: str) -> bool | None:
    """Soft delete. ``True`` changed, ``False`` already hidden (idempotent), ``None`` not
    the caller's thread."""
    if not is_conversation_id(conversation_id):
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM cowork_conversations WHERE conversation_id = %s "
            "AND tenant_id = %s AND owner_id = %s FOR UPDATE",
            (conversation_id, tenant_id, owner_id))
        row = cur.fetchone()
        if row is None:
            conn.rollback()
            return None
        if row["status"] == "hidden":
            conn.commit()
            return False
        cur.execute("UPDATE cowork_conversations SET status = 'hidden', updated_at = NOW() "
                    "WHERE conversation_id = %s", (conversation_id,))
    conn.commit()
    return True


def conversations_of(conn: Any, *, tenant_id: str, owner_id: str, kind: str,
                     ref_ids: Sequence[str]) -> dict[str, str]:
    """``ref_id → conversation_id`` for the caller's ACTIVE threads that started them."""
    if not ref_ids:
        return {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT ON (l.ref_id) l.ref_id, l.conversation_id "
            "FROM cowork_conversation_links l JOIN cowork_conversations c "
            "ON c.conversation_id = l.conversation_id "
            "WHERE l.tenant_id = %s AND l.kind = %s AND l.ref_id = ANY(%s) "
            "AND c.owner_id = %s AND c.status = 'active' "
            "ORDER BY l.ref_id, l.created_at", (tenant_id, kind, list(ref_ids), owner_id))
        return {str(r["ref_id"]): str(r["conversation_id"]) for r in cur.fetchall()}


def iso(value: Any) -> Any:
    return value.isoformat() if isinstance(value, datetime) else value


__all__ = [
    "AUTO_TITLE_CHARS", "CONVERSATION_ID_PATTERN", "MAX_TITLE_CHARS", "TRANSCRIPT_WRITES",
    "auto_title", "bind_kb_conversation", "conversations_of", "get_owned", "hide",
    "is_conversation_id", "iso", "kb_conversation_for", "links_from_cards", "list_page",
    "record_exchange", "rename", "storable_cards", "turns_page",
]
