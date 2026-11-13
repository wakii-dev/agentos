"""``kb_message`` feedback — the 👍/👎 write + the KB-admin review reads (R-9).

Why a module of its own rather than more functions in :mod:`kb_answer_store`
(rules.md §13.1.3 — reuse the canonical path, don't open a second one): that
module is the door to ``kb_conversation`` / ``kb_message`` / ``kb_unanswered``
but it sits AT its 500-LOC code-health ceiling (§6.2), which is exactly why the
keyset SELECTs already live next door in :mod:`kb_conversation_page`. The
feedback statements follow the same split: ``set_feedback`` MOVED here (its only
caller, ``routes_kb_chat``, now imports this module), so there is still exactly
ONE writer of ``kb_message.feedback*`` — a second dialect of the column is what
the single-door rule exists to prevent, and duplicating the UPDATE to dodge the
LOC budget would have been precisely that.

What R-9 adds on top of the pre-existing 👍/👎:

* ``feedback_reason`` — a BOUNDED vocabulary (:data:`FEEDBACK_REASONS`, owned by
  the migration that writes the CHECK constraint) so the admin screen can group
  by reason. The DB CHECK also requires a reason to travel WITH a vote
  (``kb_message_feedback_reason_chk``), so a reason can never describe a 👎 that
  was never cast;
* :func:`list_feedback` / :func:`summarize_feedback` — the KB-admin review
  surface. Both are **tenant-scoped in SQL** (never by a caller-side filter), so
  one admin can never page into another chain's conversations.

The list joins the question back onto the answer: ``kb_message`` stores one row
per turn side, so "what did the employee ask?" is the newest ``role='user'`` row
BEFORE the rated answer (a LATERAL subquery, i.e. one index walk per returned
row — not an N+1 from the route). ``standalone_question`` (the R-29 rewrite) is
carried separately instead of being substituted for it: the admin must see what
the person actually typed, not what retrieval searched with.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from services.runtime.knowledge import read_scope
from services.runtime.knowledge.faq_review_state import faq_display_code

from .kb_conversation_page import encode_cursor

logger = logging.getLogger("agentos.runtime.ai.kb_feedback_store")

#: Quick-reason vocabulary. Imported from the migration that OWNS the CHECK
#: constraint — a store that spells a reason differently from its CHECK is either
#: a writer the DB rejects or a reader that silently filters nothing.
from services.runtime.migrations.kb_feedback_wave import (  # noqa: E402
    FEEDBACK_REASONS,
)

#: Default / maximum page size of the admin review list (api-contract §3:
#: "default 50, max 200" — same ceiling as the chat pagers).
LIST_LIMIT = 50
MAX_LIST_LIMIT = 200

#: One rated turn as the review screen renders it. ``answer`` is the assistant
#: text, ``question`` the employee's own words, and ``citations`` the exact JSONB
#: the ``done`` frame carried, so the admin reads the same references the asker saw.
_LIST_COLUMNS = """
    m.id, m.conversation_id, m.content AS answer, m.citations, m.verdict, m.tier,
    m.intent, m.feedback, m.feedback_note, m.feedback_reason, m.created_at,
    m.standalone_question, m.scope_id, c.user_sub, c.title AS conversation_title,
    coalesce(q.content, '') AS question,
    nullif(scat.owner_department_slug, '') AS department_slug,
    src.faq_id AS src_faq_id, sf.display_seq AS src_faq_seq,
    src.document_id AS src_document_id, sd.display_code AS src_document_code,
    src.doc_code AS src_doc_code
"""

#: The rated answer's own question: newest user row strictly BEFORE it in the same
#: conversation. Row-wise compare (``(created_at, id) <``) for the same reason the
#: pagers use it — two rows can commit inside the same microsecond.
_QUESTION_JOIN = """
    LEFT JOIN LATERAL (
        SELECT u.content FROM kb_message u
        WHERE u.conversation_id = m.conversation_id AND u.role = 'user'
          AND (u.created_at, u.id) < (m.created_at, m.id)
        ORDER BY u.created_at DESC, u.id DESC LIMIT 1
    ) q ON TRUE
