"""Keyset PAGES of the KB chat reads (conversation list + transcript) + the cursor.

ONE module, ONE cursor codec for both pagers — they page the same way, only the
sort key differs:

* :func:`list_page` — ``GET /kb/conversations``, the chat sidebar. A long-running
  employee has hundreds of threads (golden runs put >400 on one account), keyset
  on ``(updated_at DESC, id DESC)``, optionally narrowed by ``q`` (R-28: title +
  own question text, diacritic-insensitive).
* :func:`message_page` — ``GET /kb/conversations/{id}``, one transcript. Keyset on
  ``(created_at DESC, id DESC)``, i.e. the page walks BACKWARDS from the newest
  message, because that is the end a reopened conversation must show (TD-0343:
  the transcript used to return the OLDEST 50 rows, so a >25-turn thread reopened
  on its opening turns and the latest answer was unreachable).

Both are paged per ``docs/conventions/api-contract.md`` §3 — **cursor only**, never
``?page=``/``?offset=`` (offset is unstable while rows are being written, and every
answered turn both bumps ``updated_at`` and appends two messages).

The tie-breaker is what makes a keyset correct: rows sharing a timestamp to the
microsecond (a golden import writes many conversations at once; two messages can
commit inside the same microsecond) would be silently skipped or repeated by a
timestamp-only cursor, so the compare is row-wise — ``(ts, id) < (cursor)`` — over
the same two columns the ``ORDER BY`` uses.

**Why this module and not an existing cursor helper** (rules.md §13.1.3 — reuse
the canonical path, don't open a second one). Three cursor codecs exist; none
fits a ``(timestamp, id)`` keyset:

* ``services/runtime/reconciliation/cursor.py`` — signed, but its payload IS the
  ER-2 position (``status_rank``, ``key_token``, ``row_id``); reusing it would
  mean passing a timestamp as ``key_token`` under a wrong name, and sharing one
  derived secret across two domains (the module domain-separates on purpose).
* ``services/api/unverified_resolution_service._cursor_encode`` — private, and
  single-field (one question id), so it cannot carry a sort key.
* ``services/runtime/ai/guard/event_query`` — paginates on a bare serial id in
  plain text, which api-contract §3 forbids ("never expose row IDs raw").

The cursor is therefore base64url(JSON) of exactly the sort key, which is the
shape api-contract §3 prescribes. It is deliberately **not signed**: the window
it positions lives inside a query already filtered by ``tenant_id`` + ``user_sub``
+ ``status`` (the list) or by a conversation the route has already proven the
caller owns (the transcript), so a forged cursor can only re-position the
caller's OWN rows — it cannot cross an owner boundary (R-09). Anything the server
did not mint fails LOUD as :class:`InvalidCursor` (the route maps it to 400)
rather than silently falling back to page 1, which would make a client bug look
like missing history.

The SELECTs live here rather than in :mod:`kb_answer_store` only because that
module is at its 500-LOC guardrail (rules.md §6.2); ``kb_answer_store`` keeps the
public doors (``list_conversations``, ``list_messages``, ``list_message_page``) so
the API still has ONE import for ``kb_conversation`` / ``kb_message`` reads, and
the caller-supplied ``limit`` ceiling stays that module's contract.
"""
from __future__ import annotations

import base64
import binascii
import json
from datetime import datetime
from typing import Any

#: Ceiling for a caller-supplied ``limit`` on this list (api-contract §3:
#: "default 50, max 200"). Lower than ``kb_answer_store.MAX_LIST_LIMIT`` (500,
#: the transcript read) on purpose: the sidebar pages, so it never needs a
#: 500-row request.
MAX_PAGE_LIMIT = 200

#: Row shape of one sidebar entry (``scope_label`` + ``message_count`` are what
#: the list renders; the FE type is ``KbConversationBrief``).
_LIST_COLUMNS = (
    "c.id, c.title, c.scope_id, c.status, c.created_at, c.updated_at, "
    "s.label AS scope_label, "
    "(SELECT count(*) FROM kb_message m WHERE m.conversation_id = c.id) AS message_count"
)

