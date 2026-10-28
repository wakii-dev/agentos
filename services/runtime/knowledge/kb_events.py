"""What follows a KB lifecycle event (spec kb-doc-faq-lifecycle R-5, R-15, R-16, D-2, D-11,
BR-06, BR-10, BR-15) — the ONE place the event writers call, so the pieces built in
parallel (``serving_gate``, ``replacement``, ``kb_warnings``, ``kb_notify``,
``faq_quality_metrics``) cannot drift apart per call site.

Orchestration + Observability component of the harness. Every function runs INSIDE
the caller's transaction and never commits: a rolled-back event leaves no serving
change, no cutover and no outbox row.

* :func:`after_serving_change` — after any event that can change a document's answer:
  ``serving_gate.recompute`` → BR-06 (a) "báo ngay" (``kb_warnings.on_serving_state``)
  → a deferred replacement whose new document now serves is cut over
  (``replacement.after_event``, BR-10 "theo sự kiện").
* :func:`faq_decided` / :func:`lead_changed` — an FAQ decision: the D-11 counter
  (``faq_quality_metrics.record_decision``) and the BR-15 notices (FAQ waiting for
  Cấp 2; Cấp 2 edited / cancelled what a Cấp 1 person approved or added).
* :func:`generation_done` — after FAQ generation commits its rows: ``ai_no_faq`` +
  "AI sinh 0 FAQ" or "FAQ đang ở Mở, chờ người upload duyệt".
* :func:`processing_failed` — an ingest ended ``failed``.

Notices are sent only for lifecycle-managed documents (``lifecycle_status`` set); the
counter counts every decision.
"""
from __future__ import annotations

import logging
from typing import Any

from psycopg.rows import dict_row

from services.runtime.migrations._kb_vocab import ORIGIN_AI, ORIGIN_LEAD
from services.runtime.migrations.kb_doc_faq_lifecycle_data import ROLE_LEAD

logger = logging.getLogger(__name__)

#: Journal decisions a Cấp 1 person writes on an FAQ (approve to the next step / add).
_LEVEL1_DECISIONS = ("stage_approved", "submitted")
_ACTIVE = ("candidate", "changes_requested", "published")


def _one(conn: Any, sql: str, params: Any) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        row = cur.fetchone()
    return dict(row) if row else None


