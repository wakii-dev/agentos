"""Document READ SQL for the KB admin routes (spec ``kb-feedback-wave`` R-1/R-7/R-10/R-12).

Split out of ``_kb_db.py`` when that module reached its 500-LOC budget, same
precedent as ``_kb_jobs_db``: one cohesive slice (project a document, search the
store, read what ingest extracted) and **not** a second access path — ``_kb_db``
re-exports every function here, so callers keep reaching them as
``kbdb.list_documents`` / ``kbdb.get_document`` and no route changed.

One WRITE lives here too: :func:`create_link_only_document` (R-17 branch b). It is
the only document creation that has no ingest to run — there are no bytes, so no
workflow, no object key, nothing for the activity to do — and it still goes through
``doc_ingest.insert_document`` / ``write_audience`` / ``write_applicability``, the
same doors ingest uses, rather than its own INSERT. It is NOT re-exported through
``_kb_db`` (that facade carries the document READS): its one caller,
``routes_kb_doc_link``, imports this module directly.

Same contracts as the rest of the KB DB layer: every query parameterized, every
query tenant-scoped by the verified ``chain`` claim, never by a body/query field.

Two tenant rules live here and they are deliberately different:

* **admin reads = ONE tenant** (``list_documents``, ``get_document``, the content
  and dependents reads): ADR-0067 R-4 — a subsidiary's admin screens show only what
  that subsidiary owns and may edit;
* **the citation read = the VISIBLE set** (:func:`visible_document`): ADR-0067 R-1,
  reads widen to active ancestors, through ``tenant_scope.visible_tenants``. That is
  the BUG-FRT-SRC fix (R-1): a holding-company (``frt``) document is retrieved and
  cited for an FPTShop employee, so the endpoint behind that citation link must
  resolve it too — while the object key is still validated against the tenant that
  OWNS the document, never the reader's.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from services.runtime.knowledge.business_date import BUSINESS_DATE_SQL
from services.runtime.knowledge.kb_acl_predicates import row_active

#: Admin views show what is served: ETL-retired rows are excluded (AD-S4-3/AD-S4-5).
_ACTIVE_CH, _ACTIVE_S = row_active("ch"), row_active("s")

logger = logging.getLogger("agentos.api.kb")

#: Columns every document read projects. ``provenance`` is part of the contract the
#: admin UI consumes (``'ocr'`` ⇒ the "chữ do OCR" marker beside the status badge,
#: `ui-v2/src/components/kb/DocumentsTable.tsx`); without it that marker is dead copy
#: that can never render (spec ``kb-ocr-scanned-pdf`` R-7 / T-8). ``allow_download``
#: / ``external_url`` / ``category_id`` are the ``kb-feedback-wave`` additions (R-5,
#: AD-2, R-12); ``category_slug`` / ``category_label`` come along so a list row can
#: show the business category without a second request per document.
DOC_COLS = (
    "d.id, d.doc_code, d.title, d.status, d.effective_from, d.effective_to, "
    "d.object_key, d.mime_type, d.error_code, d.owner_contact, d.supersedes_id, "
    "d.version, d.provenance, d.allow_download, d.external_url, d.category_id, "
    "cat.slug AS category_slug, cat.label AS category_label, "
    "d.created_at, d.updated_at, col.name AS collection_name, "
    # spec kb-doc-faq-lifecycle (D-1, R-21, D-12): the lifecycle axis + concurrency token
    "d.lifecycle_status, d.serving, d.serving_since, d.empty_faq_since, d.ai_no_faq, "
    "d.uploader_username, d.file_revision, d.replace_confirmed, d.row_version, "
    "d.display_code, NULLIF(cat.owner_department_slug, '') AS department_slug"
)

DOC_EXTRAS = f"""
    (SELECT coalesce(json_agg(json_build_object('kind', a.kind, 'value', a.value)
                              ORDER BY a.kind, a.value), '[]'::json)
       FROM kb_document_audience a WHERE a.document_id = d.id
        AND {row_active('a')}) AS audience,
    (SELECT coalesce(json_agg(json_build_object('id', s.id, 'label', s.label)
                              ORDER BY s.id), '[]'::json)
       FROM kb_applicability ap JOIN kb_scope s ON s.id = ap.scope_id
      WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scopes,
    (SELECT count(*) FROM kb_chunk ch WHERE ch.document_id = d.id
        AND {row_active('ch')}) AS chunk_count
"""

#: ``kb_category`` is joined LEFT: a document without a category must still be
#: listed (the column is additive, R-12), and an INNER join would silently drop
#: every pre-existing row from the admin screen.
DOC_FROM = (
    "FROM kb_document d JOIN kb_collection col ON col.id = d.collection_id "
    "LEFT JOIN kb_category cat ON cat.id = d.category_id"
)

#: ``?effective=`` vocabulary (R-10). Evaluated in SQL against the BR-08 business date —
#: the same comparison the retrieval gate makes.
EFFECTIVE_FILTERS = ("current", "expired", "future")

_TODAY = BUSINESS_DATE_SQL
_EFFECTIVE_SQL = {
    "current": (f"(d.effective_from IS NULL OR d.effective_from <= {_TODAY}) "
                f"AND (d.effective_to IS NULL OR d.effective_to >= {_TODAY})"),
    "expired": f"(d.effective_to IS NOT NULL AND d.effective_to < {_TODAY})",
    "future": f"(d.effective_from IS NOT NULL AND d.effective_from > {_TODAY})",
}

#: ``?q=`` (R-7 "chọn văn bản thay thế bằng ô tìm", R-10 "tìm theo ID / mã hiệu /
#: tên"). Diacritic-insensitive on BOTH sides through ``kb_unaccent`` — the same
#: IMMUTABLE folding function the retrieval lexical leg uses, so "quyet dinh" finds
#: "Quyết định" exactly as a chat question would. ``q_id`` is only non-NULL when the
#: needle is all digits, and it is an EXACT id match: an admin pasting "41" means
#: document 41, while a doc_code that merely contains 41 still matches via the LIKE.
_SEARCH_SQL = """
    (%(q)s::text IS NULL
     OR (%(q_id)s::bigint IS NOT NULL AND d.id = %(q_id)s::bigint)
     OR kb_unaccent(lower(coalesce(d.doc_code, ''))) LIKE
        '%%' || kb_unaccent(lower(%(q)s::text)) || '%%'
     OR kb_unaccent(lower(coalesce(d.title, ''))) LIKE
        '%%' || kb_unaccent(lower(%(q)s::text)) || '%%')
"""

#: Section page size + ceiling for the extracted-content reader (R-10). Smaller than
#: the row-list page because each row carries the full text of a section.
CONTENT_LIMIT = 50
MAX_CONTENT_LIMIT = 200


def _page(limit: Any, *, maximum: int | None = None) -> int:
    # Imported inside the function: ``_kb_db`` re-exports this module's functions, so
    # a module-level import back into it would be a cycle that breaks whenever this
    # module is imported first (same pattern as ``_kb_jobs_db``).
    from ._kb_db import MAX_LIST_LIMIT, clamp_limit

    return clamp_limit(limit, maximum=maximum or MAX_LIST_LIMIT)


def _offset(offset: Any) -> int:
    """Non-negative, bounded offset (bad input → 0, never a negative OFFSET)."""
    try:
        return max(0, min(int(offset), 100_000))
    except (TypeError, ValueError):
        return 0


def _filters(
    tenant_id: str, *, status: str | None, q: str | None, scope_id: int | None,
    category_id: int | None, effective: str | None, lifecycle: dict | None = None,
) -> tuple[str, dict[str, Any]]:
    """``(WHERE …, params)`` shared by the page read and its ``total`` count.

    ONE builder on purpose: a count whose predicate drifted from the page's would
    paginate the admin through a total that does not exist — the page would run out
    before the last page, or hide rows behind a page that is never offered.

    Every filter is optional and combines with AND. An unknown ``effective`` value
    raises ``ValueError`` (the route answers 422) rather than being ignored: a filter
    that silently does nothing shows the admin a list they believe is filtered.
    """
    window = (effective or "").strip() or None
    if window and window not in EFFECTIVE_FILTERS:
        raise ValueError(f"effective phải thuộc {list(EFFECTIVE_FILTERS)}")
    needle = (q or "").strip() or None
    clauses = [
        "col.tenant_id = %(tenant)s",
        "(%(status)s::text IS NULL OR d.status = %(status)s::text)",
        "(%(category)s::bigint IS NULL OR d.category_id = %(category)s::bigint)",
        _SEARCH_SQL,
        "(%(scope)s::bigint IS NULL OR EXISTS ("
        "   SELECT 1 FROM kb_applicability ap WHERE ap.status = 'active' AND ap.subject_kind = 'document'"
        "     AND ap.subject_id = d.id AND ap.scope_id = %(scope)s::bigint))",
    ]
    if window:
        clauses.append(_EFFECTIVE_SQL[window])
    from ._kb_doc_list import lifecycle_clauses   # spec kb-doc-faq-lifecycle R-20 filters

    extra, extra_params = lifecycle_clauses(lifecycle)
    clauses += extra
    params = {**extra_params,
        "tenant": tenant_id, "status": (status or "").strip() or None, "q": needle,
        # Digits-only needle ⇒ also try an EXACT id match. Guarded against a needle
        # too large for ``bigint`` (an admin pasting a 30-digit string must not turn
        # into a numeric-overflow 500 — it simply has no id match and falls through
        # to the LIKE legs).
        "q_id": int(needle) if needle and needle.isdigit()
        and int(needle) <= 9_223_372_036_854_775_807 else None,
        "scope": int(scope_id) if scope_id else None,
        "category": int(category_id) if category_id else None,
    }
    return " AND ".join(clauses), params


def list_documents(
    conn: Any, tenant_id: str, *, status: str | None = None, q: str | None = None,
    scope_id: int | None = None, category_id: int | None = None,
    effective: str | None = None, limit: int | None = None, offset: int = 0,
    lifecycle: dict | None = None,
) -> list[dict[str, Any]]:
    """Admin listing + search/filters (R-02 history view, R-7, R-10).

    Ordered newest-touched first, with ``d.id`` as the tie-break so the order is
    TOTAL: two documents updated in the same transaction share ``updated_at``, and
    without the tie-break a row could appear on two pages (or on none) as Postgres
    is free to re-order equal keys between the two queries.
    """
    from ._kb_db import LIST_LIMIT

    where, params = _filters(tenant_id, status=status, q=q, scope_id=scope_id,
                             category_id=category_id, effective=effective, lifecycle=lifecycle)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {DOC_COLS}, {DOC_EXTRAS} {DOC_FROM} WHERE {where} "
            "ORDER BY d.updated_at DESC, d.id DESC LIMIT %(limit)s OFFSET %(offset)s",
            {**params, "limit": _page(limit if limit is not None else LIST_LIMIT),
             "offset": _offset(offset)},
        )
        return [dict(r) for r in cur.fetchall()]


def count_documents(
    conn: Any, tenant_id: str, *, status: str | None = None, q: str | None = None,
    scope_id: int | None = None, category_id: int | None = None,
    effective: str | None = None, lifecycle: dict | None = None,
) -> int:
    """How many documents match the SAME filters — the ``total`` of the page read."""
    where, params = _filters(tenant_id, status=status, q=q, scope_id=scope_id,
                             category_id=category_id, effective=effective, lifecycle=lifecycle)
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) AS total {DOC_FROM} WHERE {where}", params)
        row = cur.fetchone()
    return int(row["total"]) if row else 0


def get_document(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any] | None:
    """One document owned by THIS tenant (admin surface, ADR-0067 R-4)."""
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {DOC_COLS}, {DOC_EXTRAS} {DOC_FROM} "
            "WHERE d.id = %s AND col.tenant_id = %s",
            (int(document_id), tenant_id),
        )
        row = cur.fetchone()
    if row is None:
        return None
    from services.runtime.knowledge.replacement import warnings_for

    # R-22 layer 1: same file / same doc code as an open document — a warning that
    # suggests "Văn bản thay thế", never a refusal (the upload itself is asynchronous).
    return {**dict(row), "duplicate_warnings": warnings_for(conn, tenant_id, document_id)}


def visible_document(
    conn: Any, tenant_id: str, document_id: int,
) -> dict[str, Any] | None:
    """One document the reader may READ — own tenant or an active ancestor (R-1).

    The row carries ``tenant_id`` = the tenant that OWNS the document, which the
    caller MUST use to validate the object key: validating against the *reader's*
    tenant is BUG-FRT-SRC — every holding-company document failed
    ``validate_kb_object_key`` for a subsidiary employee and the citation link
    answered 404, because the key is ``kb/frt/…`` while the reader is ``fptshop``.

    Widening stops here: the admin reads above keep a single tenant, so a subsidiary
    can read an ``frt`` original but can never edit, archive or re-scope it (R-3/R-4).
    """
    from services.runtime.knowledge.tenant_scope import visible_tenants

    tenants = visible_tenants(conn, tenant_id)
    with conn.cursor() as cur:
        cur.execute(
            f"SELECT {DOC_COLS}, col.tenant_id AS tenant_id, {DOC_EXTRAS} {DOC_FROM} "
            "WHERE d.id = %s AND col.tenant_id = ANY(%s::text[])",
            (int(document_id), tenants),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def document_sections(
    conn: Any, tenant_id: str, document_id: int, *,
    limit: int | None = None, offset: int = 0,
) -> dict[str, Any]:
    """The text ingest EXTRACTED, by section — the "xem nội dung đã trích" read (R-10).

    Reads ``kb_chunk.text`` rather than ``kb_document.content``: the chunks are what
    retrieval can actually quote (post-parse, post-redaction), so this screen shows
    the admin the same words the assistant can cite — "why did it answer that?" is
    answerable from here.

    ``chunk_total`` is the document's full chunk count and the per-section counts sum
    to it on a healthy document. It is returned on purpose: a chunk whose
    ``section_id`` never landed would be invisible in a section-driven view, and a
    reader comparing the two numbers can SEE that rather than silently reading a
    partial document.
    """
    page, start = _page(limit if limit is not None else CONTENT_LIMIT,
                        maximum=MAX_CONTENT_LIMIT), _offset(offset)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS total, "
            "       (SELECT count(*) FROM kb_chunk ch WHERE ch.document_id = s.document_id"
            f"          AND {_ACTIVE_CH}) AS chunk_total "
            "FROM kb_section s WHERE s.document_id = %s AND s.tenant_id = %s "
            f"  AND {_ACTIVE_S} GROUP BY s.document_id",
            (int(document_id), tenant_id),
        )
        head = cur.fetchone()
        cur.execute(
            "SELECT s.id AS section_id, s.section_path, s.ord, "
            "       (SELECT count(*) FROM kb_chunk ch WHERE ch.section_id = s.id"
            f"          AND {_ACTIVE_CH}) AS chunk_count, "
            "       (SELECT string_agg(ch.text, E'\\n\\n' ORDER BY ch.ord, ch.id) "
            f"          FROM kb_chunk ch WHERE ch.section_id = s.id AND {_ACTIVE_CH}) AS text "
            "FROM kb_section s WHERE s.document_id = %s AND s.tenant_id = %s "
            f"  AND {_ACTIVE_S} ORDER BY s.ord, s.id LIMIT %s OFFSET %s",
            (int(document_id), tenant_id, page, start),
        )
        sections = [{**dict(r), "text": r["text"] or ""} for r in cur.fetchall()]
    return {"sections": sections, "count": len(sections), "limit": page,
            "offset": start, "total": int(head["total"]) if head else 0,
            "chunk_total": int(head["chunk_total"]) if head else 0}


def processing_detail(
    conn: Any, tenant_id: str, document_id: int,
) -> dict[str, Any]:
    """What ingest produced for ``document_id`` — partial vs complete (R-10, #6).

    ``status`` alone cannot answer "was this processed?": a ``ready`` document with
    zero chunks is an empty parse, and a document with chunks but no FAQ is extracted
    but not yet mined. The numbers are returned raw, with no verdict attached — the
    screen decides what to call "một phần" so the wording can change without a
    backend release.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM kb_chunk ch WHERE ch.document_id = d.id"
            f"          AND {_ACTIVE_CH}) AS chunk_count, "
            "       (SELECT count(*) FROM kb_section s WHERE s.document_id = d.id "
            f"          AND s.tenant_id = %(tenant)s AND {_ACTIVE_S}) AS section_count, "
            "       d.provenance, d.status, "
            "       (SELECT count(*) FROM kb_faq f WHERE f.source_document_id = d.id "
            "          AND f.tenant_id = %(tenant)s) AS faq_total, "
            "       (SELECT count(*) FROM kb_faq f WHERE f.source_document_id = d.id "
            "          AND f.tenant_id = %(tenant)s AND f.status = 'published')"
            "         AS faq_published, "
            "       (SELECT count(*) FROM kb_faq f WHERE f.source_document_id = d.id "
            "          AND f.tenant_id = %(tenant)s AND f.status = 'candidate')"
            "         AS faq_candidate "
            f"{DOC_FROM} WHERE d.id = %(doc)s AND col.tenant_id = %(tenant)s",
            {"doc": int(document_id), "tenant": tenant_id},
        )
        row = cur.fetchone()
    if row is None:
        return {}
    detail = dict(row)
    for key in ("chunk_count", "section_count", "faq_total", "faq_published",
                "faq_candidate"):
        detail[key] = int(detail[key] or 0)
    return detail


def document_dependents(
    conn: Any, tenant_id: str, document_id: int,
) -> dict[str, Any]:
    """What would be RETRACTED if this document left service (R-2, #14).

    Powers the confirmation box before archiving/replacing ("sẽ rút N câu hỏi đáp"),
    so it must count exactly what
    :func:`~services.runtime.knowledge.supersede_cascade.retract_derived_for` acts
    on: ``published`` FAQ rows, and facts in ``published``/``candidate`` reached
    through their section. Counting anything else would promise the admin a number
    the retraction does not deliver.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM kb_faq f WHERE f.tenant_id = %(tenant)s "
            "          AND f.source_document_id = %(doc)s AND f.status = 'published')"
            "         AS faq_published, "
            "       (SELECT count(*) FROM kb_faq f WHERE f.tenant_id = %(tenant)s "
            "          AND f.source_document_id = %(doc)s) AS faq_total, "
            "       (SELECT count(*) FROM kb_fact ft "
            "          JOIN kb_section s ON s.id = ft.section_id "
            "         WHERE ft.tenant_id = %(tenant)s AND s.document_id = %(doc)s "
            "           AND ft.status IN ('published', 'candidate')) AS facts",
            {"doc": int(document_id), "tenant": tenant_id},
        )
        row = cur.fetchone()
    return {k: int(v) for k, v in dict(row).items()}


def document_audience_allows(
    document: dict[str, Any], groups: Any, roles: Any,
) -> bool:
    """Audience check for the ``kb.read`` source path (R-03, fail-closed).

    The retrieval SQL enforces this for chat; the source endpoint is a SECOND door
    onto the same content, so it re-checks here rather than trusting that the caller
    got the id from a citation they were allowed to see. Zero audience rows ⇒ False.
    """
    group_set, role_set = set(groups or ()), set(roles or ())
    for entry in document.get("audience") or ():
        kind, value = entry.get("kind"), entry.get("value") or ""
        if kind == "all":
            return True
        if kind == "group" and value in group_set:
            return True
        if kind == "role" and value in role_set:
            return True
    return False


def assert_category_assignable(
    conn: Any, tenant_id: str, category_id: int | None,
) -> None:
    """Fail-closed: a document may only carry a SHARED or OWN-tenant category (R-12).

    ``kb_document`` has no ``tenant_id`` of its own (the tenant comes through
    ``collection_id → kb_collection.tenant_id``), so the ``category_id`` foreign key
    cannot express "same tenant" and a cross-tenant assignment is only catchable
    here (stage-0 handoff, AD-10). Raises ``ValueError``; the route answers 422.
    """
    if not category_id:
        return
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_category WHERE id = %s "
            "AND (tenant_id IS NULL OR tenant_id = %s) AND status = 'active'",
            (int(category_id), tenant_id),
        )
        if cur.fetchone() is None:
            raise ValueError(f"danh mục không hợp lệ: {int(category_id)}")


def create_link_only_document(
    conn: Any, tenant_id: str, *, external_url: str, title: str,
    collection_name: str, doc_code: str | None = None,
    audience: Sequence[tuple[str, str]] = (), scope_ids: Sequence[int] = (),
    effective_from: Any = None, effective_to: Any = None,
    owner_contact: str | None = None, category_id: int | None = None,
    error_code: str | None = None, created_by: str = "",
) -> dict[str, Any]:
    """R-17 branch (b): a document that is a QMS LINK, with no content to answer from.

    The honest shape of "chính sách nằm trên QMS, không tải về được": the row exists
    so HR can find and manage it, carries the deep link, and is ``status='link_only'``
    — which is NOT ``ready``, so the retrieval predicate (``d.status = 'ready'`` in
    ``knowledge/hybrid`` and ``ai/kb_answer_router``) holds it out of every answer by
    construction. No new retrieval filter, the same mechanism ``ocr_review`` uses;
    and the paired DB CHECK (``kb_document_link_only_url_chk``) makes a link-only row
    without a link impossible rather than merely unlikely.

    The INSERT itself is ``doc_ingest.insert_document`` — the one place kb_document
    rows are created — followed by the status/link UPDATE in the SAME transaction, so
    there is no second column list to drift. ``hash`` is the hash OF THE URL (there
    is no content), which makes re-adding the same link detectable by the existing
    ``doc_ingest.find_duplicate`` instead of silently stacking rows.

    Returns the projected document row. Raises ``ValueError`` for an unassignable
    category (the route answers 422).
    """
    import hashlib

    from services.runtime.knowledge import doc_ingest
    from services.runtime.knowledge.ingest import KnowledgeIngestor

    assert_category_assignable(conn, tenant_id, category_id)
    collection_id = KnowledgeIngestor(conn, tenant_id).ensure_collection(
        collection_name or "policy")
    url_hash = hashlib.sha256(external_url.encode()).hexdigest()[:32]
    document_id = doc_ingest.insert_document(
        conn, collection_id, content="", content_hash=url_hash, title=title,
        doc_code=doc_code or None, mime_type=None, object_key=None,
        effective_from=effective_from, effective_to=effective_to,
        owner_contact=owner_contact or None, supersedes_id=None, source_id=None,
        external_id=None, source_uri=external_url,
    )
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET status = 'link_only', external_url = %s, "
            "error_code = %s, category_id = %s, updated_at = NOW() WHERE id = %s",
            (external_url, error_code, int(category_id) if category_id else None,
             document_id),
        )
    doc_ingest.write_audience(conn, document_id, tenant_id, list(audience))
    doc_ingest.write_applicability(conn, document_id, tenant_id, list(scope_ids))
    conn.commit()
    logger.info("kb link-only document created tenant=%s id=%s url=%s reason=%s "
                "actor=%s", tenant_id, document_id, external_url, error_code,
                created_by)
    return get_document(conn, tenant_id, document_id) or {}


def audit_admin_write(tenant_id: str, actor: str, event_type: str,
                      payload: dict[str, Any]) -> None:
    """KB admin write → ``audit_events`` (the v3 admin-write trail, same door as the
    approval-chain writes in ``_kb_faq_http``). Called AFTER the write commits; not
    best-effort — an audit failure surfaces instead of an unaudited 200."""
    from .app import get_store

    get_store().audit(event_type=event_type, actor=actor, tenant_id=tenant_id,
                      payload=payload)


__all__ = [
    "CONTENT_LIMIT", "DOC_COLS", "DOC_EXTRAS", "DOC_FROM", "EFFECTIVE_FILTERS",
    "MAX_CONTENT_LIMIT", "assert_category_assignable", "audit_admin_write", "count_documents",
    "create_link_only_document", "document_audience_allows", "document_dependents",
    "document_sections", "get_document", "list_documents", "processing_detail",
    "visible_document",
]
