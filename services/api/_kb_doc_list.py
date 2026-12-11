"""``GET /kb/documents`` (+ detail) assembly — lifecycle filters, per-row
``allowed_actions`` and ``faq_counts`` (spec kb-doc-faq-lifecycle R-4, R-12, R-20).

Split out of :mod:`services.api.routes_kb_admin` for the 400-LOC route budget
(rules.md §6.2) — **NOT** a second read path: the routes keep their decorator,
permission and docstring and delegate the body here; the SQL stays in
:mod:`_kb_docs_db` (ONE ``_filters`` builder for the page and its ``total``, which
calls :func:`lifecycle_clauses`). The verdicts come from
:mod:`services.runtime.knowledge.doc_actions` (the rules the write doors run).
"""
from __future__ import annotations

from typing import Any

from ._kb_faq_http import EDIT

__all__ = ["document_detail_response", "lifecycle_clauses", "list_documents_response",
           "parse_lifecycle_filters"]


def parse_lifecycle_filters(*, lifecycle_status: str | None, serving: bool | None,
                            department: str | None, needs_my_review: bool | None,
                            empty_faq_warning: bool | None,
                            my_departments: bool | None = None) -> dict[str, Any]:
    """Validate the lifecycle filters. An unknown state raises ``ValueError`` (422) —
    a filter that silently matches nothing reads as "no documents"."""
    from services.runtime.migrations._kb_vocab import DOC_LIFECYCLE_STATUSES

    states = [s.strip() for s in (lifecycle_status or "").split(",") if s.strip()]
    unknown = sorted(set(states) - set(DOC_LIFECYCLE_STATUSES))
    if unknown:
        raise ValueError(f"lifecycle_status phải thuộc {list(DOC_LIFECYCLE_STATUSES)} "
                         f"(không hỗ trợ: {unknown})")
    return {"states": states, "serving": serving,
            "department": (department or "").strip() or None,
            "needs_my_review": bool(needs_my_review), "empty_faq_warning": empty_faq_warning,
            "my_departments": bool(my_departments)}


def _empty_faq_sql() -> str:
    """BR-06 (a) ∪ (b) — the two ``kb_warnings`` lists of a missing-FAQ document."""
    from services.runtime.knowledge.serving_gate import (
        EMPTY_FAQ_B_STATES, PROCESSING_DONE_STATUS,
    )

    states = ", ".join(f"'{s}'" for s in EMPTY_FAQ_B_STATES)
    return ("(d.lifecycle_status IS NOT NULL AND d.empty_faq_since IS NOT NULL AND (d.serving "
            f"OR (d.lifecycle_status IN ({states}) AND d.status = '{PROCESSING_DONE_STATUS}')))")


def lifecycle_clauses(lifecycle: dict[str, Any] | None) -> tuple[list[str], dict[str, Any]]:
    """``(clauses, params)`` appended to ``_kb_docs_db._filters`` (AND-combined)."""
    if not lifecycle:
        return [], {}
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if lifecycle.get("states"):
        clauses.append("d.lifecycle_status = ANY(%(lc_states)s::text[])")
        params["lc_states"] = list(lifecycle["states"])
    if lifecycle.get("serving") is not None:
        clauses.append("d.serving = %(lc_serving)s::boolean")
        params["lc_serving"] = bool(lifecycle["serving"])
    if lifecycle.get("department"):
        clauses.append("cat.owner_department_slug = %(lc_dept)s::text")
        params["lc_dept"] = lifecycle["department"]
    if lifecycle.get("scoped"):
        # The reader's departments (``read_scope``; ``None`` = all) — the SAME clause the
        # 'documents' tab badge counts with, so that badge and this list agree (#3125).
        from services.runtime.knowledge import read_scope

        clauses.append(read_scope.predicate("cat.owner_department_slug", "lc_depts"))
        params["lc_depts"] = read_scope.bind(lifecycle.get("read_depts"))
    if lifecycle.get("doc_ids") is not None:
        clauses.append("d.id = ANY(%(lc_ids)s::bigint[])")
        params["lc_ids"] = [int(i) for i in lifecycle["doc_ids"]]
    if lifecycle.get("empty_faq_warning") is not None:
        empty = _empty_faq_sql()
        clauses.append(empty if lifecycle["empty_faq_warning"] else f"NOT {empty}")
    return clauses, params


def _stamp(conn: Any, p: Any, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    from services.runtime.knowledge import doc_actions

    from .auth import tenant_of
    from .authz_evaluator import authorize

    return doc_actions.stamp_documents(conn, tenant_of(p), rows, actor=p.username,
                                       roles=p.kb_claims, is_editor=authorize(p, EDIT).allow)


def list_documents_response(p: Any, *, filters: dict[str, Any], lifecycle: dict[str, Any],
                            limit: int, offset: int) -> dict[str, Any]:
    """One page + ``total`` under the SAME filters; each row stamped (two queries for
    the page, never one per document). ``needs_my_review`` narrows to the documents
    holding an FAQ this caller may approve now (the ``GET /kb/faq`` verdict);
    ``my_departments`` narrows to the departments this caller reads (``read_scope``)."""
    from services.runtime.knowledge import doc_actions

    from . import _kb_db as kbdb
    from .auth import tenant_of
    from .authz_evaluator import authorize

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        if lifecycle.get("needs_my_review"):
            lifecycle = {**lifecycle, "doc_ids": doc_actions.documents_needing_review(
                conn, tenant_id, actor=p.username, roles=p.kb_claims,
                is_editor=authorize(p, EDIT).allow)}
        if lifecycle.get("my_departments"):
            from . import _kb_read_scope as read_scope_http

            lifecycle = {**lifecycle, "scoped": True,
                         "read_depts": read_scope_http.scope(conn, p)}
        rows = kbdb.list_documents(conn, tenant_id, limit=limit, offset=offset,
                                   lifecycle=lifecycle, **filters)
        total = kbdb.count_documents(conn, tenant_id, lifecycle=lifecycle, **filters)
        _stamp(conn, p, rows)
    return {"documents": rows, "count": len(rows), "total": total,
            "limit": kbdb.clamp_limit(limit), "offset": max(0, int(offset or 0)),
            "actions": list(doc_actions.DOC_ACTIONS)}


def document_detail_response(p: Any, document_id: int) -> dict[str, Any] | None:
    """Detail + ``processing`` + the same stamp as a list row; ``None`` ⇒ 404."""
    from . import _kb_db as kbdb
    from .auth import tenant_of

    tenant_id = tenant_of(p)
    with kbdb.kb_connection() as conn:
        row = kbdb.get_document(conn, tenant_id, document_id)
        if row is None:
            return None
        row["processing"] = kbdb.processing_detail(conn, tenant_id, document_id)
        _stamp(conn, p, [row])
    return row
