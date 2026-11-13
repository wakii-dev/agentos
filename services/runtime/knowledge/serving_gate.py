"""The ONE place that decides whether a KB document is "đang tra cứu" (spec
kb-doc-faq-lifecycle R-5, D-2, BR-01).

CONTRACT (fixed before stage S2 so the parallel slices share it; T-3 implements it):

    recompute(conn, tenant_id, document_id) -> ServingState

* Called INSIDE the caller's transaction after any event that can change the answer:
  an FAQ decision (approve / cancel / remove / edit-in-place / manual add), a document
  lifecycle change (effective, expired, removed, superseded, dates edited, replacement
  confirmed), and the daily job.
* First entry follows §3.1 (effective, ≥1 active FAQ, every active FAQ approved, replacement
  confirmed when it is one, processing done); once serving it stays serving (§3.2) until a
  terminal lifecycle state or the effective date moving to the future — then every FAQ of
  the document leaves the index in the same transaction.
* ``serving_since`` is written once, the first time.
* Returns the resulting state; never commits.

How the rules map onto columns (stage-1 schema):

* **active FAQ** (business doc §3.1 "còn hoạt động" = not Huỷ / Đã gỡ) =
  :data:`ACTIVE_FAQ_STATUSES` — ``candidate`` (Mở / Chờ duyệt at any approval stage),
  ``changes_requested`` (sent back, still in flight) and ``published`` (Đã duyệt).
  ``rejected`` / ``retracted`` / ``archived`` / ``deleted`` are not active.
* **approved** = ``published``.
* **replacement confirmed** = ``replace_confirmed IS NOT FALSE`` (NULL = not a
  replacement, TRUE = Cấp 2 confirmed, FALSE = awaiting / refused).
* **processing done** (``trang_thai_xu_ly = Hoàn tất``) = ``kb_document.status = 'ready'``.
  ``processing`` / ``failed`` / ``ocr_review`` / ``incomplete`` / ``link_only`` (and the
  legacy ``superseded`` / ``archived``) are not done. ``ready`` is also what the serving
  predicate requires, so a document can never be flagged serving while the predicate
  would still hide it for its processing state at entry.
* **leaving** (§3.2): only ``lifecycle_status`` matters — any value other than
  ``effective`` (a terminal state from ``DOC_LIFECYCLE_TERMINAL`` or ``pending_effective``
  after the date moved to the future) clears ``serving``. FAQ statuses are NOT rewritten
  here: the shared predicate (:func:`kb_acl_predicates.document_serving`) hides every
  FAQ and chunk of a non-serving document in the same transaction; status cascades
  (``CASCADE_*`` removal codes) belong to the document events (stage S3).
  A document that left because of ``pending_effective`` is "chưa tra cứu" again and
  re-enters only through §3.1.
* **BR-06(a)** ``empty_faq_since``: serving with 0 published FAQ ⇒ set if NULL; ≥1 ⇒
  cleared. Not serving ⇒ cleared, EXCEPT the BR-06(b) marker the daily scan
  (``kb_warnings.scan_empty_faq``) wrote on a processed Chờ hiệu lực / Hiệu lực document
  with 0 active FAQ — kept, so an FAQ event does not reset "thiếu FAQ từ ngày".
* Pre-lifecycle rows (``lifecycle_status IS NULL``) are left untouched: they are served
  by the legacy branch of the predicate until the deploy-time KB wipe.
* ``row_version`` is NOT bumped: ``serving`` is system-computed, and bumping it would
  hand a 409 (BR-19) to a person who changed nothing.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

from services.runtime.migrations._kb_vocab import (
    FAQ_STATUSES, LIFECYCLE_EFFECTIVE, LIFECYCLE_PENDING_EFFECTIVE,
)

#: FAQ statuses that count as "còn hoạt động" for §3.1 (see module docstring).
ACTIVE_FAQ_STATUSES = ("candidate", "changes_requested", "published")
#: The approved status (Đã duyệt).
APPROVED_FAQ_STATUS = "published"
#: ``kb_document.status`` meaning processing finished (``trang_thai_xu_ly = Hoàn tất``).
PROCESSING_DONE_STATUS = "ready"
#: Lifecycle states whose not-serving, 0-active-FAQ documents carry the BR-06 (b) marker.
EMPTY_FAQ_B_STATES = (LIFECYCLE_PENDING_EFFECTIVE, LIFECYCLE_EFFECTIVE)

if not set(ACTIVE_FAQ_STATUSES) <= set(FAQ_STATUSES):  # vocabulary drift ⇒ fail at import
    raise RuntimeError("serving_gate.ACTIVE_FAQ_STATUSES drifted from _kb_vocab.FAQ_STATUSES")

_LOCK_SQL = """
    SELECT d.id, d.status, d.lifecycle_status, d.serving, d.serving_since,
           d.empty_faq_since, d.replace_confirmed
      FROM kb_document d
      JOIN kb_collection col ON col.id = d.collection_id
     WHERE d.id = %(doc)s AND col.tenant_id = %(tenant)s
       FOR UPDATE OF d