#: Row shape of one transcript line (the FE type is ``KbMessage``) — every ``done``
#: field that has a column, so a reopened turn renders exactly like the live one
#: (``next_step`` joined the set with TD-0426; the window, not the shape, is what
#: the keyset read changed).
_MESSAGE_COLUMNS = (
    "m.id, m.role, m.content, m.citations, m.verdict, m.tier, m.intent, "
    "m.feedback, m.feedback_note, m.created_at, m.scope_id, "
    "m.standalone_question, m.clarify_options, m.next_step, m.turn_state, "
    "s.label AS scope_label"
)
#: Server-side columns the transcript ROUTE does not return (``turn_state`` is the
#: D-8 conversation state, read only by ``kb_conversation_state``).
INTERNAL_MESSAGE_COLUMNS = ("turn_state",)

#: ``?q=`` on the sidebar (R-28, triage #18 "tìm lại hội thoại cũ"). Matches the
#: conversation TITLE or the text of any of its USER turns — the two things an
#: employee remembers about a thread; the assistant's own wording is deliberately
#: not matched, so searching "công tác phí" finds the threads where somebody ASKED
#: about it rather than every thread the bot happened to mention it in.
#:
#: Diacritic-insensitive on BOTH sides through ``kb_unaccent`` — the same IMMUTABLE
#: folding the retrieval lexical leg uses, so "cong tac phi" finds "công tác phí"
#: here exactly as a chat question would.
#:
#: ``strpos(haystack, needle) > 0`` rather than ``LIKE '%' || needle || '%'``
#: (which is what the document search uses): a needle is RAW USER INPUT, and under
#: ``LIKE`` a typed ``%`` or ``_`` is a wildcard — searching "tăng lương 100%"
#: would quietly match every conversation. ``strpos`` has no metacharacters, so no
#: escaping rule can be forgotten.
_SEARCH_SQL = """
    (%(q)s::text IS NULL
     OR strpos(kb_unaccent(lower(coalesce(c.title, ''))),
               kb_unaccent(lower(%(q)s::text))) > 0
     OR EXISTS (SELECT 1 FROM kb_message m
                 WHERE m.conversation_id = c.id AND m.tenant_id = %(tenant)s
                   AND m.role = 'user'
                   AND strpos(kb_unaccent(lower(coalesce(m.content, ''))),
                              kb_unaccent(lower(%(q)s::text))) > 0))
"""


class InvalidCursor(ValueError):
    """A cursor this server did not mint (garbage, truncated, or forged)."""


def encode_cursor(updated_at: datetime, conversation_id: str) -> str:
    """Opaque position of the last row on a page.

    ISO-8601 keeps the timestamp EXACT (microseconds + offset) through
    :meth:`datetime.fromisoformat`; an epoch float would round and could re-emit
    or skip a row at the page boundary.
    """
    payload = json.dumps([updated_at.isoformat(), conversation_id],
                         ensure_ascii=True, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip("=")


def decode_cursor(value: str) -> tuple[datetime, str]:
    """Inverse of :func:`encode_cursor`; anything else raises :class:`InvalidCursor`."""
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        updated_at, conversation_id = json.loads(raw)
        if not isinstance(conversation_id, str) or not isinstance(updated_at, str):
            raise InvalidCursor("cursor payload has the wrong shape")
        parsed = datetime.fromisoformat(updated_at)
    except InvalidCursor:
        raise
    except (ValueError, TypeError, binascii.Error) as exc:
        # ValueError covers json.JSONDecodeError, fromisoformat, b64 padding and
        # the 2-element unpack; TypeError a JSON scalar instead of a list.
        raise InvalidCursor("malformed cursor") from exc
    return parsed, conversation_id


def list_page(
    conn: Any, tenant_id: str, user_sub: str, *, limit: int, cursor: str | None = None,
    q: str | None = None,
) -> dict[str, Any]:
    """One page of the caller's OWN conversations, newest first (R-09).

    Returns ``{"conversations": [...], "next_cursor": str | None, "has_more": bool}``.
    ``limit + 1`` rows are read as a cheap "is there a next page?" probe (no
    second COUNT), the extra row is dropped, and ``next_cursor`` is minted from
    the last row that IS returned — so the next page resumes exactly after it.

    ``q`` (R-28) narrows to the threads whose title or whose own questions contain
    the needle, diacritic-insensitively (:data:`_SEARCH_SQL`). It is part of the
    WHERE clause, so it applies IDENTICALLY on every page and the cursor contract
    is untouched: the cursor stays the sort key only, and the caller re-sends ``q``
    with it (changing ``q`` mid-walk simply positions into the new filtered set —
    the same semantics as every other filtered list read in the repo). The owner
    filter stays in the WHERE clause too, so searching can never reach another
    employee's thread.
    """
    page = max(1, min(int(limit), MAX_PAGE_LIMIT))
    after = decode_cursor(cursor) if cursor else None
    keyset = (" AND (c.updated_at, c.id) < (%(after_ts)s, %(after_id)s)"
              if after else "")
    needle = (q or "").strip() or None
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_LIST_COLUMNS} FROM kb_conversation c "
            "LEFT JOIN kb_scope s ON s.id = c.scope_id "
            "WHERE c.tenant_id = %(tenant)s AND c.user_sub = %(user)s "
            f"  AND c.status = 'active' AND {_SEARCH_SQL}"
            f"{keyset} "
            "ORDER BY c.updated_at DESC, c.id DESC LIMIT %(limit)s",
            {"tenant": tenant_id, "user": user_sub, "q": needle,
             "after_ts": after[0] if after else None,
             "after_id": after[1] if after else None, "limit": page + 1},
        )
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > page
    rows = rows[:page]
    next_cursor = (encode_cursor(rows[-1]["updated_at"], rows[-1]["id"])
                   if has_more and rows else None)
    return {"conversations": rows, "next_cursor": next_cursor, "has_more": has_more}


