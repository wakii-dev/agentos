"""FAQ lifecycle driven by reader feedback (spec R-25, R-28, T-17, T-21; ADR-0055 §6c).

Rule, as approved by B on 2026-10-08: **an FAQ that collects ≥ 3 👎 inside 30 days is
retracted from T1 automatically.** It is not deleted and not hidden — T2 (retrieval +
LLM + verifier) still answers the same question from the source document, so a
mis-worded FAQ degrades the answer path, it does not remove the capability.

Both numbers are config (``config_flags_extra.kb_faq_retract_threshold`` /
``…_window_days``), never literals in the logic.

Wiring contract for the feedback route (``routes_kb_chat.message_feedback``, owned by
the chat track — this module is deliberately import-only):

    faq_id = faq_lifecycle.faq_id_for_message(conn, tenant_id, message_id)
    if faq_id is not None:
        faq_lifecycle.record_faq_feedback(conn, tenant_id, faq_id, body.value == 1)

:func:`record_faq_feedback` records the vote and calls :func:`maybe_retract_faq`
itself, so the caller has exactly one thing to do. Everything is idempotent per
``(faq_id, message_id)``: a reader toggling 👎 → 👍 → 👎 cannot manufacture a
retraction (the unique index collapses repeats of the same message).
"""
from __future__ import annotations

import logging
from typing import Any

from . import faq_gate as gate, faq_store
from .faq_delete import DeleteNotPermitted, delete_faq  # R-32, §6.2 split; re-exported  # noqa: F401

logger = logging.getLogger(__name__)

# ── R-1: the FAQ ↔ document lifecycle invariant ──────────────────────────────
#
# **Published FAQ ⇒ its source document is live.** The serving predicate
# (``ai/kb_faq_sql.FAQ_SQL``) joins ``kb_document`` and requires ``d.status =
# 'ready'`` plus an open effective window, so an FAQ left reading ``published``
# behind a document that left service is not "slightly stale" — it is INVISIBLE
# while still claiming to be live in every admin screen and count. The KB then
# answers "chưa tìm thấy văn bản" to a question it holds an HR-approved answer
# for: silent loss at a lifecycle boundary (rules §0 invariant 4).
#
# That is not hypothetical. On CI, three documents were archived on 2026-10-15 by
# ``source_store.archive_document`` (the connector-sync deletion path), which
# flipped the status and evicted the answer cache but did NOT retract the 209 FAQ
# derived from them. Two days later the golden run scored 0.6813 with 59 of 87
# wrong turns traceable to exactly those rows (``docs/_handoff/
# kb-golden-90-diagnosis.md`` §3.1).
#
# Enforcement is deliberately BOTH edge- and level-triggered, the controller shape
# rather than a pile of hooks:
#
# * **edge** — every writer that moves ``kb_document.status`` calls
#   :func:`sync_for_document` in the SAME transaction as its own write, so the
#   invariant never has an observable gap (R-1 "trong cùng giao dịch");
# * **level** — :func:`sweep_unservable` reconciles from STATE, not from an event,
#   so a writer that forgets (or a status changed by hand in SQL, or a path added
#   next quarter) is corrected at the next boot instead of rotting silently, and
#   :func:`count_published_unservable` makes the drift a number before it is a
#   wrong answer.
#
# Why Python and not a DB trigger: the rule is not a column flip. One retraction
# snapshots ``kb_faq_revision``, bumps the revision, journals ``kb_gate_log``
# (which is also the Prometheus decision counter) and retracts the derived facts;
# the restore re-runs the publish gate's span verification. Re-spelling that in
# PL/pgSQL would be a SECOND implementation of the same rule in a second language
# — precisely the "two writers that can disagree" failure ``supersede_cascade``
# exists to prevent — so the trigger option was rejected and no migration added.

#: Journal actor for a decision the lifecycle took BY ITSELF (no human, no
#: feedback). It is what makes the auto-retraction reversible and the human one
#: permanent: a row carrying this actor may be restored by :func:`restore_for_document`,
#: anything a person decided is never undone by a status flip.
ACTOR_LIFECYCLE = "lifecycle"

