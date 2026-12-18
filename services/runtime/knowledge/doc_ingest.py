"""SQL writers for structured KB document ingest (spec T-3; ADR-0047 §5, ADR-0054).

Split out of :mod:`services.runtime.knowledge.ingest` so each file stays inside
its code-health size budget. Every statement is parameterized; every write is
tenant-scoped (the tenant is denormalised onto the child tables so one uniform
RLS policy covers them — see ``migrations/knowledge_policy_kb.py``).

Lifecycle contract implemented here (R-01, R-02):

* ``kb_document`` is inserted as ``processing`` and **committed** — a crash or a
  parse failure must still leave an admin-visible row to flip to ``failed``.
* sections + chunks + audience + applicability + the flip to ``ready`` run in ONE
  transaction, so a partially-embedded document is never retrievable.
* text produced by OCR flips to ``ocr_review`` instead of ``ready`` (spec
  ``kb-ocr-scanned-pdf`` R-7/R-8): :func:`mark_ready` takes the parse provenance,
  and :func:`resolve_ocr_review` is the ONLY transition out of that state.
* supersede marks the previous version ``superseded`` **within the same tenant
  only**, by explicit ``supersedes_id`` or by a matching ``(source_id, external_id)``,
  and **only while the replacement itself is ``ready``** — for OCR text that means
  at review time, not at ingest (TD-0374).
"""
from __future__ import annotations

import json
import logging
from datetime import date
from typing import Any, Sequence

from .doc_ingest_validate import AUDIENCE_KINDS, normalize_audience, normalize_scope_ids
from .kb_lifecycle_sql import UPSERT_APPLICABILITY
from .structure import Chunk, Section

logger = logging.getLogger(__name__)

#: ``ParsedSource.provenance`` / ``kb_document.provenance`` marker for text a vision
#: model produced from a scanned PDF (spec ``kb-ocr-scanned-pdf`` R-7). Mirrors
#: ``migrations/knowledge_policy_kb.DOC_PROVENANCES`` (the CHECK that enforces it).
OCR_PROVENANCE = "ocr"
#: Terminal ingest status for OCR-derived text — deliberately NOT ``ready``. Every
#: retrieval predicate (``hybrid._FILTERS``, ``kb_answer_router``, ``answer_cache``)
#: filters ``d.status = 'ready'``, so an unapproved OCR document is structurally
#: incapable of grounding an answer (R-7). A human with ``kb.admin`` decides.
OCR_REVIEW_STATUS = "ocr_review"
#: ``kb_document.status`` an OCR review may move the document to (R-8) — approving
#: it releases the text into retrieval, rejecting it soft-deletes it.
OCR_REVIEW_DECISIONS = ("ready", "archived")
#: decision → (``kb_gate_log.decision``, ``kb_gate_log.reason_code``). Fixed and
#: code-controlled: ``faq_store.log_gate`` feeds both into the bounded metric labels
#: of ``agentos_kb_gate_decision_total`` (never free text, never per-document).
OCR_REVIEW_GATE = {
    "ready": ("published", "ocr_review_approved"),
    "archived": ("rejected", "ocr_review_rejected"),
}


class OcrReviewStateError(Exception):
    """The document is not awaiting OCR review (fail-loud, R-8).

    Deliberately NOT a ``ValueError`` subclass: the API layer maps a bad decision
    *value* (``ValueError``) to 422 and a wrong document *state* to 409, and a
    generic ``except ValueError`` must never swallow this one.
    """

    def __init__(self, message: str, *, status: str) -> None:
        self.status = status
        super().__init__(message)


