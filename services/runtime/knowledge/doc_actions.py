"""Per-caller document button authority + per-document FAQ counts (spec
kb-doc-faq-lifecycle R-4, R-12, R-20, R-25, D-15).

Governance component, the document twin of :mod:`faq_actions`. The Portal renders the
server's verdict — it re-derives no rule from ``lifecycle_status`` / ``serving`` /
role. Every verdict asks the SAME rule function the write endpoint runs:

========================  ===============================================  ===========================
action                    endpoint                                          rule
========================  ===============================================  ===========================
``dates``                 PATCH /kb/documents/{id}/dates                    ``rule_dates``
``remove``                POST  /kb/documents/{id}/remove                   ``rule_remove``
``reupload``              POST  /kb/documents/{id}/reupload                 ``rule_reupload``
``replacement_confirm``   POST  /kb/documents/{id}/replacement/confirm      ``rule_replacement`` +
                                                                            ``rule_confirm`` (+ BR-09)
``replacement_reject``    POST  /kb/documents/{id}/replacement/reject       ``rule_replacement`` +
                                                                            ``rule_reject``
``ocr_approve``           POST  /kb/documents/{id}/ocr-review (ready)       ``rule_ocr_approve``
``ocr_reject``            POST  /kb/documents/{id}/ocr-review (archived)    ``rule_ocr``
``ocr_edit``              PATCH /kb/documents/{id}/ocr-text (+ GET)         ``rule_ocr``
``add_faq``               POST  /kb/faq                                     :func:`rule_add_faq` +
                                                                            department / admin rule
========================  ===============================================  ===========================

Who: Cấp 1 / Cấp 2 = :func:`department_access.scope_roles` of the category's department
(``doc_lifecycle_actions.acting_level`` reads the same). A platform admin who is not a
level holder gets nothing (read + configure only, D-15). A test drives every offered action
through its endpoint and every withheld one into a refusal (``test_kb_doc_actions_matrix``).

:func:`stamp_documents` adds, for one list page, in a fixed number of queries (never
one per document): ``allowed_actions`` and ``faq_counts`` — the FAQ of each document by
review state (:mod:`faq_review_state`) + ``served`` (Đã duyệt FAQ of a document the
serving predicate admits) + ``total``.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Sequence

from services.runtime.migrations import _kb_vocab as V

from . import doc_lifecycle as lc
from .faq_review_state import REVIEW_STATES, review_state

DOC_ACTIONS: tuple[str, ...] = (
    "dates", "remove", "reupload", "replacement_confirm", "replacement_reject",
    "ocr_approve", "ocr_reject", "ocr_edit", "add_faq",
)
#: ``faq_counts`` keys: the review states (``blocked`` = the gate's, #2769) + served + total (+ ``unresolved``: in
#: flight under a chain that cannot be resolved — STAGE_AMBIGUOUS, shown, never guessed).
FAQ_COUNT_KEYS: tuple[str, ...] = (*REVIEW_STATES, "unresolved", "served", "total")
CODE_DOCUMENT_NOT_ELIGIBLE = "DOCUMENT_NOT_ELIGIBLE"

_FACTS_SQL = """
SELECT d.id, d.status, d.lifecycle_status, d.serving, d.effective_from, d.effective_to,
       d.supersedes_id, d.replace_confirmed, d.row_version, d.uploader_username,
       d.category_id, NULLIF(c.owner_department_slug, '') AS department_slug,
       old.lifecycle_status AS old_lifecycle, (old.id IS NOT NULL) AS old_exists,
       (SELECT count(*) FROM kb_document o JOIN kb_collection oc ON oc.id = o.collection_id
         WHERE oc.tenant_id = %(t)s AND d.supersedes_id IS NOT NULL
           AND o.supersedes_id = d.supersedes_id AND o.id <> d.id
           AND o.replace_confirmed IS NOT NULL
           AND o.lifecycle_status <> ALL(%(terminal)s::text[])) AS other_in_progress,
       EXISTS (SELECT 1 FROM kb_applicability ap WHERE ap.status = 'active'
                 AND ap.subject_kind = 'document' AND ap.subject_id = d.id) AS has_scope
  FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id
  LEFT JOIN kb_category c ON c.id = d.category_id
  LEFT JOIN (kb_document old JOIN kb_collection ocol
             ON ocol.id = old.collection_id AND ocol.tenant_id = %(t)s)
         ON old.id = d.supersedes_id
 WHERE col.tenant_id = %(t)s AND d.id = ANY(%(ids)s::bigint[])
"""


def _counts_sql() -> str:
    from .kb_acl_predicates import document_serving

    return f"""
SELECT f.source_document_id AS document_id, f.status, f.approval_stage_id,
       f.cancel_reason_code, count(*) AS n,
       count(*) FILTER (WHERE f.status = 'published' AND {document_serving('d')}) AS served
  FROM kb_faq f JOIN kb_document d ON d.id = f.source_document_id
 WHERE f.tenant_id = %(t)s AND f.source_document_id = ANY(%(ids)s::bigint[])
 GROUP BY 1, 2, 3, 4