#: The ONE ``retract_reason`` this module may undo — "the source left service with
#: nothing behind it" (``supersede_cascade.RETRACT_REASON_NOT_LIVE``). Everything
#: else in the vocabulary is a judgement about CONTENT that a returning document
#: does not answer: ``manual`` (a human pulled it), ``negative_feedback`` (readers
#: voted it wrong), ``conflict`` (two sources disagree), ``source_changed`` (the
#: text moved — the publish gate re-proposes and re-verifies those, R-24).
RESTORABLE_REASON = gate.REASON_SOURCE_NOT_LIVE

#: "The source document is not live" has a SQL twin in :mod:`faq_unservable`
#: (``NOT_LIVE_SQL``) used by the drift count and the sweep. The PYTHON authority is
#: and stays :func:`faq_gate.verify_source_live` — status plus both ends of the
#: effective window — which is what :func:`sync_for_document` below asks.

#: Every module that writes ``kb_document.status``, by the ground it writes for.
#: Pinned by ``services/tests/test_kb_faq_lifecycle_invariant.py``, which AST-walks
#: each one and fails when it does not call an enforcement door — the same posture
#: as ``test_guard_surfaces.py``, and the reason a NEW status writer cannot land
#: without the cascade the way ``archive_document`` did.
STATUS_WRITER_MODULES: dict[str, str] = {
    # admin PATCH /kb/documents/{id} — archive, or close the effective window
    "document_patch": "services.api._kb_db",
    # connector sync — the external record was deleted (archive) or came back (restore)
    "source_sync": "services.runtime.knowledge.source_store",
    # ingest terminal status — ready / incomplete / ocr_review (the content gate)
    "ingest_terminal": "services.runtime.knowledge.doc_quality",
    # ingest failure — a live document re-ingested and the run died
    "ingest_failure": "services.runtime.knowledge.ingest",
    # Temporal ingest activity — an interrupted run marked failed
    "ingest_activity": "services.runtime.activities.kb_ingest",
    # re-ingest CLI — hands a live document back to the pipeline as `processing`
    "reingest": "services.runtime.knowledge.kb_reingest",
    # OCR review decision — the ONLY door out of `ocr_review`, in both directions
    # (`ready` must restore what the ingest terminal status retracted). Registered at
    # the ROUTE because `doc_ingest` is exactly at its 500-LOC budget (TD-0472).
    "ocr_review": "services.api.routes_kb_ocr",
    # supersede (explicit grounds + in-document date) — the pre-existing cascade
    "supersede": "services.runtime.knowledge.supersede_cascade",
}

#: The enforcement doors. Two shapes of ONE rule, both landing in
#: :func:`retract_for_document`: this module's per-document reconcile, and
#: ``supersede_cascade.retract_derived_for`` (the multi-document retract-only form a
#: supersede pass needs). A writer satisfies the invariant by calling either.
ENFORCEMENT_CALLS: tuple[str, ...] = ("sync_for_document", "retract_derived_for")


def thresholds() -> tuple[int, int]:
    """``(unhelpful_threshold, window_days)`` from config — the auto-retract rule.

    Public because the edit screen shows "n/3 👎 trong 30 ngày" next to each FAQ and
    must read the same numbers the retraction uses.
    """
    from services.api.config_flags_extra import (
        kb_faq_retract_threshold,
        kb_faq_retract_window_days,
    )

    return kb_faq_retract_threshold(), kb_faq_retract_window_days()


def _thresholds() -> tuple[int, int]:
    return thresholds()