def insert_document(
    conn: Any, collection_id: int, *, content: str, content_hash: str,
    title: str, doc_code: str | None, mime_type: str | None, object_key: str | None,
    effective_from: date | None, effective_to: date | None, owner_contact: str | None,
    supersedes_id: int | None, source_id: int | None, external_id: str | None,
    source_uri: str, version: int = 1,
) -> int:
    """Insert the ``processing`` document row; returns its id. Caller commits."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_document (collection_id, source_uri, content, hash, version, "
            "doc_code, title, status, effective_from, effective_to, supersedes_id, "
            "object_key, mime_type, owner_contact, source_id, external_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'processing', %s, %s, %s, %s, %s, %s, %s, %s) "
            "RETURNING id",
            (collection_id, source_uri, content, content_hash, version, doc_code, title,
             effective_from, effective_to, supersedes_id, object_key, mime_type,
             owner_contact, source_id, external_id),
        )
        return int(cur.fetchone()["id"])


def write_sections(
    conn: Any, document_id: int, tenant_id: str, sections: Sequence[Section],
) -> dict[int, int]:
    """Insert ``kb_section`` rows; returns ``{section.ord: section_id}``."""
    ids: dict[int, int] = {}
    with conn.cursor() as cur:
        for section in sections:
            cur.execute(
                "INSERT INTO kb_section (document_id, tenant_id, section_path, "
                "content_hash, ord) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (document_id, tenant_id, section.section_path, section.content_hash,
                 section.ord),
            )
            ids[section.ord] = int(cur.fetchone()["id"])
    return ids


def write_chunks(
    conn: Any, document_id: int, chunks: Sequence[Chunk],
    section_ids: dict[int, int], embeddings: Sequence[Sequence[float]],
    metadata: dict[str, Any] | None = None, *, doc_title: str = "", metas: Sequence[str] | None = None,
) -> int:
    """Insert ``kb_chunk`` rows (embedding + section + page + ``doc_title``, #2967)."""
    if len(chunks) != len(embeddings):
        raise ValueError(
            f"chunk/embedding mismatch: {len(chunks)} chunks vs {len(embeddings)} vectors"
        )
    from .guard_plane_scan import stamped_metas
    with conn.cursor() as cur:
        for chunk, embedding, meta_json in zip(chunks, embeddings, metas or stamped_metas(metadata, chunks, document_id)):
            cur.execute(
                "INSERT INTO kb_chunk (document_id, ord, text, embedding, metadata, "
                "section_path, page_from, section_id, doc_title) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (document_id, chunk.ord, chunk.text, json.dumps(list(embedding)),
                 meta_json, chunk.section_path, chunk.page_from,
                 section_ids.get(chunk.section_ord), doc_title or ""),
            )
    return len(chunks)


def write_audience(
    conn: Any, document_id: int, tenant_id: str, audience: Sequence[tuple[str, str]],
) -> int:
    """Insert ``kb_document_audience`` rows. Zero rows ⇒ invisible to everyone."""
    if not audience:
        logger.warning(
            "kb document %s ingested with NO audience row — fail-closed: no user can "
            "retrieve it until an audience is set (R-03)", document_id,
        )
        return 0
    with conn.cursor() as cur:
        for kind, value in audience:
            cur.execute(
                "INSERT INTO kb_document_audience (document_id, tenant_id, kind, value) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (document_id, kind, value) DO NOTHING",
                (document_id, tenant_id, kind, value),
            )
    return len(audience)


def write_applicability(
    conn: Any, document_id: int, tenant_id: str, scope_ids: Sequence[int],
) -> int:
    """Insert ``kb_applicability`` rows for ``subject_kind='document'`` (R-17)."""
    with conn.cursor() as cur:
        for scope_id in scope_ids:
            cur.execute(UPSERT_APPLICABILITY, ("document", document_id, scope_id, tenant_id))
    return len(scope_ids)


#: Only a document that is ITSELF live may retire another version (TD-0374). Carried
#: as an ``EXISTS`` clause INSIDE each supersede statement, never as a check at the
#: call site: the ingestor used to call :func:`supersede_previous` *before*
#: :func:`mark_ready`, so an OCR document retired the live version while parking
#: itself on ``ocr_review`` — the ``doc_code`` was left with zero retrievable rows.
#: A guard at the writer cannot be reintroduced by a future caller getting the order
#: wrong; one at the call site can.
_ACTOR_IS_LIVE = (
    " AND EXISTS (SELECT 1 FROM kb_document nd "
    "             JOIN kb_collection nc ON nc.id = nd.collection_id "
    "             WHERE nd.id = %(new_id)s AND nd.status = 'ready' "
    "               AND nd.lifecycle_status IS NULL AND nc.tenant_id = %(tenant)s)"
)
#: spec kb-doc-faq-lifecycle OQ-3 / D-9: a lifecycle-managed document is never retired
#: (nor does it retire) on these grounds — replacement is ``knowledge.replacement``.
_LEGACY_TARGET = " AND d.lifecycle_status IS NULL "