"""


#: In-flight FAQ (the rows a stage still has to act on) for "cần tôi duyệt".
_PENDING_SQL = """
SELECT f.id, f.status, f.approval_stage_id, f.published_at, f.needs_review, f.edited_by,
       f.source_document_id, d.category_id
  FROM kb_faq f JOIN kb_document d ON d.id = f.source_document_id
  LEFT JOIN kb_category c ON c.id = d.category_id
 WHERE f.tenant_id = %(t)s AND f.status = ANY(%(pending)s::text[])
   AND f.approval_stage_id IS NOT NULL
   AND (%(depts)s::text[] IS NULL OR coalesce(c.owner_department_slug, '') = ''
        OR c.owner_department_slug = ANY(%(depts)s::text[]))
"""


def rule_add_faq(doc: dict[str, Any], document_id: int) -> None:
    """BR-18 / UC13: only Chờ hiệu lực / Hiệu lực with processing done (``ready``); a
    pre-lifecycle document is judged by its processing status alone."""
    from .faq_approval import ChainStateError

    lifecycle = doc.get("lifecycle_status")
    if str(doc.get("status") or "") == "ready" and lifecycle in (
            None, V.LIFECYCLE_PENDING_EFFECTIVE, V.LIFECYCLE_EFFECTIVE):
        return
    raise ChainStateError(
        f"Văn bản #{document_id} chưa thêm FAQ được (đang chờ duyệt OCR, đang xử lý, lỗi "
        "hoặc đã ở trạng thái cuối). Chỉ thêm vào văn bản Chờ hiệu lực / Hiệu lực đã xử "
        "lý xong.", code=CODE_DOCUMENT_NOT_ELIGIBLE, status=str(lifecycle or doc.get("status")))


def _offered(rule: Any, *args: Any, **kwargs: Any) -> bool:
    from .faq_approval import ChainStateError

    try:
        rule(*args, **kwargs)
    except (lc.InvalidTransition, PermissionError, ChainStateError, ValueError):
        return False
    return True


def allowed_actions(doc: dict[str, Any], *, level: int, actor: str, today: date,
                    faq_active: int, faq_approved: int, may_add_faq: bool) -> list[str]:
    """The document actions the caller may take — exactly what the endpoints accept.

    ``level`` = 1 / 2 in the document's department (0 = none ⇒ no lifecycle action);
    ``doc`` carries the :data:`_FACTS_SQL` columns; ``faq_active`` / ``faq_approved``
    are the counts UC8 confirm checks; ``may_add_faq`` = the caller passes the FAQ
    create door's who-rule (editor right, department, not admin read-only)."""
    from . import doc_lifecycle_actions as act
    from . import replacement as rp

    out: list[str] = []
    if level:
        checks: list[tuple[str, Any, tuple, dict]] = [
            ("dates", act.rule_dates, (doc, level), {}),
            ("remove", act.rule_remove, (doc, level, actor), {}),
            ("reupload", act.rule_reupload, (doc, level), {}),
            ("ocr_approve", act.rule_ocr_approve, (doc, today), {}),
            ("ocr_reject", act.rule_ocr, (doc,), {}),
            ("ocr_edit", act.rule_ocr, (doc,), {}),
        ]
        out += [name for name, rule, args, kw in checks if _offered(rule, *args, **kw)]
        if _offered(rp.rule_replacement, doc, level, "thay thế"):
            if (_offered(rp.rule_confirm, doc, faq_active, faq_approved)
                    and not (doc.get("old_lifecycle") in lc.ACTIVE_STATES
                             and int(doc.get("other_in_progress") or 0))):
                out.append("replacement_confirm")
            if _offered(rp.rule_reject, doc, doc.get("old_lifecycle"),
                        old_exists=bool(doc.get("old_exists"))):
                out.append("replacement_reject")
    # the create door also refuses a document without applicability (its FAQ could never
    # be answered — ``_kb_faq_db._document_scopes``)
    if may_add_faq and doc.get("has_scope") and _offered(rule_add_faq, doc, int(doc["id"])):
        out.append("add_faq")
    return [a for a in DOC_ACTIONS if a in out]


def _scope(conn: Any, tenant_id: str, *, actor: str, roles: Sequence[str],
           department: str | None) -> tuple[str, ...] | None:
    from . import department_access as access

    try:
        return access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                  department=department)
    except access.DepartmentDenied:
        return None


def _may_add(conn: Any, tenant_id: str, category_id: Any,
             scoped: tuple[str, ...] | None) -> bool:
    """``_kb_faq_db.create_manual``'s who-rule: department scope + not admin read-only
    under a resolvable chain."""
    from .approval_chain import CODE_ADMIN_READ_ONLY, ChainStateError, refusal_code, resolve_chain

    if scoped is None:
        return False
    try:
        chain = resolve_chain(conn, tenant_id, category_id=category_id).require()
    except ChainStateError:
        return False
    return not (chain and refusal_code(chain, scoped) == CODE_ADMIN_READ_ONLY)