def faq_id_for_message(conn: Any, tenant_id: str, message_id: str) -> int | None:
    """Which published FAQ answered ``message_id`` — or ``None`` if not a T1 answer.

    Resolution order:

    1. ``citations[0].faq_id`` when the answer frame carries it (exact, preferred);
    2. otherwise, derive it from the citation's ``document_id`` + ``section_path``
       for a ``tier='T1_faq'`` message. If that matches more than one FAQ the answer
       is **ambiguous and we return ``None``** — a 👎 must never be charged to a
       guessed row, because the consequence is retracting live content.

    Path 2 exists only because ``kb_answer_frames.citation_from_faq`` does not yet
    emit ``faq_id``; adding ``"faq_id": faq.id`` there makes every lookup exact.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT tier, citations FROM kb_message "
            "WHERE id = %s AND tenant_id = %s AND role = 'assistant'",
            (str(message_id), tenant_id))
        row = cur.fetchone()
    if row is None or str(row.get("tier") or "") != "T1_faq":
        return None
    citations = row.get("citations")
    if not isinstance(citations, (list, tuple)) or not citations:
        return None
    first = citations[0] if isinstance(citations[0], dict) else {}
    explicit = first.get("faq_id")
    if isinstance(explicit, int) and explicit > 0:
        return explicit
    document_id, section_path = first.get("document_id"), first.get("section_path")
    if not document_id:
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM kb_faq WHERE tenant_id = %s AND source_document_id = %s "
            "  AND section_path = %s AND status IN ('published', 'retracted') LIMIT 2",
            (tenant_id, int(document_id), str(section_path or "")))
        rows = cur.fetchall()
    if len(rows) != 1:
        if rows:
            logger.info("faq feedback: message %s maps to %d FAQ rows — ambiguous, "
                        "feedback not attributed", message_id, len(rows))
        return None
    return int(rows[0]["id"])


def record_faq_feedback(conn: Any, tenant_id: str, faq_id: int, helpful: bool,
                        *, message_id: str | None = None) -> dict[str, Any]:
    """Record one 👍/👎 on an FAQ and auto-retract when the window threshold is hit.

    Returns ``{recorded, unhelpful_in_window, threshold, window_days, retracted}``.
    Caller commits. A vote on an FAQ of another tenant is a no-op (``recorded`` is
    ``False``) — never an exception, so a stale FE id cannot fail a feedback click.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT id, status FROM kb_faq WHERE id = %s AND tenant_id = %s",
                    (int(faq_id), tenant_id))
        row = cur.fetchone()
    if row is None:
        logger.info("faq feedback: faq %s not in tenant %r — ignored", faq_id, tenant_id)
        return {"recorded": False, "unhelpful_in_window": 0, "retracted": False,
                "threshold": _thresholds()[0], "window_days": _thresholds()[1]}
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_faq_feedback (faq_id, tenant_id, helpful, message_id) "
            "VALUES (%s, %s, %s, %s) "
            # The arbiter is a PARTIAL unique index, so its predicate must be
            # restated for Postgres to infer it. A row with no message_id cannot
            # conflict (it is outside the index) and is simply appended.
            "ON CONFLICT (faq_id, message_id) WHERE message_id IS NOT NULL "
            "DO UPDATE SET helpful = EXCLUDED.helpful, created_at = NOW()",
            (int(faq_id), tenant_id, bool(helpful), message_id or None))
    result = maybe_retract_faq(conn, tenant_id, faq_id)
    result["recorded"] = True
    return result