"""

#: v2 R-37 / R-39: the turn's SOURCE, read from what was stored with it — never
#: recomputed. ``src`` = the first citation (the passage the answer leads with, the
#: same one ``kb_turn_outcome.dimensions`` files ``category_id`` under); its FAQ (T1)
#: or document (T2) gives the "Nguồn trả lời" column, and the category (stored
#: ``m.category_id``, else the cited document's) gives the row's department.
_SOURCE_JOIN = """
    LEFT JOIN LATERAL (
        SELECT CASE WHEN jsonb_typeof(m.citations -> 0 -> 'faq_id') = 'number'
                    THEN (m.citations -> 0 ->> 'faq_id')::bigint END AS faq_id,
               CASE WHEN jsonb_typeof(m.citations -> 0 -> 'document_id') = 'number'
                    THEN (m.citations -> 0 ->> 'document_id')::bigint END AS document_id,
               nullif(m.citations -> 0 ->> 'doc_code', '') AS doc_code
    ) src ON TRUE
    LEFT JOIN kb_document sd ON sd.id = src.document_id
    LEFT JOIN kb_faq sf ON sf.id = src.faq_id
    LEFT JOIN kb_category scat ON scat.id = coalesce(m.category_id, sd.category_id)
"""

#: Shared WHERE of both reads, so the list and the summary can never disagree
#: about which rows are "feedback in this window" (a count that does not match the
#: rows under it is the silent-wrong this avoids). ``to`` is INCLUSIVE of the whole
#: day: a reviewer filtering "to 2026-10-15" means through the end of the 15th.
#: ``depts`` (v2 R-37) narrows to the reader's departments in SQL, before ``LIMIT``.
_FILTERS = f"""
    WHERE m.tenant_id = %(tenant)s AND m.feedback IS NOT NULL
      AND {read_scope.predicate("scat.owner_department_slug")}
      AND (%(value)s::smallint IS NULL OR m.feedback = %(value)s::smallint)
      AND (%(reason)s::text IS NULL OR m.feedback_reason = %(reason)s::text)
      AND (%(from)s::date IS NULL OR (m.created_at AT TIME ZONE %(tz)s)::date >= %(from)s::date)
      AND (%(to)s::date IS NULL OR (m.created_at AT TIME ZONE %(tz)s)::date <= %(to)s::date)
