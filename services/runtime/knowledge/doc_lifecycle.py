"""Document lifecycle transitions (spec kb-doc-faq-lifecycle R-1, R-11..R-13, BR-02, BR-07..BR-10).

CONTRACT (fixed by the orchestrator so the S3 slices run in parallel; T-4 implements, the
daily job of T-6 calls the two date functions):

* ``transition(conn, tenant_id, document_id, to_state, *, actor, reason=None)`` — move a
  document to a lifecycle state if the state machine (§9.1.1 / §9.2.1) allows it, cascade
  every active FAQ to ``retracted`` with the matching ``removal_code`` when ``to_state`` is
  terminal (BR-02), journal it, and call ``serving_gate.recompute`` — one transaction,
  caller commits. Refused transitions raise :class:`InvalidTransition` (code + Vietnamese
  message).
* ``apply_dates(conn, tenant_id, today) -> dict`` — the date half of the daily job:
  pending_effective → effective (from 00:00 of the effective date) and effective →
  expired (from 00:00 of the expiry date), each through :func:`transition`. Idempotent;
  returns counts.
* ``run_due_cutovers(conn, tenant_id, today) -> dict`` — deferred replacements whose new
  document now meets §3.1 are cut over (BR-10); overdue ones are returned for the reminder.
  Idempotent; returns ``{"cut_over": [...], "overdue": [...]}``.

Harness component: Governance / Orchestration. ``lifecycle_status`` (D-1) is the business
axis and THIS module is its one writer after upload; ``kb_document.status`` stays the
processing axis and is only touched where the pairing CHECK forces it (leaving
``ocr_review``: approve ⇒ ``ready``, a terminal end ⇒ ``archived``, the value the OCR
reject has always written). Who may trigger a user transition is decided by
:mod:`doc_lifecycle_actions` / :mod:`replacement` BEFORE calling here; this module only
enforces the diagram.

"Today" is ONE clock — the BUSINESS date of :mod:`.business_date` (BR-08: 00:00 local;
the serving predicate's clock, read from the database) unless the daily job hands its own
``today`` down.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from services.runtime.migrations import _kb_vocab as V

logger = logging.getLogger(__name__)

SYSTEM_ACTOR = "SYSTEM"
ACTIVE_STATES = (V.LIFECYCLE_PENDING_EFFECTIVE, V.LIFECYCLE_EFFECTIVE)
NON_TERMINAL = (V.LIFECYCLE_OCR_REVIEW, *ACTIVE_STATES)

#: §9.1.1 / §9.2.1 as data: from → states it may move to. Terminal states have no row.
TRANSITIONS: dict[str, frozenset[str]] = {
    V.LIFECYCLE_OCR_REVIEW: frozenset({
        V.LIFECYCLE_PENDING_EFFECTIVE, V.LIFECYCLE_EFFECTIVE, V.LIFECYCLE_OCR_REJECTED,
        V.LIFECYCLE_REMOVED, V.LIFECYCLE_REPLACE_REJECTED}),
    V.LIFECYCLE_PENDING_EFFECTIVE: frozenset({
        V.LIFECYCLE_EFFECTIVE, V.LIFECYCLE_REMOVED, V.LIFECYCLE_SUPERSEDED,
        V.LIFECYCLE_REPLACE_REJECTED}),
    V.LIFECYCLE_EFFECTIVE: frozenset({
        V.LIFECYCLE_PENDING_EFFECTIVE, V.LIFECYCLE_EXPIRED, V.LIFECYCLE_REMOVED,
        V.LIFECYCLE_SUPERSEDED, V.LIFECYCLE_REPLACE_REJECTED}),
}
#: BR-02 / §6.2: terminal state → ``kb_faq.removal_code`` of the cascade. OCR rejection
#: happens before any FAQ exists; a stray one is removed as "văn bản gỡ".
CASCADE_CODE: dict[str, str] = {
    V.LIFECYCLE_REMOVED: V.REMOVAL_CASCADE_DOC_REMOVED,
    V.LIFECYCLE_EXPIRED: V.REMOVAL_CASCADE_EXPIRED,
    V.LIFECYCLE_SUPERSEDED: V.REMOVAL_CASCADE_REPLACED,
    V.LIFECYCLE_REPLACE_REJECTED: V.REMOVAL_CASCADE_REPLACE_REJECTED,
    V.LIFECYCLE_OCR_REJECTED: V.REMOVAL_CASCADE_DOC_REMOVED,
}
if set(CASCADE_CODE) != set(V.DOC_LIFECYCLE_TERMINAL):  # vocabulary drift ⇒ fail at import
    raise RuntimeError("doc_lifecycle.CASCADE_CODE drifted from DOC_LIFECYCLE_TERMINAL")
#: FAQ "còn hoạt động" (§3.1) — the rows a cascade / clear removes (Huỷ stays Huỷ).
ACTIVE_FAQ = ("candidate", "changes_requested", "published")
#: Status the processing axis takes when a document leaves ``ocr_review`` for an end.
OCR_EXIT_TERMINAL_STATUS = "archived"

STATE_LABEL_VI = {
    V.LIFECYCLE_OCR_REVIEW: "Chờ duyệt OCR", V.LIFECYCLE_OCR_REJECTED: "Từ chối duyệt OCR",
    V.LIFECYCLE_PENDING_EFFECTIVE: "Chờ hiệu lực", V.LIFECYCLE_EFFECTIVE: "Hiệu lực",
    V.LIFECYCLE_REMOVED: "Đã gỡ", V.LIFECYCLE_EXPIRED: "Hết hiệu lực",
    V.LIFECYCLE_SUPERSEDED: "Bị thay thế", V.LIFECYCLE_REPLACE_REJECTED: "Từ chối thay thế",
}

_DOC_SQL = (
    "SELECT d.id, d.status, d.lifecycle_status, d.serving, d.effective_from, "
    "       d.effective_to, d.supersedes_id, d.replace_confirmed, d.row_version, "
    "       d.uploader_username, d.category_id, d.object_key, d.provenance, "
    "       d.display_code, d.title, d.doc_code, d.file_revision, d.collection_id "
    "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
    "WHERE d.id = %s AND c.tenant_id = %s")


class InvalidTransition(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def db_today(conn: Any) -> date:
    """Today's BUSINESS date (BR-08, :mod:`.business_date`) — the serving predicate's
    clock, read from the database so a write and the read after it agree."""
    from .business_date import business_today

    return business_today(conn)


def load(conn: Any, tenant_id: str, document_id: int, *, lock: bool = False) -> dict | None:
    """The document row (tenant-scoped); ``lock`` takes its row lock (FOR UPDATE)."""
    with conn.cursor() as cur:
        cur.execute(_DOC_SQL + (" FOR UPDATE OF d" if lock else ""),
                    (int(document_id), tenant_id))
        row = cur.fetchone()
    return None if row is None else dict(row)


def is_terminal(state: str | None) -> bool:
    return state in V.DOC_LIFECYCLE_TERMINAL


def state_by_date(effective_from: date | None, today: date) -> str:
    """Chờ hiệu lực vs Hiệu lực (BR-08: in force from 00:00 of the effective date)."""
    if effective_from is not None and effective_from > today:
        return V.LIFECYCLE_PENDING_EFFECTIVE
    return V.LIFECYCLE_EFFECTIVE


def check_managed(doc: dict[str, Any]) -> None:
    if doc.get("lifecycle_status") is None:
        raise InvalidTransition(
            "NOT_LIFECYCLE_MANAGED",
            "Văn bản này chưa đi theo vòng đời mới (tải lên trước khi đổi luật) — "
            "không chuyển trạng thái được.")


def check_open(doc: dict[str, Any]) -> None:
    """Managed and not in a terminal state (terminal states have no exit, R-1)."""
    check_managed(doc)
    current = doc["lifecycle_status"]
    if is_terminal(current):
        raise InvalidTransition(
            "DOCUMENT_TERMINAL",
            f"Văn bản đang ở trạng thái cuối “{STATE_LABEL_VI[current]}” — không còn "
            "thao tác nào.")


def check(doc: dict[str, Any], to_state: str) -> None:
    """Raise :class:`InvalidTransition` unless ``doc`` may move to ``to_state``."""
    current = doc.get("lifecycle_status")
    if to_state not in V.DOC_LIFECYCLE_STATUSES:
        raise InvalidTransition("UNKNOWN_STATE", f"Trạng thái {to_state!r} không tồn tại.")
    check_open(doc)
    if to_state not in TRANSITIONS.get(current, frozenset()):
        raise InvalidTransition(
            "INVALID_TRANSITION",
            f"Không chuyển được từ “{STATE_LABEL_VI[current]}” sang "
            f"“{STATE_LABEL_VI[to_state]}”.")
    if to_state == V.LIFECYCLE_REPLACE_REJECTED and not doc.get("supersedes_id"):
        raise InvalidTransition(
            "NOT_A_REPLACEMENT",
            "Chỉ văn bản thay thế (có chọn văn bản cũ) mới từ chối thay thế được.")


def retract_active_faq(conn: Any, tenant_id: str, document_id: int, *, code: str,
                       actor: str, note: str | None = None) -> list[int]:
    """BR-02 / UC6: every active FAQ of the document → Đã gỡ with ``code``; Huỷ untouched.

    Each row gets a revision snapshot, ``retract_reason = code`` (not the one reason
    ``faq_lifecycle.restore_for_document`` puts back — a cascade is final), the removal
    attributes, a bumped ``row_version`` and its own ``kb_gate_log`` row. Facts derived
    from the document leave with it. Caller commits.
    """
    from . import fact_store, faq_store
    from .faq_lifecycle_store import set_lifecycle_fields

    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, section_path FROM kb_faq WHERE tenant_id = %s "
            "AND source_document_id = %s AND status = ANY(%s::text[]) ORDER BY id FOR UPDATE",
            (tenant_id, int(document_id), list(ACTIVE_FAQ)))
        rows = [dict(r) for r in cur.fetchall()]
    for row in rows:
        faq_id = int(row["id"])
        faq_store.add_revision(conn, tenant_id, faq_id, note=f"gỡ: {code}", edited_by=actor)
        faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                             retract_reason=code, bump_revision=True)
        set_lifecycle_fields(conn, tenant_id, faq_id, removal_code=code,
                             removal_note=(note or None) and str(note)[:500])
        with conn.cursor() as cur:
            cur.execute("UPDATE kb_faq SET row_version = row_version + 1 WHERE id = %s",
                        (faq_id,))
        faq_store.log_gate(conn, tenant_id, subject_kind="faq", decision="retracted",
                           subject_id=faq_id, document_id=int(document_id),
                           section_path=str(row.get("section_path") or ""),
                           reason_code=code, detail=(note or code)[:1000], actor=actor)
    fact_store.retract_facts_for_document(conn, tenant_id, int(document_id), reason=code)
    return [int(r["id"]) for r in rows]


def _write_state(conn: Any, doc: dict[str, Any], to_state: str) -> None:
    status = doc["status"]
    if doc["lifecycle_status"] == V.LIFECYCLE_OCR_REVIEW:  # pairing CHECK (D-1)
        status = "ready" if to_state in ACTIVE_STATES else OCR_EXIT_TERMINAL_STATUS
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET lifecycle_status = %s, status = %s, "
            "row_version = row_version + 1, updated_at = NOW() WHERE id = %s",
            (to_state, status, int(doc["id"])))


def transition(conn: Any, tenant_id: str, document_id: int, to_state: str, *,
               actor: str, reason: str | None = None, verb: str | None = None,
               ) -> dict[str, Any]:
    """Move one document along the diagram (see module docstring). Caller commits.

    Returns ``{document_id, from, to, retracted_faq, serving, journal_id}``. ``verb`` overrides the
    journal verb of the arrival (OCR approval journals ``ocr_approved``)."""
    from . import kb_events
    from .doc_lifecycle_journal import LIFECYCLE_STATE_VERB, journal_event

    doc = load(conn, tenant_id, document_id, lock=True)
    if doc is None:
        raise LookupError(f"kb_document {document_id} not found in tenant {tenant_id!r}")
    check(doc, to_state)
    actor = actor or SYSTEM_ACTOR
    _write_state(conn, doc, to_state)
    retracted: list[int] = []
    if is_terminal(to_state):
        retracted = retract_active_faq(conn, tenant_id, int(document_id),
                                       code=CASCADE_CODE[to_state], actor=actor, note=reason)
    journal_id = journal_event(conn, tenant_id, verb=verb or LIFECYCLE_STATE_VERB[to_state],
                  document_id=int(document_id), actor=actor,
                  facts={"from": doc["lifecycle_status"], "to": to_state,
                         "row_version": int(doc["row_version"]) + 1, "reason": reason,
                         "faq_removed": len(retracted) or None})
    state = kb_events.after_serving_change(conn, tenant_id, int(document_id), actor=actor)
    logger.info("kb doc lifecycle tenant=%s doc=%s %s→%s actor=%s faq_removed=%s",
                tenant_id, document_id, doc["lifecycle_status"], to_state, actor,
                len(retracted))
    return {"document_id": int(document_id), "from": doc["lifecycle_status"],
            "to": to_state, "retracted_faq": retracted, "serving": state.serving,
            "journal_id": journal_id}


def classify_after_ingest(conn: Any, document_id: int, *, prior: str | None) -> str | None:
    """Give a just-processed document its lifecycle (R-1, upload / re-upload / OCR edit).

    Lifecycle-managed = it already had a lifecycle (re-processing) or it came through
    a person's upload (``kb_ingest_job.created_by``); connector / pack / test ingests
    with neither stay on the pre-lifecycle rule. ``ocr_review`` (status) ⇒ Chờ duyệt
    OCR; otherwise by date. A fresh document also gets its uploader, its display code
    (``VB-YYYY-NNNNN``, R-21), the category chosen at upload (``kb_ingest_job.category_id``
    — the department every later action is checked against, D-17) and — when it names a
    document to replace — an unconfirmed replacement. Returns the lifecycle written (``None`` = unmanaged).
    Called by ``doc_ingest.mark_ready`` right after the terminal status; caller commits.
    """
    from .doc_lifecycle_journal import journal_event

    with conn.cursor() as cur:
        cur.execute(
            "SELECT d.id, d.status, d.effective_from, d.supersedes_id, d.display_code, "
            "       d.uploader_username, d.collection_id, c.tenant_id, "
            "       j.created_by AS job_actor, j.created_by_levels AS job_levels, "
            "       j.category_id AS job_category "
            "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
            "LEFT JOIN LATERAL (SELECT j.created_by, j.created_by_levels, j.category_id "
            "  FROM kb_ingest_job j "
            "  WHERE j.tenant_id = c.tenant_id AND j.object_key = d.object_key "
            "    AND j.created_by <> '' ORDER BY j.created_at DESC LIMIT 1) j ON TRUE "
            "WHERE d.id = %s", (int(document_id),))
        row = cur.fetchone()
    if row is None or (prior is None and not row["job_actor"]):
        return None
    if is_terminal(prior):
        with conn.cursor() as cur:   # never revive an ended document
            cur.execute("UPDATE kb_document SET lifecycle_status = %s WHERE id = %s",
                        (prior, int(document_id)))
        return prior
    tenant_id = str(row["tenant_id"])
    if row["status"] == V.LIFECYCLE_OCR_REVIEW:
        state = V.LIFECYCLE_OCR_REVIEW
    else:
        state = state_by_date(row["effective_from"], db_today(conn))
    fresh = prior is None
    code = row["display_code"] or (_allocate_display_code(conn, tenant_id) if fresh else None)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_document SET lifecycle_status = %s, display_code = %s, "
            "  uploader_username = COALESCE(uploader_username, %s), "
            "  uploader_levels = CASE WHEN uploader_username IS NULL THEN %s::jsonb "
            "                         ELSE uploader_levels END, "
            "  replace_confirmed = CASE WHEN %s AND supersedes_id IS NOT NULL THEN FALSE "
            "                           ELSE replace_confirmed END, "
            "  category_id = COALESCE(category_id, %s), updated_at = NOW() "
            "WHERE id = %s",
            (state, code, row["job_actor"], _json(row["job_levels"]), fresh,
             row["job_category"], int(document_id)))
    if fresh:
        journal_event(conn, tenant_id, verb="created", document_id=int(document_id),
                      actor=str(row["job_actor"]),
                      facts={"to": state, "display_code": code,
                             "replaces": row["supersedes_id"]})
    elif state != prior:
        journal_event(conn, tenant_id, verb="reingested", document_id=int(document_id),
                      actor=str(row["uploader_username"] or SYSTEM_ACTOR),
                      facts={"from": prior, "to": state})
    return state


def classify_failed_upload(conn: Any, document_id: int) -> str | None:
    """A FRESH upload whose first ingest failed still gets its lifecycle, uploader and
    display code (UC12: the uploader may remove it; BR-15 processing-error notice).
    Re-processed rows keep theirs; ``None`` = unmanaged (connector / pack) or classified."""
    with conn.cursor() as cur:
        cur.execute("SELECT lifecycle_status FROM kb_document WHERE id = %s",
                    (int(document_id),))
        row = cur.fetchone()
    if row is None or row["lifecycle_status"] is not None:
        return None
    return classify_after_ingest(conn, int(document_id), prior=None)


def _json(value: Any) -> str | None:
    """A JSONB value read back (dict) as the text parameter of a ``%s::jsonb``."""
    import json

    return None if value is None else json.dumps(value)


def _allocate_display_code(conn: Any, tenant_id: str) -> str:
    """``VB-YYYY-NNNNN`` from the shared counter (``kb_display_seq`` scope document)."""
    year = db_today(conn).year
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_display_seq (tenant_id, scope, scope_key, last_value) "
            "VALUES (%s, 'document', %s, 1) ON CONFLICT (tenant_id, scope, scope_key) "
            "DO UPDATE SET last_value = kb_display_seq.last_value + 1, updated_at = NOW() "
            "RETURNING last_value", (tenant_id, str(year)))
        row = cur.fetchone()
    number = int(row["last_value"] if isinstance(row, dict) else row[0])
    return f"VB-{year}-{number:05d}"


_DUE_SQL = (
    "SELECT d.id FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
    "WHERE c.tenant_id = %(tenant)s AND d.lifecycle_status = %(state)s "
    "  AND d.{column} IS NOT NULL AND d.{column} <= %(today)s ORDER BY d.id")


def _due(conn: Any, tenant_id: str, state: str, column: str, today: date) -> list[int]:
    with conn.cursor() as cur:
        cur.execute(_DUE_SQL.format(column=column),
                    {"tenant": tenant_id, "state": state, "today": today})
        return [int(r["id"]) for r in cur.fetchall()]


def apply_dates(conn: Any, tenant_id: str, today: date) -> dict[str, int]:
    """Daily job, date half (BR-08). Pending documents whose effective date arrived
    become Hiệu lực (and get §3.1 re-checked by the transition's recompute); Hiệu lực
    documents whose expiry date arrived end Hết hiệu lực with the CASCADE_HET_HL
    cascade. A document whose state changed under us is skipped, not failed. A second
    run on the same day finds nothing. Caller commits."""
    out = {"effective": 0, "expired": 0, "skipped": 0}
    steps = ((V.LIFECYCLE_PENDING_EFFECTIVE, "effective_from", V.LIFECYCLE_EFFECTIVE,
              "effective"),
             (V.LIFECYCLE_EFFECTIVE, "effective_to", V.LIFECYCLE_EXPIRED, "expired"))
    for state, column, target, key in steps:
        for document_id in _due(conn, tenant_id, state, column, today):
            try:
                transition(conn, tenant_id, document_id, target, actor=SYSTEM_ACTOR,
                           reason=f"job ngày {today.isoformat()}")
                out[key] += 1
            except InvalidTransition as exc:
                logger.info("kb apply_dates skipped doc=%s: %s", document_id, exc.code)
                out["skipped"] += 1
    return out


def run_due_cutovers(conn: Any, tenant_id: str, today: date) -> dict[str, list]:
    """Daily job: deferred replacements (BR-10) — see :func:`replacement.run_due`."""
    from . import replacement

    return replacement.run_due(conn, tenant_id, today)


__all__ = [
    "ACTIVE_FAQ", "ACTIVE_STATES", "CASCADE_CODE", "InvalidTransition", "NON_TERMINAL",
    "STATE_LABEL_VI", "SYSTEM_ACTOR", "TRANSITIONS", "apply_dates", "check",
    "check_managed", "check_open",
    "classify_after_ingest", "classify_failed_upload", "db_today", "is_terminal", "load",
    "retract_active_faq",
    "run_due_cutovers", "state_by_date", "transition",
]