#: Ground 1 — an operator-supplied ``supersedes_id``. ``processing`` is retirable
#: here (an explicit pointer at a stuck half-ingested row is a deliberate choice);
#: the ACTOR, however, must be ``ready`` like on every other ground.
_SUPERSEDE_BY_ID_SQL = (
    "UPDATE kb_document d SET status='superseded', updated_at=NOW() "
    "WHERE d.id=%(old_id)s AND d.id <> %(new_id)s "
    "  AND d.status IN ('ready', 'processing') " + _LEGACY_TARGET +
    "  AND EXISTS (SELECT 1 FROM kb_collection c "
    "              WHERE c.id = d.collection_id AND c.tenant_id = %(tenant)s)"
    + _ACTOR_IS_LIVE + " RETURNING d.id"
)

#: Ground 2 — the same source record re-ingested (connector re-sync).
_SUPERSEDE_BY_SOURCE_SQL = (
    "UPDATE kb_document d SET status='superseded', updated_at=NOW() "
    "WHERE d.source_id=%(source_id)s AND d.external_id=%(external_id)s "
    "  AND d.id <> %(new_id)s AND d.status = 'ready' " + _LEGACY_TARGET +
    "  AND EXISTS (SELECT 1 FROM kb_collection c "
    "              WHERE c.id = d.collection_id AND c.tenant_id = %(tenant)s)"
    + _ACTOR_IS_LIVE + " RETURNING d.id"
)


def supersede_previous(
    conn: Any, tenant_id: str, *, new_document_id: int, supersedes_id: int | None,
    source_id: int | None, external_id: str | None,
) -> list[int]:
    """Mark the previous version(s) ``superseded`` AND retract what they derived.

    Two explicit grounds only (ADR-0054 §2 "thay thế chỉ khi có căn cứ tường minh"):
    an operator-supplied ``supersedes_id``, or the same source record re-ingested
    (``source_id`` + ``external_id`` match). Scoped to the SAME tenant via
    ``kb_collection`` — a cross-tenant id can never be flipped. The caller commits.

    **Retires nothing unless ``new_document_id`` is itself ``ready``** (TD-0374,
    :data:`_ACTOR_IS_LIVE`). A replacement that cannot yet be served must not take
    the thing it replaces out of service: for an OCR document the retire is deferred
    to :func:`resolve_ocr_review`, i.e. to the human who releases the text. Returns
    an empty list in that case — a no-op, not an error, because the caller (the
    ingestor) legitimately runs this on every path.

    Retiring also retracts what those ids derived (TD-0376), via the one shared rule
    :func:`~.supersede_cascade.retract_derived_for` — in the writer, not the callers.
    """
    affected: list[int] = []
    params = {"new_id": int(new_document_id), "tenant": tenant_id}
    with conn.cursor() as cur:
        if supersedes_id:
            cur.execute(_SUPERSEDE_BY_ID_SQL, {**params, "old_id": int(supersedes_id)})
            affected += [int(r["id"]) for r in cur.fetchall()]
        if source_id and external_id:
            cur.execute(_SUPERSEDE_BY_SOURCE_SQL,
                        {**params, "source_id": int(source_id),
                         "external_id": str(external_id)})
            affected += [int(r["id"]) for r in cur.fetchall()]
    retired = sorted(set(affected))
    if retired:
        # In-function: `supersede_cascade` → `faq_lifecycle` cycles back to this module.
        from .supersede_cascade import retract_derived_for
        logger.info("kb explicit supersede tenant=%s doc=%s retired=%s faq=%s", tenant_id,
                    new_document_id, retired, retract_derived_for(conn, tenant_id, retired))
        # R-22: journal each version taken out of service (one row per retired doc).
        # ``actor=""`` — supersede is the ingest/connector acting, not a human verdict
        # (the human OCR-approve that TRIGGERS it journals its own ``ocr_approved`` row).
        # doc_lifecycle_journal.journal() → faq_store.log_gate() (the sole gate writer).
        from .doc_lifecycle_journal import journal

        for old_id in retired:
            journal(conn, tenant_id, verb="superseded", document_id=int(old_id),
                    detail=f"superseded_by:{int(new_document_id)}")
    return retired