"""

_COUNT_SQL = """
    SELECT count(*) FILTER (WHERE f.status = ANY(%(active)s::text[])) AS active_faq,
           count(*) FILTER (WHERE f.status = %(approved)s) AS approved_faq
      FROM kb_faq f
     WHERE f.source_document_id = %(doc)s AND f.tenant_id = %(tenant)s
"""

_WRITE_SQL = """
    UPDATE kb_document
       SET serving = %(serving)s,
           serving_since = CASE WHEN %(serving)s THEN COALESCE(serving_since, NOW())
                                ELSE serving_since END,
           empty_faq_since = CASE
               WHEN NOT %(serving)s THEN CASE  -- BR-06 (b): the daily scan's marker
                   WHEN %(active)s = 0 AND status = %(done)s
                        AND lifecycle_status = ANY(%(scope_b)s::text[])
                   THEN empty_faq_since ELSE NULL END
               WHEN %(approved)s = 0 THEN COALESCE(empty_faq_since, NOW())
               ELSE NULL END
     WHERE id = %(doc)s
 RETURNING serving, serving_since, empty_faq_since
"""


@dataclass(frozen=True)
class ServingState:
    document_id: int
    serving: bool
    changed: bool
    approved_faq: int
    active_faq: int
    lifecycle_status: str | None = None
    serving_since: datetime | None = None
    empty_faq_since: datetime | None = None


def _enters(doc: dict[str, Any], *, active: int, approved: int) -> bool:
    """§3.1 — first entry (also re-entry after leaving for ``pending_effective``)."""
    return (doc["lifecycle_status"] == LIFECYCLE_EFFECTIVE
            and active >= 1 and approved == active
            and doc["replace_confirmed"] is not False
            and doc["status"] == PROCESSING_DONE_STATUS)


def recompute(conn: Any, tenant_id: str, document_id: int) -> ServingState:
    """Recompute ``serving`` of one document under its row lock. Never commits.

    Raises :class:`LookupError` when the document does not exist in ``tenant_id``
    (fail-loud: a caller recomputing a document it cannot see is a bug)."""
    params = {"doc": int(document_id), "tenant": tenant_id}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_LOCK_SQL, params)
        doc = cur.fetchone()
        if doc is None:
            raise LookupError(f"kb_document {document_id} not found in tenant {tenant_id!r}")
        cur.execute(_COUNT_SQL, {**params, "active": list(ACTIVE_FAQ_STATUSES),
                                 "approved": APPROVED_FAQ_STATUS})
        counts = cur.fetchone()
        active, approved = int(counts["active_faq"]), int(counts["approved_faq"])
        was = bool(doc["serving"])
        if doc["lifecycle_status"] is None:  # pre-lifecycle row: legacy predicate branch
            return ServingState(int(document_id), was, False, approved, active, None,
                                doc["serving_since"], doc["empty_faq_since"])
        if was:  # §3.2 — only a document event makes it leave
            now = doc["lifecycle_status"] == LIFECYCLE_EFFECTIVE
        else:
            now = _enters(doc, active=active, approved=approved)
        cur.execute(_WRITE_SQL, {**params, "serving": now, "approved": approved,
                                  "active": active, "done": PROCESSING_DONE_STATUS,
                                  "scope_b": list(EMPTY_FAQ_B_STATES)})
        row = cur.fetchone()
    return ServingState(int(document_id), bool(row["serving"]), now != was, approved,
                        active, doc["lifecycle_status"], row["serving_since"],
                        row["empty_faq_since"])


__all__ = ["ACTIVE_FAQ_STATUSES", "APPROVED_FAQ_STATUS", "EMPTY_FAQ_B_STATES",
           "PROCESSING_DONE_STATUS",
           "ServingState", "recompute"]
