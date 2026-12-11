"""The /kb-admin worklist reads — one keyed-by-tab-id count map + the quarantine list.

R-27 / T-10. TWO reads, deliberately in ONE module because they answer the SAME
question from two angles: "what on the admin surface needs a human?".

Why this is a NEW read path and not an extension (§13.1.5)
---------------------------------------------------------
``faq_approval.pending_counts`` (``:178``) counts ONE tab's backlog (FAQ waiting in
the approval chain), keyed by approval-stage id. R-27 asks for the whole TAB STRIP's
badges from a SINGLE request, and ``kb_table`` quarantine has **no read path at all**
(0 files in ``services/api`` touch it today). So:

* :func:`tab_counts` returns ``{tab_id: n}`` — ONE row of numbers the FE renders as
  ``counts[t.id]`` on its ``TABS`` strip, with **zero** tab-name ``if`` on either
  side. A tab only appears in the map when it HAS a worklist signal; the FE reads
  ``counts[t.id] ?? 0`` so an absent tab simply shows no badge. Adding a tab that
  needs a badge is adding one row to :data:`_TAB_SIGNALS` — a DATA registry — never
  an ``if`` in a handler (§3.2: the difference between tabs comes out of a
  declarative map, not branching code).
* :func:`quarantine_page` is the HITL worklist for tables the deterministic ingest
  gate held (``table_verify``), cursor-paginated per ``docs/conventions/api-contract.md``
  §3 (AD-2): envelope ``{items, next_cursor, has_more}``, ``?cursor=&limit=`` only.

The tab-signal registry (DATA)
------------------------------
Each entry is ``tab_id → (module, callable)`` resolving to ``count(conn, tenant_id)
-> int``. The counters reuse the vocabulary each owning module already declares
(``faq_approval.IN_CHAIN_STATUSES``, ``table_verify.STATUS_QUARANTINED``,
``_kb_vocab.LIFECYCLE_OCR_REVIEW``) so a status renamed in one place cannot drift a
badge out of sync. Every query is tenant-scoped in SQL and bounded (``count(*)``),
never a Python-side filter.

Tenant scope
------------
``kb_table`` is a PARENT-TENANT read like ``kb_fact`` (``table_verify.served_rows``):
a subsidiary sees the holding company's quarantined tables too, so the predicate is
``tenant_id = ANY(visible_tenants)`` (``knowledge.tenant_scope``), never ``= tenant``.
The per-tab counters that read tenant-local surfaces (FAQ chain, unanswered backlog,
feedback) stay ``= tenant``: those are the admin's OWN chain, not the parent's.

The cursor
----------
Keyset on ``(created_at DESC, id DESC)`` — the same ``(timestamp, id)`` codec every
other KB list uses (``kb_conversation_page.encode_cursor`` / ``decode_cursor``),
reused rather than re-minted (§13.1.3). A forged cursor raises ``InvalidCursor``
(the route maps it to 400), never a silent page 1. ``limit + 1`` is read as the
"is there more?" probe, so no second ``COUNT``.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from services.runtime.knowledge import faq_approval, read_scope, table_verify, tenant_scope
from services.runtime.migrations._kb_vocab import LIFECYCLE_OCR_REVIEW
from services.runtime.knowledge.kb_acl_predicates import row_active

logger = logging.getLogger("agentos.api.kb.worklist")

#: Default / maximum page size for the quarantine list (api-contract §3:
#: "default 50, max 200" — the same ceiling every KB list carries).
LIST_LIMIT = 50
MAX_LIST_LIMIT = 200


def _clamp(limit: Any) -> int:
    """``limit`` coerced into ``1..MAX_LIST_LIMIT`` (bad input → the default page)."""
    try:
        value = int(limit)
    except (TypeError, ValueError):
        return LIST_LIMIT
    return max(1, min(value, MAX_LIST_LIMIT))


# ── per-tab counters (each: count(conn, tenant_id) -> int, tenant-scoped in SQL) ──


def _count_faq_pending(conn: Any, tenant_id: str, depts: frozenset[str] | None) -> int:
    """FAQ waiting on SOMEBODY in the approval chain — the 'faq' tab badge.

    ``faq_approval.pending_counts`` is per-STAGE (the bars inside the tab); the tab
    badge is "how many need a decision at all", i.e. the sum over stages. Summing
    here keeps ONE source of the in-chain predicate (``IN_CHAIN_STATUSES``) and does
    not add a second SQL dialect of it.
    """
    return sum(faq_approval.pending_counts(conn, tenant_id, departments=depts).values())


def _count_unanswered_open(conn: Any, tenant_id: str, depts: frozenset[str] | None) -> int:
    """Backlog questions nobody has turned into an FAQ yet — the 'unanswered' tab
    (same department rule as ``GET /kb/unanswered``, v2 R-37 / OQ-15)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM kb_unanswered u "
            "LEFT JOIN kb_category cat ON cat.id = u.category_id "
            "WHERE u.tenant_id = %(tenant)s AND u.resolved_at IS NULL AND "
            f"{read_scope.predicate('cat.owner_department_slug')}",
            {"tenant": tenant_id, "depts": read_scope.bind(depts)})
        return _scalar(cur.fetchone())


