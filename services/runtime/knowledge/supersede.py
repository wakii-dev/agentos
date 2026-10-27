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

from .kb_lifecycle_sql import UPSERT_CONFLICT

logger = logging.getLogger(__name__)

#: ``kb_conflict.kind`` used for the "cannot order these two versions" case.
CONFLICT_KIND_DOC_DATE = "doc_date"

#: Reason codes returned in :func:`apply_date_supersede`'s ``skipped`` list and
#: written to ``kb_conflict.detail``. Bounded vocabulary (metric labels / UI copy).
REASON_NO_DOC_CODE = "no_doc_code"
REASON_SCOPE_DIFFERS = "scope_differs"
REASON_MISSING_DATE = "missing_doc_date"
REASON_EQUAL_DATE = "equal_doc_date"
#: The document being ordered is not itself ``ready`` (TD-0374) — OCR text awaiting
#: a human on ``ocr_review``, a half-ingested ``processing`` row, a ``failed`` one.
#: It may not retire a live version: the replacement cannot be served yet, so doing
#: so leaves the ``doc_code`` with nothing to answer from.
REASON_NOT_LIVE = "not_live"
#: spec kb-doc-faq-lifecycle OQ-3 / D-9: a lifecycle-managed document is never ordered
#: away by date — a same-code pair becomes a PROPOSAL (``replacement.propose``) and a
#: person confirms a replacement (UC8).
REASON_LIFECYCLE = "lifecycle_managed"

#: Same clause as ``doc_ingest._ACTOR_IS_LIVE``, for the date-based ground: the
#: document doing the retiring must be live, enforced IN the statement so no caller
#: can reintroduce the hole by running the pass at the wrong moment.
_ACTOR_IS_LIVE = (
    " AND EXISTS (SELECT 1 FROM kb_document nd "
    "             JOIN kb_collection nc ON nc.id = nd.collection_id "
    "             WHERE nd.id = %(actor)s AND nd.status = 'ready' "
    "               AND nc.tenant_id = %(tenant)s)"
)

_PEER_SQL = """
    SELECT d.id, d.doc_date, d.doc_date_kind, d.status, d.title, d.lifecycle_status,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scope_ids
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE c.tenant_id = %(tenant)s
      AND d.doc_code = %(doc_code)s
      AND d.id <> %(doc_id)s
      AND d.status = 'ready'
    ORDER BY d.id
"""

_SELF_SQL = """
    SELECT d.id, d.doc_code, d.doc_date, d.doc_date_kind, d.status, d.lifecycle_status,
           (SELECT array_agg(ap.scope_id ORDER BY ap.scope_id)
              FROM kb_applicability ap
             WHERE ap.status = 'active' AND ap.subject_kind = 'document' AND ap.subject_id = d.id) AS scope_ids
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
                     *, supersedes_id: int | None = None,
                     actor_id: int | None = None) -> bool:
    """Flip one ``ready`` document to ``superseded`` (tenant-scoped). Idempotent.

    ``actor_id`` is the document doing the retiring; when given, the statement also
    requires THAT document to be live (:data:`_ACTOR_IS_LIVE`, TD-0374). It is
    omitted on the self-retire path, where target and actor are the same row and the
    ``d.status = 'ready'`` predicate already says it.
    """
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document d SET status = 'superseded', "
            "    supersedes_id = COALESCE(%(sup)s, d.supersedes_id), updated_at = NOW() "
            "WHERE d.id = %(doc_id)s AND d.status = 'ready' "
            "  AND EXISTS (SELECT 1 FROM kb_collection c "
            "              WHERE c.id = d.collection_id AND c.tenant_id = %(tenant)s)"
            + (_ACTOR_IS_LIVE if actor_id is not None else "")
            + " RETURNING d.id",
            {"doc_id": int(document_id), "tenant": tenant_id,
             "actor": int(actor_id) if actor_id is not None else None,
             "sup": int(supersedes_id) if supersedes_id else None},
        )
        flipped = cur.fetchone() is not None
    if flipped:
        # R-22: date-based supersede also journals the version it retired (one writer).
        # doc_lifecycle_journal.journal() → faq_store.log_gate() (the sole gate writer).
        from .doc_lifecycle_journal import journal

        journal(conn, tenant_id, verb="superseded", document_id=int(document_id),
                detail="date_supersede")
    return flipped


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
            UPSERT_CONFLICT,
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

    Orders nothing unless ``document_id`` is itself ``ready`` (TD-0374): a version
    that cannot be served must not take the live one out of service. That case comes
    back as ``skipped=[{document_id, reason: REASON_NOT_LIVE}]``, and the ordering is
    re-evaluated by the next pass over the document once it IS live.
    """
    with conn.cursor() as cur:
        cur.execute(_SELF_SQL, {"tenant": tenant_id, "doc_id": int(document_id)})
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"document {document_id} không thuộc tenant {tenant_id!r}")
    new = dict(row)
    out: dict[str, Any] = {"superseded_ids": [], "self_superseded": False,
                           "conflict_ids": [], "skipped": []}
    if new.get("lifecycle_status") is not None:  # OQ-3: propose, never retire
        from .replacement import propose

        out["proposal_ids"] = propose(conn, tenant_id, int(document_id))
        out["skipped"].append({"document_id": int(document_id), "reason": REASON_LIFECYCLE})
        return out
    status = str(new.get("status") or "")
    if status != "ready":
        # TD-0374: this pass runs straight after ingest, so for a scanned PDF it used
        # to run while the document sat on `ocr_review` — and `_PEER_SQL` filters the
        # PEER's status, never the actor's, so an unapproved version retired the live
        # one. Not a silent no-op: the bounded reason code goes back to the caller
        # (the ingest activity puts it in the job row) and to the log, because
        # "nothing was ordered" must be attributable.
        logger.info("kb date-supersede tenant=%s doc=%s skipped: status=%s is not live",
                    tenant_id, document_id, status or "?")
        out["skipped"].append({"document_id": int(document_id),
                               "reason": REASON_NOT_LIVE})
        return out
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
        if peer.get("lifecycle_status") is not None:
            out["skipped"].append({"document_id": peer_id, "reason": REASON_LIFECYCLE})
            continue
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
            if _mark_superseded(conn, tenant_id, peer_id, actor_id=int(document_id)):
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