def message_page(
    conn: Any, tenant_id: str, conversation_id: str, *, limit: int,
    before: str | None = None, newest: bool = True,
) -> dict[str, Any]:
    """One page of a conversation's messages — ALWAYS returned oldest-first.

    Returns ``{"messages": [...], "older_cursor": str | None, "has_older": bool}``.

    ``newest=True`` (the transcript read) takes the LAST ``limit`` rows and
    reverses them back to chronological, so reopening a long thread lands on the
    latest answer; ``before`` then walks the window further back, one page at a
    time, and ``older_cursor`` positions the page before the one returned.

    ``newest=False`` keeps the historical "first ``limit`` rows from the start of
    the thread" window. Nothing can be older than the first message, so
    ``has_older`` is ``False`` there by construction — not a guess.

    The caller-supplied ``limit`` ceiling is :mod:`kb_answer_store`'s contract
    (``_clamp``); this only guards against a non-positive page size.
    """
    if before and not newest:
        raise ValueError("before= chỉ dùng với cửa sổ newest=True (phân trang lùi)")
    page = max(1, int(limit))
    after = decode_cursor(before) if before else None
    keyset = " AND (m.created_at, m.id) < (%s, %s)" if after else ""
    direction = "DESC" if newest else "ASC"  # code-controlled, never user input
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_MESSAGE_COLUMNS} FROM kb_message m "
            "LEFT JOIN kb_scope s ON s.id = m.scope_id "
            "WHERE m.conversation_id = %s AND m.tenant_id = %s"
            f"{keyset} "
            f"ORDER BY m.created_at {direction}, m.id {direction} LIMIT %s",
            (conversation_id, tenant_id, *(after or ()), page + 1),
        )
        rows = [dict(r) for r in cur.fetchall()]
    # The probe row only proves "there is more" in the direction being read; read
    # forwards (newest=False) that is more NEWER rows, which is not what
    # ``has_older`` answers.
    has_older = newest and len(rows) > page
    rows = rows[:page]
    if newest:
        rows.reverse()
    older_cursor = (encode_cursor(rows[0]["created_at"], rows[0]["id"])
                    if has_older and rows else None)
    return {"messages": rows, "older_cursor": older_cursor, "has_older": has_older}


__all__ = ["INTERNAL_MESSAGE_COLUMNS", "InvalidCursor", "MAX_PAGE_LIMIT", "decode_cursor", "encode_cursor",
           "list_page", "message_page"]