def unhelpful_in_window(conn: Any, tenant_id: str, faq_id: int, window_days: int) -> int:
    """Count of 👎 on ``faq_id`` within the trailing ``window_days``."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM kb_faq_feedback "
            "WHERE tenant_id = %s AND faq_id = %s AND NOT helpful "
            "  AND created_at >= NOW() - make_interval(days => %s)",
            (tenant_id, int(faq_id), int(window_days)))
        return int(cur.fetchone()["n"])


def maybe_retract_faq(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any]:
    """Retract ``faq_id`` from T1 when its 👎 count in the window reaches the threshold.

    Only a ``published`` row is retracted; calling this on an already-retracted FAQ is
    a cheap no-op (so the feedback route can call it unconditionally). Caller commits.
    """
    threshold, window_days = _thresholds()
    count = unhelpful_in_window(conn, tenant_id, faq_id, window_days)
    out: dict[str, Any] = {"unhelpful_in_window": count, "threshold": threshold,
                           "window_days": window_days, "retracted": False}
    if count < threshold:
        return out
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None or row["status"] != "published":
        return out
    detail = f"{count} lượt 👎 trong {window_days} ngày (ngưỡng {threshold})"
    faq_store.add_revision(conn, tenant_id, faq_id,
                           note=f"auto-retract: {gate.REASON_FEEDBACK}",
                           edited_by="system")
    if not faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                                retract_reason=gate.REASON_FEEDBACK, bump_revision=True):
        return out
    faq_store.log_gate(
        conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
        decision=gate.DECISION_RETRACTED, subject_id=int(faq_id),
        document_id=row.get("source_document_id"),
        section_path=str(row.get("section_path") or ""),
        reason_code=gate.REASON_FEEDBACK, detail=detail,
        gate_version=_gate_version(), actor="system")
    logger.info("kb faq %s auto-retracted (%s)", faq_id, detail)
    out["retracted"] = True
    return out


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def retract_for_document(conn: Any, tenant_id: str, document_id: int, *,
                         reason: str, actor: str = "system") -> list[int]:
    """Pull every live FAQ derived from ``document_id`` out of T1.

    Used when the document itself leaves service (superseded by a newer in-document
    date, archived, or past ``effective_to``): condition 5 of the gate says nothing
    derived from a dead document may be served, and that must hold for rows that were
    published while it was alive (R-24 §5, ADR-0055 §3.5).
    """
    from . import fact_store

    retracted: list[int] = []
    for row in faq_store.list_faq(conn, tenant_id, document_id=document_id, limit=500):
        if row["status"] != "published":
            continue
        faq_id = int(row["id"])
        faq_store.add_revision(conn, tenant_id, faq_id, note=f"retract: {reason}",
                               edited_by=actor)
        if not faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                                    retract_reason=reason, bump_revision=True):
            continue
        faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                           decision=gate.DECISION_RETRACTED, subject_id=faq_id,
                           document_id=int(document_id),
                           section_path=str(row.get("section_path") or ""),
                           reason_code=reason,
                           detail="văn bản nguồn không còn hiệu lực",
                           gate_version=_gate_version(), actor=actor)
        retracted.append(faq_id)
    fact_store.retract_facts_for_document(conn, tenant_id, document_id, reason=reason)
    return retracted


def _tenant_of_document(conn: Any, document_id: int) -> str | None:
    """Which tenant owns ``document_id`` (``kb_document`` has no tenant column).

    Resolved here so a writer that does not carry a tenant — ``doc_ingest.mark_failed``
    takes only ``(conn, document_id, error_code)`` — can still enforce the invariant
    without threading a tenant through its callers.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT c.tenant_id FROM kb_document d "
            "JOIN kb_collection c ON c.id = d.collection_id WHERE d.id = %s",
            (int(document_id),))
        row = cur.fetchone()
    return str(row["tenant_id"]) if row else None


def _db_today(conn: Any) -> Any:
    """The BUSINESS date read from the DATABASE (``business_date.BUSINESS_DATE_SQL``,
    BR-08: 00:00 local) — the only clock allowed to decide liveness.

    ONE clock, one answer. Every other effective-window decision in the platform is
    made in SQL against that same expression: the serving predicate
    (``ai/kb_faq_sql.FAQ_SQL``), retrieval (``knowledge/hybrid``), the answer-cache
    ACL, and this module's own drift query (``faq_unservable.NOT_LIVE_SQL``). The API
    and worker processes need not share the database server's timezone, and with two
    clocks a window closed in the hours between them is read BOTH ways: the sweep
    selects a document the reconcile then calls live (restore → the gauge can never
    reach zero), or the reconcile retracts an FAQ the serving SQL still answers from
    (silent loss — the thing R-1 exists to prevent).

    This is the guarantee ``_kb_db.update_document`` used to hold on its own with a
    ``SELECT CURRENT_DATE``; it belongs here instead, so every writer gets it (BR-08).
    """
    from .business_date import business_today

    return business_today(conn)


