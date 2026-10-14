"""Supersede by the date WRITTEN IN THE DOCUMENT (spec R-27, T-20; ADR-0054).

The rule, verbatim from ADR-0054 (amendment B 2026-10-08): two documents that cover
the same thing (same ``doc_code`` = mã gốc) for the same applicability scope are
ordered by the **in-document** date — ``effective`` if the text states one, else
``issued``. The later one supersedes the earlier one.

Three properties this module exists to guarantee:

1. **Upload order is irrelevant.** Uploading an OLDER version after a newer one does
   not revive it: the newly ingested document is the one marked ``superseded``. There
   is no ``created_at`` / upload-time comparison anywhere in this file — that was the
   bug class ADR-0054 set out to kill.
2. **No date ⇒ no supersede.** A missing in-document date on *either* side, or two
   equal dates, is a genuine ambiguity. We file a ``kb_conflict`` (kind
   ``doc_date``) and leave BOTH documents alone; a human decides. Guessing here would
   silently retire a live policy.
3. **Scope must match exactly.** "Same scope" means the two documents carry an
   identical set of ``kb_applicability`` scope ids. A document for ICT never
   supersedes one for Điện máy, and a tenant-wide document never supersedes a
   BU-specific one (there is no "more specific wins" rule — ADR-0054 A1).

:func:`services.runtime.knowledge.doc_ingest.supersede_previous` stays the path for
the two *explicit* grounds (operator-chosen ``supersedes_id``, same source record
re-ingested). This module is the third, date-based ground and runs after it.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: ``kb_conflict.kind`` used for the "cannot order these two versions" case.
CONFLICT_KIND_DOC_DATE = "doc_date"

#: Reason codes returned in :func:`apply_date_supersede`'s ``skipped`` list and
#: written to ``kb_conflict.detail``. Bounded vocabulary (metric labels / UI copy).
REASON_NO_DOC_CODE = "no_doc_code"
REASON_SCOPE_DIFFERS = "scope_differs"
REASON_MISSING_DATE = "missing_doc_date"
REASON_EQUAL_DATE = "equal_doc_date"

_PEER_SQL = """
    SELECT d.id, d.doc_date, d.doc_date_kind, d.status, d.title,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scope_ids
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE c.tenant_id = %(tenant)s
      AND d.doc_code = %(doc_code)s
      AND d.id <> %(doc_id)s
      AND d.status = 'ready'
    ORDER BY d.id
"""

_SELF_SQL = """
    SELECT d.id, d.doc_code, d.doc_date, d.doc_date_kind, d.status,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scope_ids
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE c.tenant_id = %(tenant)s AND d.id = %(doc_id)s
"""


def _scope_key(row: dict[str, Any]) -> tuple[int, ...]:
    return tuple(sorted(int(s) for s in (row.get("scope_ids") or [])))


def _evict_answer_cache(tenant_id: str, document_ids: Any) -> None:
    """R-3 (spec ``llm-cache-and-serving``): drop any verified-answer cache entry
    that cited one of these documents, the moment the document leaves service
    (superseded) or becomes contested (``kb_conflict``). Best-effort — a cache
    cleanup fault must NEVER fail a supersede/conflict write, and the answer-cache
    read already revalidates source versions, so a missed evict costs at most one
    recompute, never a stale answer."""
    try:
        from services.runtime.ai.answer_cache import evict_documents

        evict_documents(tenant_id, [int(d) for d in document_ids if d is not None])
    except Exception:  # noqa: BLE001 — invalidation is best-effort
        logger.debug("answer-cache evict skipped for %s", document_ids, exc_info=True)


def _mark_superseded(conn: Any, tenant_id: str, document_id: int,
                     *, supersedes_id: int | None = None) -> bool:
    """Flip one ``ready`` document to ``superseded`` (tenant-scoped). Idempotent."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document d SET status = 'superseded', "
            "    supersedes_id = COALESCE(%(sup)s, d.supersedes_id), updated_at = NOW() "
            "WHERE d.id = %(doc_id)s AND d.status = 'ready' "
            "  AND EXISTS (SELECT 1 FROM kb_collection c "
            "              WHERE c.id = d.collection_id AND c.tenant_id = %(tenant)s) "
            "RETURNING d.id",
            {"doc_id": int(document_id), "tenant": tenant_id,
             "sup": int(supersedes_id) if supersedes_id else None},
        )
        return cur.fetchone() is not None


def record_doc_date_conflict(
    conn: Any, tenant_id: str, *, doc_code: str, left_id: int, right_id: int,
    reason: str, detail: str, scope_id: int | None = None,
) -> int:
    """File (or refresh) a ``kb_conflict`` row for an unorderable version pair.

    The pair is normalised (smaller id first) so re-ingesting either side hits the
    same row instead of creating a mirror duplicate. An already-``resolved`` row is
    NOT reopened — an admin's decision stands until the source documents change in a
    way that produces a different pair.
    """
    a, b = sorted((int(left_id), int(right_id)))
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_conflict (tenant_id, scope_id, attribute, subject_a, "
            "    subject_b, kind, detail) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (tenant_id, attribute, subject_a, subject_b) DO UPDATE "
            "    SET detail = EXCLUDED.detail, kind = EXCLUDED.kind "
            "RETURNING id",
            (tenant_id, scope_id, f"doc_code:{doc_code}", f"document:{a}",
             f"document:{b}", CONFLICT_KIND_DOC_DATE, f"{reason}: {detail}"[:500]),
        )
        conflict_id = int(cur.fetchone()["id"])
    # R-3: both documents are now covered by an OPEN conflict, so the conflict gate
    # (``conflict_gate.blocking_conflicts``) will refuse to answer from either —
    # any cached answer that cited one must go too.
    _evict_answer_cache(tenant_id, (a, b))
    return conflict_id