def _count_feedback_negative(conn: Any, tenant_id: str, depts: frozenset[str] | None) -> int:
    """👎 on an assistant answer — the 'feedback' tab badge.

    ``kb_message.feedback = -1`` (the vote vocabulary owned by
    ``kb_feedback_store.set_feedback``); a 👍 is not a worklist item. Counted through
    the review list's own summary, so badge and list share one department rule.
    """
    from services.runtime.ai.kb_feedback_store import summarize_feedback

    return int(summarize_feedback(conn, tenant_id, value=-1, departments=depts)["down"])


def _count_documents_ocr_review(conn: Any, tenant_id: str,
                                depts: frozenset[str] | None) -> int:
    """Documents waiting at Chờ duyệt OCR — the 'documents' tab badge.

    The predicate is the document list's own ``lifecycle_status`` filter
    (``_kb_doc_list.lifecycle_clauses``), which is also the state the OCR approve /
    reject buttons are offered on (``doc_lifecycle_actions.rule_ocr``), so every counted
    document is one that filter lists. The count is narrowed to the reader's
    departments; the list is not (it shows other departments' documents read-only), so
    it can hold more rows. A pre-lifecycle document (``lifecycle_status IS NULL``)
    parked on the processing status alone gets no OCR button, so it is not counted (#3123).
    """
    from ._kb_doc_list import lifecycle_clauses

    clauses, params = lifecycle_clauses({"states": [LIFECYCLE_OCR_REVIEW]})
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "LEFT JOIN kb_category cat ON cat.id = d.category_id "
            f"WHERE c.tenant_id = %(tenant)s AND {' AND '.join(clauses)} AND "
            f"{read_scope.predicate('cat.owner_department_slug')}",
            {**params, "tenant": tenant_id, "depts": read_scope.bind(depts)})
        return _scalar(cur.fetchone())


def _count_tables_quarantined(conn: Any, tenant_id: str,
                              depts: frozenset[str] | None) -> int:
    """Tables the deterministic gate held — the 'quarantine' tab badge.

    Same FROM / WHERE as ``quarantine_page`` (parent-tenant read, department scope),
    so the badge and the list it opens can never disagree.
    """
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) AS n {_QUARANTINE_FROM} WHERE {_QUARANTINE_WHERE}",
                    _quarantine_params(conn, tenant_id, depts, None))
        return _scalar(cur.fetchone())


#: tab_id → counter. DATA: the FE's ``TABS`` ids are the keys, and a badge is added
#: for a new tab by adding a row here, never by branching in a handler. Only tabs
#: with a genuine "needs a human" signal appear; the rest render no badge
#: (``counts[t.id] ?? 0`` on the FE). Keys are the English kebab ids from
#: ``KbAdmin.tsx`` TABS (+ the new ``quarantine`` tab, S3-C).
_TAB_SIGNALS: dict[str, Callable[[Any, str, frozenset[str] | None], int]] = {
    "faq": _count_faq_pending,
    "unanswered": _count_unanswered_open,
    "feedback": _count_feedback_negative,
    "documents": _count_documents_ocr_review,
    "quarantine": _count_tables_quarantined,
}


def tab_counts(conn: Any, tenant_id: str, *,
               departments: frozenset[str] | None = None) -> dict[str, int]:
    """``{tab_id: n}`` for every tab that has a worklist signal right now, within the
    reader's ``departments`` (``knowledge.read_scope``; ``None`` = all — v2 R-37).

    ONE request answers the whole tab strip (R-27). Each counter runs inside its own
    SAVEPOINT: a counter that raises is rolled back to the savepoint, logged, and its
    tab omitted — so one broken signal neither aborts the shared transaction (which
    would blank EVERY remaining badge) nor returns a wrong number
    (degrade-to-resolvable, §0.4). An omitted tab reads as "no badge" on the FE.
    """
    counts: dict[str, int] = {}
    for tab_id, counter in _TAB_SIGNALS.items():
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT kb_worklist_tab")
        try:
            counts[tab_id] = counter(conn, tenant_id, departments)
        except Exception:  # noqa: BLE001 — one tab's failure must not blank the strip
            with conn.cursor() as cur:
                cur.execute("ROLLBACK TO SAVEPOINT kb_worklist_tab")
            logger.exception("kb worklist: counter for tab %r failed", tab_id)
        else:
            with conn.cursor() as cur:
                cur.execute("RELEASE SAVEPOINT kb_worklist_tab")
    return counts