def sync_for_document(conn: Any, document_id: int, *, tenant_id: str | None = None,
                      reason: str = RESTORABLE_REASON,
                      actor: str = ACTOR_LIFECYCLE) -> dict[str, Any]:
    """Make "published FAQ ⇒ source document live" true for ONE document (R-1).

    **The enforcement door.** Called by every writer that moves
    ``kb_document.status``, AFTER its own write and inside the same transaction, so
    the invariant has no observable gap. Returns
    ``{tenant_id, live, retracted, restored}``; the caller commits.

    STATE-based, not event-based: it reads what the row now holds and reconciles
    both directions, so a writer only has to say "this document's status may have
    moved" — it does not have to know WHICH transition happened, and calling it
    twice, or on a document that did not change, is a cheap no-op. That is what lets
    the same function serve the archive path, the restore path, the ingest terminal
    status and the admin PATCH without a branch per caller.

    * not live ⇒ retract the derived rows through :func:`retract_for_document`
      (revision + journal + facts), with ``reason`` defaulting to the one
      restorable ground;
    * live ⇒ put back what the LIFECYCLE retracted, through
      :func:`restore_for_document` (human decisions are never undone).

    A document that no longer exists, or whose collection is gone, is reported as
    ``live=None`` and touched nothing — never an exception, because this runs inside
    other people's transactions and must not turn a legitimate ingest failure into
    a crash.
    """
    tenant = tenant_id or _tenant_of_document(conn, int(document_id))
    out: dict[str, Any] = {"tenant_id": tenant, "live": None,
                           "retracted": [], "restored": []}
    if tenant is None:
        return out
    doc = gate.load_document(conn, tenant, int(document_id))
    if doc is None:
        return out
    today = _db_today(conn)
    live = gate.verify_source_live(doc, today=today)
    out["live"] = bool(live.ok)
    if live.ok:
        out["restored"] = restore_for_document(conn, tenant, int(document_id),
                                               actor=actor, today=today)
    else:
        out["retracted"] = retract_for_document(conn, tenant, int(document_id),
                                                reason=reason, actor=actor)
    if out["retracted"] or out["restored"]:
        logger.info("kb faq lifecycle sync tenant=%s doc=%s live=%s retracted=%s "
                    "restored=%s actor=%s", tenant, document_id, out["live"],
                    out["retracted"], out["restored"], actor)
    return out


def _section_text(doc: dict[str, Any], sections: dict[int, dict[str, Any]],
                  row: dict[str, Any]) -> str:
    """The text an FAQ's spans are verified against — its section, else the document.

    Mirrors ``api._kb_faq_db.source_text``: a row with no section link (or whose
    section row vanished in a re-ingest) is verified against the whole document
    rather than refused, so a correct answer is not dropped for a bookkeeping
    reason.
    """
    content = str(doc.get("content") or "")
    section_id = row.get("section_id")
    if not section_id:
        return content
    section = sections.get(int(section_id))
    return str(section["text"]) if section else content