def _chain_of(conn: Any, tenant_id: str, category_id: Any) -> tuple | None:
    from .approval_chain import ChainStateError, resolve_chain

    try:
        return resolve_chain(conn, tenant_id, category_id=category_id).require()
    except ChainStateError:
        return None


def faq_counts(conn: Any, tenant_id: str, docs: dict[int, dict[str, Any]]) -> dict[int, dict]:
    """``{document_id: {open, pending, approved, cancelled, removed, blocked, unresolved,
    served, total}}`` for every id of ``docs`` (rows carrying ``category_id``) — ONE query."""
    out = {i: dict.fromkeys(FAQ_COUNT_KEYS, 0) for i in docs}
    if not docs:
        return out
    with conn.cursor() as cur:
        cur.execute(_counts_sql(), {"t": tenant_id, "ids": sorted(docs)})
        groups = cur.fetchall()
    chains: dict[Any, tuple | None] = {}
    for g in groups:
        doc_id = int(g["document_id"])
        cat = docs[doc_id].get("category_id")
        if cat not in chains:
            chains[cat] = _chain_of(conn, tenant_id, cat)
        state = review_state({"status": g["status"], "approval_stage_id": g["approval_stage_id"],
                              "cancel_reason_code": g["cancel_reason_code"]}, chains[cat])
        bucket = out[doc_id]
        bucket[state or "unresolved"] += int(g["n"])
        bucket["served"] += int(g["served"])
        bucket["total"] += int(g["n"])
    return out


def stamp_documents(conn: Any, tenant_id: str, rows: list[dict[str, Any]], *, actor: str,
                    roles: Sequence[str], is_editor: bool) -> list[dict[str, Any]]:
    """Add ``allowed_actions`` + ``faq_counts`` to each document row (list or detail):
    two queries for the page + one chain / department scope per category / department."""
    ids = sorted({int(r["id"]) for r in rows})
    if not ids:
        return rows
    with conn.cursor() as cur:
        cur.execute(_FACTS_SQL, {"t": tenant_id, "ids": ids,
                                 "terminal": list(V.DOC_LIFECYCLE_TERMINAL)})
        facts = {int(r["id"]): dict(r) for r in cur.fetchall()}
    counts = faq_counts(conn, tenant_id, facts)
    today = lc.db_today(conn)
    scopes: dict[Any, tuple[str, ...] | None] = {}
    adds: dict[Any, bool] = {}
    from .department_access import LEVEL_RANK

    for row in rows:
        doc = facts.get(int(row["id"]))
        if doc is None:
            continue
        dept = doc["department_slug"]
        if dept not in scopes:
            scopes[dept] = _scope(conn, tenant_id, actor=actor, roles=roles, department=dept)
        scoped = scopes[dept]
        level = max((LEVEL_RANK[r] for r in scoped or () if r in LEVEL_RANK), default=0)
        key = (dept, doc["category_id"])
        if key not in adds:
            adds[key] = is_editor and _may_add(conn, tenant_id, doc["category_id"], scoped)
        c = counts[int(row["id"])]
        active = c["open"] + c["pending"] + c["approved"] + c["unresolved"]
        row["faq_counts"] = c
        row["allowed_actions"] = allowed_actions(
            doc, level=level, actor=actor, today=today, faq_active=active,
            faq_approved=c["approved"], may_add_faq=adds[key])
    return rows


def documents_needing_review(conn: Any, tenant_id: str, *, actor: str,
                             roles: Sequence[str], is_editor: bool) -> list[int]:
    """Documents holding at least one FAQ this caller may ``approve`` now — the SAME
    verdict ``GET /kb/faq`` stamps (:func:`faq_actions.actions_for_rows`), over every
    in-flight FAQ of the caller's departments (no page cap: a capped scan would hide
    documents silently)."""
    from . import department_access as access
    from .faq_actions import actions_for_rows

    if not is_editor:
        return []
    departments = access.visible_departments(conn, tenant_id, actor=actor, roles=roles)
    with conn.cursor() as cur:
        cur.execute(_PENDING_SQL, {
            "t": tenant_id, "pending": list(access.IN_CHAIN_STATUSES),
            "depts": None if departments is None else sorted(departments)})
        rows = [dict(r) for r in cur.fetchall()]
    actions_for_rows(conn, tenant_id, rows, actor=actor, roles=roles, is_editor=True)
    return sorted({int(r["source_document_id"]) for r in rows
                   if "approve" in (r.get("allowed_actions") or ())})


__all__ = [
    "CODE_DOCUMENT_NOT_ELIGIBLE", "DOC_ACTIONS", "FAQ_COUNT_KEYS", "allowed_actions",
    "documents_needing_review", "faq_counts", "rule_add_faq", "stamp_documents",
]