"""


def _clamp(limit: Any) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, MAX_LIST_LIMIT))


def set_feedback(
    conn: Any, tenant_id: str, message_id: str, *, value: int, note: str = "",
    reason: str | None = None,
) -> bool:
    """Record 👍/👎 (+ quick reason + note) on an assistant message (R-09/R-9). Commits.

    ``reason`` must be in :data:`FEEDBACK_REASONS`; an unknown one raises rather
    than being stored as free text — the value is a group-by key on the admin
    screen, so an unbounded vocabulary would fragment the very count it feeds.
    ``None``/empty clears it, which is what a 👍 without a reason means.
    """
    if value not in (1, -1):
        raise ValueError("feedback value phải là 1 hoặc -1")
    reason_value = (reason or "").strip() or None
    if reason_value is not None and reason_value not in FEEDBACK_REASONS:
        raise ValueError(
            f"feedback_reason không hợp lệ: {reason_value!r} "
            f"(chỉ nhận {sorted(FEEDBACK_REASONS)})")
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_message SET feedback = %s, feedback_note = %s, "
            "       feedback_reason = %s "
            "WHERE id = %s AND tenant_id = %s AND role = 'assistant'",
            (int(value), (note or "").strip() or None, reason_value,
             message_id, tenant_id),
        )
        updated = cur.rowcount
    conn.commit()
    return bool(updated)


def _reporting_tz(tenant_id: str) -> str:
    """The tenant's REPORTING timezone for "which day was this feedback".

    ``created_at`` is TIMESTAMPTZ; comparing it to a bare ``date`` casts that date
    at UTC midnight, so a 👎 sent at 00:20 Asia/Ho_Chi_Minh landed on YESTERDAY and
    vanished from a "from = today" filter (caught by
    ``test_filters_by_date_range_inclusive_of_the_to_day`` run just after midnight).
    The admin reads days on the company's calendar, so both the list and the summary
    bucket by the same configured zone (``config_tunables.tenant_timezone``)."""
    from services.api.config_tunables import tenant_timezone
    return tenant_timezone(tenant_id)


#: ``answer_source.kind`` (v2 R-39): FAQ (T1) · "Tìm trong văn bản" (T2) · no basis.
SOURCE_FAQ, SOURCE_DOCUMENT, SOURCE_NONE = "faq", "document", "none"


def answer_source(row: dict[str, Any]) -> dict[str, Any]:
    """Pop the ``src_*`` columns of one row into its ``answer_source`` (R-39).

    ``faq_code`` is ``VB-…-Fnnn`` (``faq_review_state.faq_display_code``), ``None``
    while the FAQ has no number yet; the FAQ id still travels so the screen opens it.
    """
    faq_id, seq = row.pop("src_faq_id", None), row.pop("src_faq_seq", None)
    document_id = row.pop("src_document_id", None)
    document_code = row.pop("src_document_code", None)
    doc_code = row.pop("src_doc_code", None)
    kind = (SOURCE_FAQ if faq_id is not None
            else SOURCE_DOCUMENT if document_id is not None else SOURCE_NONE)
    return {"kind": kind, "faq_id": faq_id,
            "faq_code": faq_display_code(document_code, seq) if faq_id is not None else None,
            "document_id": document_id, "document_code": document_code,
            "doc_code": doc_code}


def list_feedback(
    conn: Any, tenant_id: str, *, value: int | None = None, reason: str | None = None,
    date_from: date | None = None, date_to: date | None = None,
    limit: int = LIST_LIMIT, cursor: str | None = None,
    departments: frozenset[str] | None = None,
) -> dict[str, Any]:
    """One keyset PAGE of rated turns for the KB admin, newest first (R-9).

    Returns ``{"feedback": [...], "next_cursor": str | None, "has_more": bool}`` —
    the cursor shape of every other KB list (api-contract §3), reusing the ONE
    ``(timestamp, id)`` codec in :mod:`kb_conversation_page` instead of minting a
    second one. ``limit + 1`` rows are read as the "is there more?" probe.

    ``cursor`` positions inside a window already bounded by ``tenant_id``, so a
    forged cursor can only re-position rows the caller may already read; anything
    this server did not mint raises ``InvalidCursor`` (the route maps it to 400).
    """
    from .kb_conversation_page import decode_cursor

    page = _clamp(limit)
    after = decode_cursor(cursor) if cursor else None
    keyset = " AND (m.created_at, m.id) < (%(cur_ts)s, %(cur_id)s)" if after else ""
    params: dict[str, Any] = {
        "tenant": tenant_id, "value": value, "reason": (reason or None),
        "from": date_from, "to": date_to, "tz": _reporting_tz(tenant_id), "limit": page + 1,
        "depts": read_scope.bind(departments),
    }
    if after:
        params["cur_ts"], params["cur_id"] = after
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_LIST_COLUMNS} FROM kb_message m "
            "JOIN kb_conversation c ON c.id = m.conversation_id "
            f"{_QUESTION_JOIN}{_SOURCE_JOIN}{_FILTERS}{keyset} "
            "ORDER BY m.created_at DESC, m.id DESC LIMIT %(limit)s",
            params,
        )
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        row["answer_source"] = answer_source(row)
    has_more = len(rows) > page
    rows = rows[:page]
    next_cursor = (encode_cursor(rows[-1]["created_at"], rows[-1]["id"])
                   if has_more and rows else None)
    return {"feedback": rows, "next_cursor": next_cursor, "has_more": has_more}


def summarize_feedback(
    conn: Any, tenant_id: str, *, value: int | None = None, reason: str | None = None,
    date_from: date | None = None, date_to: date | None = None,
    departments: frozenset[str] | None = None,
) -> dict[str, Any]:
    """👍/👎 + per-reason counts over the SAME window :func:`list_feedback` pages.

    One ``GROUP BY`` folded in Python rather than a column per reason, so the
    vocabulary stays owned by :data:`FEEDBACK_REASONS` — adding a reason must not
    require editing this SQL (a hardcoded list here would silently stop counting a
    new one). Every reason is reported, including the zeroes, so the screen can
    render a stable set of filters.
    """
    params: dict[str, Any] = {
        "tenant": tenant_id, "value": value, "reason": (reason or None),
        "from": date_from, "to": date_to, "tz": _reporting_tz(tenant_id),
        "depts": read_scope.bind(departments),
    }
    with conn.cursor() as cur:
        cur.execute(
            "SELECT m.feedback, m.feedback_reason, count(*) AS n "
            f"FROM kb_message m {_SOURCE_JOIN}{_FILTERS}"
            " GROUP BY m.feedback, m.feedback_reason",
            params,
        )
        rows = [dict(r) for r in cur.fetchall()]
    by_reason = {name: 0 for name in FEEDBACK_REASONS}
    up = down = 0
    for row in rows:
        count = int(row["n"])
        if int(row["feedback"]) == 1:
            up += count
        else:
            down += count
        name = row.get("feedback_reason")
        if name in by_reason:
            by_reason[name] += count
    return {"total": up + down, "up": up, "down": down,
            "no_reason": (up + down) - sum(by_reason.values()),
            "by_reason": by_reason}


__all__ = [
    "FEEDBACK_REASONS", "LIST_LIMIT", "MAX_LIST_LIMIT", "SOURCE_DOCUMENT", "SOURCE_FAQ",
    "SOURCE_NONE", "answer_source", "list_feedback", "set_feedback", "summarize_feedback",
]