# ── Cross-level (parent tenant) precedence — ADR-0067 / B decision D-2 ──────

#: ``kb_conflict.detail`` reason code for "the holding company's version of this
#: doc_code is NEWER than the subsidiary's". Bounded vocabulary, same shape as the
#: codes above. NOT a new ``kb_conflict.kind``: the row stays
#: :data:`CONFLICT_KIND_DOC_DATE` (two versions of one ``doc_code`` that this
#: platform will not auto-order), so no CHECK constraint has to change.
REASON_PARENT_NEWER = "parent_newer"

# A peer of ``doc_code`` living in ANOTHER tenant (the holding company, or — when
# the holding company's document is the one just ingested — a subsidiary). Tenant
# comes from ``tenant_scope`` (DATA), never from a literal here.
_CROSS_PEER_SQL = """
    SELECT d.id, d.doc_date, d.doc_date_kind, d.title, c.tenant_id
    FROM kb_document d
    JOIN kb_collection c ON c.id = d.collection_id
    WHERE c.tenant_id = ANY(%(tenants)s::text[])
      AND d.doc_code = %(doc_code)s
      AND d.status = 'ready'
    ORDER BY d.id
"""


def _cross_peers(conn: Any, tenants: list[str], doc_code: str) -> list[dict[str, Any]]:
    if not tenants:
        return []
    with conn.cursor() as cur:
        cur.execute(_CROSS_PEER_SQL, {"tenants": tenants, "doc_code": doc_code})
        return [dict(r) for r in cur.fetchall()]