def restore_for_document(conn: Any, tenant_id: str, document_id: int, *,
                         actor: str = ACTOR_LIFECYCLE,
                         today: Any = None) -> list[int]:
    """Put back the FAQ the LIFECYCLE retracted when ``document_id`` became live again.

    Reversibility is half of R-1: archiving a document by mistake (or a connector
    reporting a record deleted for one sync) must not permanently destroy 209
    HR-approved answers. Restoring is therefore automatic — but only for rows whose
    ``retract_reason`` is :data:`RESTORABLE_REASON`. A human retraction, a
    feedback retraction and a conflict retraction all stay retracted: a document
    coming back says nothing about the judgement that pulled them.

    It is a GATE run, not a status flip (the distinction ``_kb_db.update_document``
    was written to protect): the source must verify live again, and the row's stored
    ``answer_spans`` must still appear VERBATIM in the current section text — so an
    archive → re-ingest → restore sequence that changed the wording cannot put an
    ungrounded answer back in front of employees. A row that fails either check is
    left retracted for the publish gate to re-propose, never half-restored.

    Re-embeds only a row that LOST its embedding (a retraction does not clear it),
    because the sweep may walk hundreds of rows and an embedding call per row would
    make boot-time reconciliation an outage of its own.

    ``today`` is the database's BUSINESS date (see :func:`_db_today`); it is read
    here when a caller does not hand one down, so a direct call cannot silently fall
    back to the process clock.

    Opens with a one-row existence probe because the common caller is the INGEST
    terminal-status writer: for the overwhelming majority of documents there is
    nothing to restore, and that case must not pay for a section split plus an
    admin-shaped listing query on every single ingest.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT 1 FROM kb_faq WHERE tenant_id = %s AND source_document_id = %s "
            "  AND status = 'retracted' AND retract_reason = %s LIMIT 1",
            (tenant_id, int(document_id), RESTORABLE_REASON))
        if cur.fetchone() is None:
            return []
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None or not gate.verify_source_live(
            doc, today=today if today is not None else _db_today(conn)).ok:
        return []
    sections = {int(s["id"]): s for s in gate.load_sections(
        conn, tenant_id, int(document_id), str(doc.get("content") or "")).values()}
    doc_scopes = [int(s) for s in (doc.get("scope_ids") or [])]
    version = _gate_version()
    restored: list[int] = []
    for row in faq_store.list_faq(conn, tenant_id, status="retracted",
                                  document_id=int(document_id), limit=500):
        if str(row.get("retract_reason") or "") != RESTORABLE_REASON:
            continue
        text = _section_text(doc, sections, row)
        spans = [s for s in (row.get("answer_spans") or []) if isinstance(s, str)]
        check = (gate.verify_spans(text, spans) if spans
                 else gate.verify_manual_claims(str(row.get("answer") or ""), text))
        if not check.ok:
            logger.info("kb faq %s not restored: %s", row["id"], check.detail)
            continue
        faq_id = int(row["id"])
        if faq_store.published_rivals(
                conn, tenant_id, question=str(row.get("question") or ""),
                scope_ids=[int(s) for s in (row.get("scope_ids") or [])],
                exclude_id=faq_id):
            logger.info("kb faq %s not restored: another published FAQ answers the "
                        "same question in an overlapping scope", faq_id)
            continue
        faq_store.add_revision(conn, tenant_id, faq_id,
                               note=f"restore: {RESTORABLE_REASON}", edited_by=actor)
        fields: dict[str, Any] = {"status": "published", "retract_reason": None,
                                  "bump_revision": True}
        if not row.get("has_embedding"):
            fields["embedding"] = faq_store.embed_question(str(row.get("question") or ""))
        if not faq_store.update_faq(conn, tenant_id, faq_id, **fields):
            continue
        faq_store.write_applicability(conn, tenant_id, faq_id, doc_scopes)
        faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                           decision=gate.DECISION_RESTORED, subject_id=faq_id,
                           document_id=int(document_id),
                           section_path=str(row.get("section_path") or ""),
                           reason_code=RESTORABLE_REASON,
                           detail="văn bản nguồn đã phục vụ lại",
                           gate_version=version, actor=actor)
        restored.append(faq_id)
    return restored


__all__ = [
    "ACTOR_LIFECYCLE", "ENFORCEMENT_CALLS", "RESTORABLE_REASON",
    "STATUS_WRITER_MODULES", "DeleteNotPermitted", "delete_faq", "faq_id_for_message",
    "maybe_retract_faq", "record_faq_feedback", "restore_for_document",
    "retract_for_document", "sync_for_document", "thresholds", "unhelpful_in_window",
]