def mark_ready(conn: Any, document_id: int, *, provenance: str | None = None,
               tenant_id: str | None = None, actor: str = "") -> str:
    """Flip ``processing`` → the terminal ingest status; returns what was written.

    ``provenance`` is the ``ParsedSource.provenance`` the parse step reported.
    OCR-derived text NEVER lands on ``ready`` (R-7): the OCR of a scan is measurably
    imperfect (an observed run mangled a whole clause), so it goes to
    :data:`OCR_REVIEW_STATUS` for a human with ``kb.admin`` to release. It is
    written on BOTH paths on purpose — a resumed attempt reuses the same row
    (:func:`find_resumable`), so text OCR'd once and later re-ingested from a real
    text layer must not keep a stale ``'ocr'`` marker.

    The CONTENT gate is :func:`~.doc_quality.write_terminal_status` (R-8/R-12),
    which may hold a would-be ``ready`` document as ``incomplete``: in the writer,
    not at the call sites, so no ingest path can publish a document whose substance
    was delegated to an attachment nobody uploaded.

    ``tenant_id`` (+ optional ``actor``) enable the R-22 lifecycle journal: a
    ``created`` row is written ONLY when this flip actually releases the document
    into retrieval (terminal status ``ready``) — not for ``ocr_review`` (its release
    is the human ``ocr_approved`` verdict) nor ``incomplete`` (the content gate held
    it, nothing was created yet). ``tenant_id=None`` keeps the pre-R-22 behaviour
    exactly (no journal) so a caller that cannot supply the tenant degrades cleanly
    rather than failing; the ingest caller supplies it (see the T-4 handoff).
    """
    from .doc_lifecycle import classify_after_ingest
    from .doc_quality import write_terminal_status

    is_ocr = (provenance or "").strip().lower() == OCR_PROVENANCE
    with conn.cursor() as cur:  # pairing CHECK (D-1): lifecycle off while status moves
        cur.execute("SELECT lifecycle_status FROM kb_document WHERE id = %s FOR UPDATE",
                    (int(document_id),))
        prior = (cur.fetchone() or {}).get("lifecycle_status")
        cur.execute("UPDATE kb_document SET lifecycle_status = NULL WHERE id = %s",
                    (int(document_id),))
    status = write_terminal_status(
        conn, int(document_id),
        base_status=OCR_REVIEW_STATUS if is_ocr else "ready",
        provenance=OCR_PROVENANCE if is_ocr else None,
    )
    # spec kb-doc-faq-lifecycle R-1: a person's upload gets its lifecycle (and journal).
    managed = classify_after_ingest(conn, int(document_id), prior=prior) is not None
    if tenant_id is not None and status == "ready" and not managed:
        # R-22: the document is now live — journal WHO released it (one writer).
        from .doc_lifecycle_journal import journal

        journal(conn, str(tenant_id), verb="created", document_id=int(document_id),
                actor=actor)
    return status


def ocr_review_gate_note(note: str, superseded_ids: Sequence[int]) -> str:
    """Compose ``kb_gate_log.detail`` for an OCR decision (R-8): the ids this decision
    took OUT of service go FIRST (``log_gate`` truncates at 1000 chars and the free-text
    note may fill that), the note second — "why did QĐ-x stop answering?" stays
    answerable from the decision row itself."""
    if not superseded_ids:
        return note
    retired = "thay thế: " + ", ".join(f"#{int(i)}" for i in superseded_ids)
    return f"{retired} — {note}" if note else retired