def apply_parent_precedence(
    conn: Any, tenant_id: str, document_id: int,
) -> dict[str, Any]:
    """File a ``kb_conflict`` when the PARENT tenant's version is newer (D-2).

    The read side of D-2 is unconditional and lives in
    :func:`knowledge.tenant_scope.apply_precedence`: for one ``doc_code`` the
    subsidiary's own version always wins the turn. This is the other half —
    telling a human when that winning version has become *stale*: the holding
    company (``frt``) published the same ``doc_code`` with a LATER in-document
    date, so the subsidiary's text is probably out of date even though it still
    answers.

    Rules, each one deliberate:

    * **Ordering key is ``doc_date``** — the date written IN the document
      (effective if the text states one, else issued), exactly as
      :func:`apply_date_supersede` (ADR-0054). Upload order is irrelevant, so this
      runs in BOTH directions: ingesting the subsidiary's document looks UP at its
      ancestors, ingesting the holding company's looks DOWN at its children.
    * **Nothing is auto-superseded across tenants.** The two documents belong to
      two different knowledge bases with different owners; retiring one would take
      a live policy out of service on someone else's behalf. The conflict row is
      the whole output.
    * **The conflict belongs to the SUBSIDIARY** (``kb_conflict.tenant_id``): its
      reviewer is the one who must decide whether to re-issue or defer to the
      holding company's text.
    * **Equal dates, or a missing date on either side, file nothing.** There is no
      ambiguity to report: D-2 already says the subsidiary wins, and "no date" is
      not evidence that the parent is newer. (Contrast
      :func:`apply_date_supersede`, where a missing date blocks an automatic
      retire and therefore MUST be reported.)
    * **Scope is not compared.** Unlike the same-tenant ground, a holding-company
      document and a subsidiary document are not expected to carry the same
      ``kb_applicability`` rows — a parent's scope rows live under the parent's
      tenant. ``doc_code`` equality is the whole identity (no semantic guessing —
      ADR-0054).

    Returns ``{"conflict_ids": [...], "parent_newer": [...]}`` where
    ``parent_newer`` is one ``{document_id, tenant_id, doc_date}`` per newer
    ancestor version found. Caller commits. Never raises on "nothing to do":
    no ``doc_code``, no relative, or no peer is the normal case.
    """
    from . import tenant_scope

    out: dict[str, Any] = {"conflict_ids": [], "parent_newer": []}
    with conn.cursor() as cur:
        cur.execute(_SELF_SQL, {"tenant": tenant_id, "doc_id": int(document_id)})
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"document {document_id} không thuộc tenant {tenant_id!r}")
    new = dict(row)
    if str(new.get("status") or "") != "ready":
        return out  # not live ⇒ nothing to compare yet (same guard as the date pass)
    doc_code = str(new.get("doc_code") or "").strip()
    if not doc_code:
        return out  # no identity key ⇒ no cross-level pair can be asserted
    own_date = new.get("doc_date")

    ancestors = [t for t in tenant_scope.visible_tenants(conn, tenant_id)
                 if t != tenant_id]
    children = tenant_scope.child_tenants(conn, tenant_id)

    # Direction 1 — this is a subsidiary's document: is an ancestor's newer?
    for peer in _cross_peers(conn, ancestors, doc_code):
        if own_date is None or peer.get("doc_date") is None:
            continue
        if peer["doc_date"] > own_date:
            out["parent_newer"].append({
                "document_id": int(peer["id"]), "tenant_id": str(peer["tenant_id"]),
                "doc_date": peer["doc_date"],
            })
            out["conflict_ids"].append(_file_parent_conflict(
                conn, child_tenant=tenant_id, doc_code=doc_code,
                child_doc_id=int(document_id), child_date=own_date,
                parent_doc_id=int(peer["id"]), parent_tenant=str(peer["tenant_id"]),
                parent_date=peer["doc_date"]))

    # Direction 2 — this IS the holding company's document (uploaded last): which
    # children now hold an older version? The conflict still lands on the child.
    if own_date is not None:
        for peer in _cross_peers(conn, children, doc_code):
            peer_date = peer.get("doc_date")
            if peer_date is None or not own_date > peer_date:
                continue
            out["conflict_ids"].append(_file_parent_conflict(
                conn, child_tenant=str(peer["tenant_id"]), doc_code=doc_code,
                child_doc_id=int(peer["id"]), child_date=peer_date,
                parent_doc_id=int(document_id), parent_tenant=tenant_id,
                parent_date=own_date))
    if out["conflict_ids"]:
        logger.info(
            "kb parent precedence tenant=%s doc=%s doc_code=%s conflicts=%s",
            tenant_id, document_id, doc_code, out["conflict_ids"])
    return out


def _file_parent_conflict(
    conn: Any, *, child_tenant: str, doc_code: str, child_doc_id: int,
    child_date: Any, parent_doc_id: int, parent_tenant: str, parent_date: Any,
) -> int:
    """One ``kb_conflict`` row on the SUBSIDIARY, reusing the doc-date filer.

    ``detail`` is written to be actionable WITHOUT opening the foreign document:
    the subsidiary's admin screens are tenant-scoped, so a bare
    ``document:<id>`` from the parent tenant would be a dead end. It carries the
    ``doc_code``, both tenants and both dates.
    """
    detail = (
        f"văn bản cấp trên (tenant {parent_tenant}) #{parent_doc_id} ngày "
        f"{parent_date.isoformat()} mới hơn bản của đơn vị #{child_doc_id} ngày "
        f"{child_date.isoformat()}; bản của đơn vị vẫn được dùng để trả lời "
        f"(D-2) — người duyệt quyết định cập nhật hay giữ nguyên"
    )
    return record_doc_date_conflict(
        conn, child_tenant, doc_code=doc_code, left_id=child_doc_id,
        right_id=parent_doc_id, reason=REASON_PARENT_NEWER, detail=detail)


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
    "CONFLICT_KIND_DOC_DATE", "REASON_EQUAL_DATE", "REASON_LIFECYCLE", "REASON_MISSING_DATE",
    "REASON_NOT_LIVE", "REASON_NO_DOC_CODE", "REASON_PARENT_NEWER",
    "REASON_SCOPE_DIFFERS", "apply_date_supersede", "apply_parent_precedence",
    "record_doc_date_conflict", "store_doc_date",
]