# ── quarantine worklist (cursor-paginated, api-contract §3 / AD-2) ───────────

#: Columns the quarantine worklist renders — enough for an operator to decide
#: "fix or archive" without opening the table: what it is, why it was held, how big
#: it is, and where it came from.
_QUARANTINE_COLUMNS = (
    "t.id, t.tenant_id, t.section_id, t.table_key, t.title, t.measure, t.unit, "
    "t.row_count, t.status, t.quarantine_reason, t.source_hash, "
    "t.created_at, t.updated_at, s.document_id, d.display_code AS document_display_code, "
    "d.title AS document_title, nullif(cat.owner_department_slug, '') AS department_slug"
)
#: v2 R-37 / R-52: table → section → document → category (owner department); the
#: document travels so the row links back and ``?document_id=`` filters the list. A table
#: whose section the ETL retired is retired content, not work: it is left out (badge and
#: list alike) instead of losing its department and widening to every reader.
_QUARANTINE_FROM = (
    "FROM kb_table t LEFT JOIN kb_section s ON s.id = t.section_id "
    "LEFT JOIN kb_document d ON d.id = s.document_id "
    "LEFT JOIN kb_category cat ON cat.id = d.category_id")
_QUARANTINE_WHERE = (
    f"(t.section_id IS NULL OR {row_active('s')}) "
    "AND t.tenant_id = ANY(%(tenants)s::text[]) AND t.status = %(status)s "
    "AND (%(document_id)s::bigint IS NULL OR s.document_id = %(document_id)s::bigint) "
    f"AND {read_scope.predicate('cat.owner_department_slug')}")


def _quarantine_params(conn: Any, tenant_id: str, depts: frozenset[str] | None,
                       document_id: int | None) -> dict[str, Any]:
    return {"tenants": tenant_scope.visible_tenants(conn, tenant_id),
            "status": table_verify.STATUS_QUARANTINED, "depts": read_scope.bind(depts),
            "document_id": int(document_id) if document_id is not None else None}


def quarantine_page(
    conn: Any, tenant_id: str, *, limit: int = LIST_LIMIT, cursor: str | None = None,
    departments: frozenset[str] | None = None, document_id: int | None = None,
) -> dict[str, Any]:
    """One page of quarantined tables this reader may see, newest first.

    Returns ``{"items": [...], "next_cursor": str | None, "has_more": bool}`` —
    the api-contract §3 envelope (AD-2). Parent-tenant scoped in SQL
    (``visible_tenants``), keyset on ``(created_at DESC, id DESC)`` with the shared
    ``(timestamp, id)`` cursor codec. ``limit + 1`` rows probe for a next page.

    A cursor this server did not mint raises ``InvalidCursor`` (route → 400), never
    a silent page 1 that would make a client bug look like an empty worklist.
    """
    from services.runtime.ai.kb_conversation_page import (
        InvalidCursor, decode_cursor, encode_cursor,
    )

    page = _clamp(limit)
    after = decode_cursor(cursor) if cursor else None
    # ``kb_table.id`` is BIGSERIAL; the shared codec carries the id as text, so the
    # keyset compares ``t.id`` against an ``::bigint`` cast. A forged cursor whose id
    # is not an integer fails LOUD as InvalidCursor (→ 400), never a silent page 1.
    after_id: int | None = None
    if after is not None:
        try:
            after_id = int(after[1])
        except (TypeError, ValueError) as exc:
            raise InvalidCursor("quarantine cursor id is not an integer") from exc
    keyset = (" AND (t.created_at, t.id) < (%(after_ts)s, %(after_id)s::bigint)"
              if after else "")
    params: dict[str, Any] = {
        **_quarantine_params(conn, tenant_id, departments, document_id),
        "after_ts": after[0] if after else None,
        "after_id": after_id,
        "limit": page + 1,
    }
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {_QUARANTINE_COLUMNS} {_QUARANTINE_FROM} WHERE {_QUARANTINE_WHERE}"
            f"{keyset} "
            "ORDER BY t.created_at DESC, t.id DESC LIMIT %(limit)s",
            params,
        )
        rows = [dict(r) for r in cur.fetchall()]
    has_more = len(rows) > page
    rows = rows[:page]
    next_cursor = (encode_cursor(rows[-1]["created_at"], str(rows[-1]["id"]))
                   if has_more and rows else None)
    return {"items": rows, "next_cursor": next_cursor, "has_more": has_more}


def _scalar(row: Any) -> int:
    """``count(*)`` out of a row, for both dict and tuple row factories."""
    if row is None:
        return 0
    return int(row["n"] if isinstance(row, dict) else row[0])


__all__ = [
    "LIST_LIMIT", "MAX_LIST_LIMIT", "quarantine_page", "tab_counts",
]