def resolve_ocr_review(
    conn: Any, tenant_id: str, document_id: int, *, decision: str,
) -> dict[str, Any] | None:
    """Apply a human OCR-review decision (R-8). Caller commits.

    Returns the updated row plus ``superseded_ids`` (every previous version this
    decision retired, from ALL grounds, merged + deduped) and ``self_superseded``
    (the date pass found THIS document to be the older version, so it was retired on
    arrival and ``status`` comes back ``superseded``, not ``ready``). ``None`` when
    the document is not in this tenant (the caller answers 404 — an id from another
    tenant must not be distinguishable from one that does not exist).

    Fail-loud on both inputs:

    * an unknown ``decision`` raises ``ValueError`` (the vocabulary is
      :data:`OCR_REVIEW_DECISIONS`, the single source for API and tests alike);
    * a document that is NOT :data:`OCR_REVIEW_STATUS` raises
      :class:`OcrReviewStateError` — approving a ``ready``/``archived``/``failed``
      document would be a no-op that silently reported success, and double-approving
      would write a second gate-log entry for a decision already taken.

    The row is locked (``FOR UPDATE OF d``) before its status is read, so two admins
    deciding at once cannot both pass the state check.

    **This is where a scanned document retires its predecessor** (TD-0374, TD-0375).
    Ingest cannot: the text is not servable yet, and retiring the live version there
    left the ``doc_code`` with nothing to answer from until a human happened to
    approve. Approving therefore runs ALL THREE grounds, in this order: the explicit
    ones (``supersedes_id``, then the same source record) and the in-document date
    (:func:`~.supersede_cascade.apply_date_supersede_cascade`, which also retracts
    the derived FAQ/facts of whatever leaves service). The grounds are read from the
    document itself — whatever the upload recorded — never from the API caller, so
    approving cannot be turned into "retire this other document". ``archived``
    retires nothing: rejected text replaces nothing.

    Net effect, and the invariant to hold onto: after an approval a ``doc_code`` has
    **exactly one** ``ready`` row. The one documented exception is an unorderable
    pair (no in-document date on a side, or two equal dates): ADR-0054 refuses to
    guess, so both rows stay ``ready`` and a ``kb_conflict`` is filed instead — the
    conflict gate then refuses to answer from EITHER, which is resolvable by a human
    rather than silently wrong.
    """
    if decision not in OCR_REVIEW_DECISIONS:
        raise ValueError(
            f"Quyết định duyệt OCR không hợp lệ: {decision!r} — "
            f"chỉ nhận {list(OCR_REVIEW_DECISIONS)}."
        )
    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.status, d.provenance, d.title, d.supersedes_id, "
            "       d.source_id, d.external_id, d.lifecycle_status FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id "
            "WHERE d.id = %s AND c.tenant_id = %s FOR UPDATE OF d",
            (int(document_id), tenant_id),
        )
        row = cur.fetchone()
        if row is None:
            return None
        current = str(row["status"] or "")
        if current != OCR_REVIEW_STATUS or row["lifecycle_status"] is not None:
            raise OcrReviewStateError(
                f"Văn bản {document_id} đang ở trạng thái {current!r}, không phải "
                f"{OCR_REVIEW_STATUS!r} — không có gì để duyệt.",
                status=current,
            )
        cur.execute(
            "UPDATE kb_document SET status=%s, updated_at=NOW() WHERE id=%s "
            "RETURNING id, status, provenance, title",
            (decision, int(document_id)),
        )
        out = dict(cur.fetchone())
    # Order matters and is load-bearing: the flip above is already visible to this
    # transaction, so the "actor must be ready" guard in BOTH supersede grounds now
    # passes. Run either pass before the flip and it silently retires nothing.
    retired: list[int] = []
    out["self_superseded"] = False
    if decision == "ready":
        retired += supersede_previous(
            conn, tenant_id, new_document_id=int(document_id),
            supersedes_id=row["supersedes_id"], source_id=row["source_id"],
            external_id=row["external_id"])
        # Ground 3 — the date written in the document (TD-0375). Skipped at ingest
        # for OCR text (``REASON_NOT_LIVE``) and never re-run, which left TWO
        # ``ready`` rows for one ``doc_code`` whenever the date was the ONLY ground:
        # the stale version kept answering beside the approved one. Same chain as the
        # ingest activity, through the ONE shared helper, so the derived FAQ/facts of
        # whatever leaves service go with it (gate condition 5) — including this
        # document's own, when the date pass finds it to be the older version.
        from .supersede_cascade import apply_date_supersede_cascade

        dated = apply_date_supersede_cascade(conn, tenant_id, int(document_id))
        retired += dated["superseded_ids"]
        out["self_superseded"] = bool(dated["self_superseded"])
        # The flip above wrote ``ready``, but the date pass may have retired THIS
        # document on arrival. Report what the row actually holds: a caller that
        # trusted the stale value would tell the admin their text is live when the
        # newer version is.
        with conn.cursor() as cur:
            cur.execute("SELECT status FROM kb_document WHERE id = %s",
                        (int(document_id),))
            out["status"] = str(cur.fetchone()["status"])
    out["superseded_ids"] = sorted(set(retired))
    return out