def _managed(conn: Any, tenant_id: str, document_id: Any) -> dict[str, Any] | None:
    """The document's lifecycle facts, ``None`` for a pre-lifecycle / unknown row."""
    if document_id is None:
        return None
    row = _one(conn, "SELECT d.id, d.lifecycle_status, d.file_revision, d.ai_no_faq "
                     "FROM kb_document d JOIN kb_collection c ON c.id = d.collection_id "
                     "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
    return row if row and row["lifecycle_status"] is not None else None


# ── serving ──────────────────────────────────────────────────────────────────


def after_serving_change(conn: Any, tenant_id: str, document_id: int, *, actor: str,
                         cutover: bool = True):
    """Recompute serving, enqueue the BR-06 (a) notice, run a due deferred cutover.

    ``cutover=False`` for the replacement module's own recomputes (it is the cutover)."""
    from . import kb_warnings, replacement, serving_gate

    state = serving_gate.recompute(conn, tenant_id, int(document_id))
    kb_warnings.on_serving_state(conn, tenant_id, state)
    if cutover:
        replacement.after_event(conn, tenant_id, int(document_id), actor=actor)
    return state


# ── FAQ decisions ────────────────────────────────────────────────────────────


def level1_author(conn: Any, tenant_id: str, faq_id: int) -> str | None:
    """Who approved (Cấp 1) or added the FAQ — the latest such journal row's actor."""
    row = _one(conn, "SELECT actor FROM kb_gate_log WHERE tenant_id = %s AND "
                     "subject_kind = 'faq' AND subject_id = %s AND decision = ANY(%s) "
                     "AND actor <> '' ORDER BY id DESC LIMIT 1",
               (tenant_id, int(faq_id), list(_LEVEL1_DECISIONS)))
    return str(row["actor"]) if row else None


def lead_changed(conn: Any, tenant_id: str, row: dict[str, Any], *, actor: str,
                 action: str, reason: str = "") -> int | None:
    """BR-15: Cấp 2 edited / cancelled an FAQ a Cấp 1 person approved or added ⇒ that
    person is told. Caller decides that ``actor`` holds the final stage."""
    from . import kb_notify

    if _managed(conn, tenant_id, row.get("source_document_id")) is None:
        return None
    author = level1_author(conn, tenant_id, int(row["id"]))
    if not author or author.casefold() == str(actor or "").casefold():
        return None
    seq = row.get("display_seq")
    return kb_notify.emit(
        conn, tenant_id, kb_notify.EVENT_FAQ_CHANGED_BY_LEAD,
        document_id=int(row["source_document_id"]),
        dedupe_key=f"{int(row['id'])}:{action}:{int(row.get('revision') or 0)}",
        author=author, faq_id=int(row["id"]), faq_label=f"F{seq}" if seq else None,
        action=action, reason=reason or None)


def waiting_for_lead(conn: Any, tenant_id: str, document_id: Any) -> int | None:
    """BR-15: FAQ of the document now wait for Cấp 2 — one notice per document per day
    (count at the time of the first one; the Portal badges carry the live number)."""
    from . import kb_notify

    if _managed(conn, tenant_id, document_id) is None:
        return None
    from .business_date import BUSINESS_DATE_SQL

    row = _one(conn, f"SELECT {BUSINESS_DATE_SQL} AS day, count(*) AS n FROM kb_faq f "
                     "JOIN kb_approval_stage s ON s.id = f.approval_stage_id "
                     "WHERE f.tenant_id = %s AND f.source_document_id = %s "
                     "AND f.status = 'candidate' AND s.role = %s",
               (tenant_id, int(document_id), ROLE_LEAD))
    return kb_notify.emit(conn, tenant_id, kb_notify.EVENT_FAQ_WAITING_LEAD,
                          document_id=int(document_id),
                          dedupe_key=f"{int(document_id)}:{row['day'].isoformat()}",
                          count=max(int(row["n"]), 1))


def faq_decided(conn: Any, tenant_id: str, row: dict[str, Any], *, level: int,
                decision: str, actor: str, reason_code: str = "", note: str = "") -> None:
    """One FAQ decision was written: count it (D-11) and send what BR-15 asks."""
    from . import faq_quality_metrics

    faq_quality_metrics.record_decision(level=level, decision=decision,
                                        reason_code=reason_code,
                                        origin_kind=str(row.get("origin_kind") or ""))
    if decision in _LEVEL1_DECISIONS:
        waiting_for_lead(conn, tenant_id, row.get("source_document_id"))
    elif decision == "rejected" and int(level) >= 2:
        lead_changed(conn, tenant_id, row, actor=actor, action="cancel", reason=note)


def chain_level(chain: Any, stage: Any) -> int:
    """1-based position of ``stage`` in ``chain`` (Cấp 1 / Cấp 2)."""
    ids = [s.id for s in (chain or ())]
    return ids.index(stage.id) + 1 if stage is not None and stage.id in ids else 0


# ── generation / processing ──────────────────────────────────────────────────


def generation_done(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any] | None:
    """After FAQ generation wrote its rows (caller commits): ``ai_no_faq`` = no active
    AI FAQ; then "AI sinh 0 FAQ" (uploader + leads) or "N FAQ ở Mở" (uploader). One
    notice per file revision."""
    from . import kb_notify

    doc = _managed(conn, tenant_id, document_id)
    if doc is None:
        return None
    counts = _one(conn, "SELECT count(*) FILTER (WHERE status = ANY(%(active)s)) AS active, "
                        "count(*) FILTER (WHERE status = 'candidate') AS open FROM kb_faq "
                        "WHERE tenant_id = %(t)s AND source_document_id = %(d)s "
                        "AND origin_kind = ANY(%(ai)s)",
                  {"active": list(_ACTIVE), "t": tenant_id, "d": int(document_id),
                   "ai": [ORIGIN_AI, ORIGIN_LEAD]}) or {}
    none = int(counts.get("active") or 0) == 0
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET ai_no_faq = %s WHERE id = %s AND ai_no_faq <> %s",
                    (none, int(document_id), none))
    key = f"{int(document_id)}:{int(doc['file_revision'] or 1)}"
    if none:
        event, payload = kb_notify.EVENT_AI_NO_FAQ, {}
    elif int(counts.get("open") or 0):
        event, payload = kb_notify.EVENT_FAQ_WAITING_AUTHOR, {"count": int(counts["open"])}
    else:
        return {"ai_no_faq": False, "event": None}
    kb_notify.emit(conn, tenant_id, event, document_id=int(document_id), dedupe_key=key,
                   **payload)
    return {"ai_no_faq": none, "event": event}


def processing_failed(conn: Any, tenant_id: str, document_id: int,
                      reason: str = "") -> int | None:
    """BR-15: processing of a managed document failed ⇒ uploader + leads (once per file
    revision). A FRESH upload that never reached ``mark_ready`` is classified first
    (``doc_lifecycle.classify_failed_upload``) so it is managed: UC12 lets its uploader
    remove it, and this notice reaches them."""
    from . import doc_lifecycle, kb_notify

    doc_lifecycle.classify_failed_upload(conn, int(document_id))
    doc = _managed(conn, tenant_id, document_id)
    if doc is None:
        return None
    return kb_notify.emit(conn, tenant_id, kb_notify.EVENT_PROCESSING_ERROR,
                          document_id=int(document_id),
                          dedupe_key=f"{int(document_id)}:{int(doc['file_revision'] or 1)}",
                          reason=reason or None)


def flush_now() -> list[str]:
    """R-16: deliver what this context's committed events enqueued — call AFTER commit
    (``kb_notify.flush_emitted``; the daily job stays the backstop)."""
    from . import kb_notify

    return kb_notify.flush_emitted()


__all__ = ["after_serving_change", "chain_level", "faq_decided", "flush_now",
           "generation_done", "lead_changed", "level1_author", "processing_failed",
           "waiting_for_lead"]