def apply_date_supersede(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any]:
    """Order ``document_id`` against its same-code, same-scope peers by doc date.

    Returns ``{superseded_ids, self_superseded, conflict_ids, skipped}`` where
    ``skipped`` is a list of ``{document_id, reason}`` for peers that were compared
    but deliberately left alone. Caller commits.

    Never raises on "nothing to do": a document with no ``doc_code`` or no peer is a
    perfectly normal first version.
    """
    with conn.cursor() as cur:
        cur.execute(_SELF_SQL, {"tenant": tenant_id, "doc_id": int(document_id)})
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"document {document_id} không thuộc tenant {tenant_id!r}")
    new = dict(row)
    out: dict[str, Any] = {"superseded_ids": [], "self_superseded": False,
                           "conflict_ids": [], "skipped": []}
    doc_code = str(new.get("doc_code") or "").strip()
    if not doc_code:
        out["skipped"].append({"document_id": int(document_id),
                               "reason": REASON_NO_DOC_CODE})
        return out

    new_scope = _scope_key(new)
    new_date = new.get("doc_date")
    with conn.cursor() as cur:
        cur.execute(_PEER_SQL, {"tenant": tenant_id, "doc_code": doc_code,
                                "doc_id": int(document_id)})
        peers = [dict(r) for r in cur.fetchall()]

    for peer in peers:
        peer_id = int(peer["id"])
        if _scope_key(peer) != new_scope:
            out["skipped"].append({"document_id": peer_id, "reason": REASON_SCOPE_DIFFERS})
            continue
        peer_date = peer.get("doc_date")
        if new_date is None or peer_date is None:
            which = "văn bản mới" if new_date is None else f"văn bản #{peer_id}"
            out["conflict_ids"].append(record_doc_date_conflict(
                conn, tenant_id, doc_code=doc_code, left_id=document_id,
                right_id=peer_id, reason=REASON_MISSING_DATE,
                detail=f"không trích được ngày trong {which}; không tự thay thế",
                scope_id=new_scope[0] if new_scope else None))
            out["skipped"].append({"document_id": peer_id, "reason": REASON_MISSING_DATE})
            continue
        if new_date == peer_date:
            out["conflict_ids"].append(record_doc_date_conflict(
                conn, tenant_id, doc_code=doc_code, left_id=document_id,
                right_id=peer_id, reason=REASON_EQUAL_DATE,
                detail=f"hai bản cùng ngày {new_date.isoformat()}; không tự thay thế",
                scope_id=new_scope[0] if new_scope else None))
            out["skipped"].append({"document_id": peer_id, "reason": REASON_EQUAL_DATE})
            continue
        if new_date > peer_date:
            if _mark_superseded(conn, tenant_id, peer_id):
                out["superseded_ids"].append(peer_id)
        else:
            # The newly ingested document is the OLDER one — it is retired on arrival
            # and the live newer version is untouched (upload order is irrelevant).
            if _mark_superseded(conn, tenant_id, document_id, supersedes_id=None):
                out["self_superseded"] = True

    if out["superseded_ids"]:
        # Point the survivor at ONE predecessor only when the link is unambiguous;
        # `supersedes_id` is a single column and must not encode a guess.
        if len(out["superseded_ids"]) == 1 and not out["self_superseded"]:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE kb_document SET supersedes_id = %s, updated_at = NOW() "
                    "WHERE id = %s AND supersedes_id IS NULL",
                    (out["superseded_ids"][0], int(document_id)))
        logger.info("kb date-supersede tenant=%s doc=%s retired=%s",
                    tenant_id, document_id, out["superseded_ids"])
    if out["self_superseded"]:
        logger.info("kb date-supersede tenant=%s doc=%s is OLDER than a live version "
                    "— retired on arrival", tenant_id, document_id)
    # R-3: a superseded document is no longer ``ready``, so drop any cached answer
    # that cited it. (The cache read revalidates source versions and would mark it
    # stale on the next hit regardless — this reclaims the entries proactively.)
    retired = list(out["superseded_ids"])
    if out["self_superseded"]:
        retired.append(int(document_id))
    if retired:
        _evict_answer_cache(tenant_id, retired)
    return out


def store_doc_date(conn: Any, document_id: int, doc_date: Any) -> bool:
    """Persist an extracted :class:`~.doc_dates.DocDate` onto ``kb_document``.

    ``doc_date=None`` clears nothing and returns ``False`` — absence is recorded by
    leaving the columns NULL, which is what blocks automatic supersede (R-27).
    """
    if doc_date is None:
        return False
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET doc_date = %s, doc_date_kind = %s, "
            "doc_date_span = %s, updated_at = NOW() WHERE id = %s",
            (doc_date.value, doc_date.kind, doc_date.span, int(document_id)))
    return True


__all__ = [
    "CONFLICT_KIND_DOC_DATE", "REASON_EQUAL_DATE", "REASON_MISSING_DATE",
    "REASON_NO_DOC_CODE", "REASON_SCOPE_DIFFERS", "apply_date_supersede",
    "record_doc_date_conflict", "store_doc_date",
]
