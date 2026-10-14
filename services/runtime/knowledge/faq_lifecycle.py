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

logger = logging.getLogger(__name__)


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


__all__ = [
    "faq_id_for_message", "maybe_retract_faq", "record_faq_feedback",
    "retract_for_document", "thresholds", "unhelpful_in_window",
]