def mark_failed(conn: Any, document_id: int, error_code: str) -> None:
    """Record a terminal ingest failure on an already-committed document row."""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET status='failed', error_code=%s, updated_at=NOW() "
            "WHERE id=%s",
            (error_code[:120], document_id),
        )


def find_resumable(conn: Any, collection_id: int, object_key: str | None) -> dict | None:
    """The row a PREVIOUS attempt of this same upload left behind, if any.

    A Temporal retry (worker scaled down / killed mid-embed) re-runs the activity
    with the same ``object_key``. Without this check the retry finds its own
    half-written row by content hash, reports ``duplicate`` and leaves the row in
    ``processing`` forever. Same object key ⇒ same upload ⇒ resume it.
    """
    if not object_key:
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status FROM kb_document WHERE collection_id=%s AND object_key=%s "
            "AND status IN ('processing', 'ready') ORDER BY id DESC LIMIT 1",
            (collection_id, object_key),
        )
        row = cur.fetchone()
    return {"id": int(row["id"]), "status": str(row["status"])} if row else None


def clear_partial(conn: Any, document_id: int) -> None:
    """Drop children a killed attempt may have written (one transaction, caller commits)."""
    from .table_ingest import clear_document_tables
    with conn.cursor() as cur:
        # Children first (kb_table/kb_chunk → kb_section FK). No interpolation.
        clear_document_tables(cur, document_id)
        cur.execute("DELETE FROM kb_chunk WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_section WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_document_audience WHERE document_id = %s", (document_id,))
        cur.execute("DELETE FROM kb_applicability WHERE subject_kind = 'document' AND "
                    "subject_id = %s", (document_id,))


#: Statuses whose document does NOT block a re-ingest of the same content (R-29):
#: ``failed`` never held servable content; ``archived`` is a human "gỡ" decision, so
#: re-uploading must create a NEW row (old one kept as the trail), not resurrect it.
#: Every other status blocks — ``ready`` plus ``superseded``/``incomplete``/
#: ``ocr_review``/``processing``/``link_only``. Data: one predicate, both callers.
_DEDUP_BLOCKING_EXCLUDES = ("failed", "archived")


def find_duplicate(conn: Any, collection_id: int, content_hash: str) -> dict | None:
    """The live-or-in-lifecycle document already holding this content, if any.

    Returns ``{"id", "status", "title"}`` (shape mirrors :func:`find_resumable`) so
    the caller tells the admin WHICH document and in WHAT state, not a bare id that
    leaves every word on the screen a guess (R-29). ``None`` ⇒ no blocking duplicate.
    A status in :data:`_DEDUP_BLOCKING_EXCLUDES` does not block (re-upload proceeds);
    ``archived`` is never auto-restored. One predicate for both callers (upload +
    connector sync). Lifecycle-managed rows never block: there the same file only WARNS
    (spec kb-doc-faq-lifecycle R-22, ``replacement.duplicates``).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status, title FROM kb_document "
            "WHERE collection_id=%s AND hash=%s AND lifecycle_status IS NULL "
            f"AND status NOT IN ({', '.join(['%s'] * len(_DEDUP_BLOCKING_EXCLUDES))}) "
            "ORDER BY id LIMIT 1",
            (collection_id, content_hash, *_DEDUP_BLOCKING_EXCLUDES))
        row = cur.fetchone()
    return ({"id": int(row["id"]), "status": str(row["status"]),
             "title": str(row["title"] or "")} if row else None)


__all__ = [
    "AUDIENCE_KINDS", "OCR_PROVENANCE", "OCR_REVIEW_DECISIONS", "OCR_REVIEW_GATE",
    "OCR_REVIEW_STATUS", "OcrReviewStateError",
    "clear_partial", "find_duplicate", "find_resumable", "insert_document", "mark_failed", "mark_ready",
    "normalize_audience", "normalize_scope_ids", "ocr_review_gate_note",
    "resolve_ocr_review", "supersede_previous",
    "write_applicability", "write_audience", "write_chunks", "write_sections",
]
