"""The two reasoned ENDS of an FAQ — Huỷ (cancel) and Đã gỡ (remove) — which replace the
old "xoá FAQ" door (spec kb-doc-faq-lifecycle D-13, R-7, R-8, BR-16).

The requirement doc has no delete: an FAQ leaves either as **Huỷ** (not suitable, before
its first release, with a cancel reason CODE) or as **Đã gỡ** (a released FAQ the final
stage takes out, with a removal code). Both are terminal (R-2): the row, its revisions
and its journal stay; nothing is hard-deleted; the recorded attributes never change.

* :func:`cancel_faq` — R-7. Valid while the FAQ waits in the chain: at the first stage
  for its holders (or any later holder — skip-ahead), at a later stage for that stage's
  holders. Writes ``status = 'rejected'`` + the 6.3 attributes: ``cancel_by_level``
  (2 when the actor holds the final stage, else 1), ``cancel_stage`` (1 = cancelled at
  the first stage "Mở", 2 = later "Chờ duyệt"), ``cancel_reason_code`` (an ACTIVE
  ``kb_cancel_reason`` row — the tenant's own, else the shared default; ``ocr_only``
  codes only for ``source_kind = OCR``; ``requires_note`` ⇒ note mandatory, ≤ 500),
  ``cancel_note``, ``cancel_revision`` (the revision cancelled) and
  ``cancel_edited_before`` (content differs from its first version; NULL for a
  hand-added FAQ, where the question does not apply).
* :func:`remove_faq` — R-8 / UC10. Final stage only, ``published`` only:
  ``status = 'retracted'`` + ``removal_code = HR_GO_LE`` + the mandatory reason. The
  cascade codes are written by the document events (other stages), never here.

Both: department access + owner-lock (:mod:`department_access`), the row version claimed
first (D-12), ``first_decided_at`` on a first cancel, one ``kb_gate_log`` row with the
code as ``reason_code`` (R-24), and :func:`faq_approval.recompute_serving` (D-2).

:func:`delete_faq` / :class:`DeleteNotPermitted` stay importable (``faq_lifecycle``
re-exports them) but the door is retired: it always refuses.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from services.runtime.migrations._kb_vocab import (
    ORIGIN_MANUAL_AUTHOR, ORIGIN_MANUAL_LEAD, REMOVAL_LEAD_SINGLE, SOURCE_OCR,
)

from . import department_access as access
from . import faq_gate as gate, faq_store, kb_events
from .faq_lifecycle_store import set_lifecycle_fields

logger = logging.getLogger(__name__)

#: Upper bound of a cancel note / removal reason (requirement doc §6.3).
NOTE_MAX = 500


class DeleteNotPermitted(Exception):
    """The retired delete door refused (D-13). ``message_vi`` names the replacement."""

    def __init__(self, message_vi: str) -> None:
        super().__init__(message_vi)
        self.message_vi = message_vi


def delete_faq(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
               roles: Sequence[str], reason: str = "") -> dict[str, Any] | None:
    """Retired (D-13): the lifecycle has no delete. Always refuses, writes nothing."""
    logger.info("kb faq %s: delete refused (retired door) actor=%s", faq_id, actor)
    raise DeleteNotPermitted(
        "Không còn thao tác xoá FAQ — hãy Huỷ (kèm mã lý do) FAQ chưa duyệt, hoặc Gỡ "
        "(kèm lý do) FAQ đã duyệt. Lịch sử luôn được giữ.")


def cancel_reason(conn: Any, tenant_id: str, code: str) -> dict[str, Any] | None:
    """The ACTIVE ``kb_cancel_reason`` row for ``code`` (tenant's own wins over the
    shared default); ``None`` when unknown or archived."""
    with conn.cursor() as cur:
        cur.execute("SELECT code, label, counts_for_ai, ocr_only, requires_note, status "
                    "FROM kb_cancel_reason WHERE code = %s AND (tenant_id = %s OR "
                    "tenant_id IS NULL) ORDER BY tenant_id NULLS LAST LIMIT 1",
                    (str(code), tenant_id))
        row = cur.fetchone()
    return dict(row) if row is not None and row["status"] == "active" else None


def _note(value: Any, *, required: bool, message: str) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise ValueError(message)
    if len(text) > NOTE_MAX:
        raise ValueError(f"Ghi chú tối đa {NOTE_MAX} ký tự.")
    return text


def _edited_before(conn: Any, tenant_id: str, row: dict[str, Any]) -> bool | None:
    """Content differs from its FIRST version? (``da_sua_truoc_khi_huy``). NULL for a
    hand-added FAQ. The first version is the oldest ``kb_faq_revision`` snapshot (taken
    before the first change), or the row itself when it was never revised."""
    if str(row.get("origin_kind") or "") in (ORIGIN_MANUAL_AUTHOR, ORIGIN_MANUAL_LEAD):
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT question, answer FROM kb_faq_revision WHERE faq_id = %s AND "
                    "tenant_id = %s ORDER BY revision, id LIMIT 1", (int(row["id"]), tenant_id))
        first = cur.fetchone()
    if first is None:
        return False
    return (str(first["question"] or ""), str(first["answer"] or "")) != (
        str(row.get("question") or ""), str(row.get("answer") or ""))


def cancel_faq(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
               reason_code: str, note: str = "",
               row_version: int | None = None) -> dict[str, Any] | None:
    """Huỷ (R-7). Caller commits. ``None`` when the FAQ does not exist."""
    from . import faq_approval as fa

    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    fa.assert_not_terminal(row)
    chain = fa.chain_for_row(conn, tenant_id, row)
    stage = fa.pending_stage(chain, row)
    if stage is None:
        raise fa.ChainStateError(
            "Chỉ huỷ được FAQ đang chờ duyệt (Mở / Chờ duyệt). FAQ đã duyệt thì dùng Gỡ.",
            code="NOT_IN_CHAIN", status=str(row.get("status") or ""))
    scoped = access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    locked = access.final_stage_only(row)
    if fa.acted_through(chain, stage, scoped, final_only=locked) is None:
        raise fa.refusal_error(chain, stage, scoped or roles, final_only=locked)
    code = str(reason_code or "").strip().upper()
    reason = cancel_reason(conn, tenant_id, code) if code else None
    if reason is None:
        raise ValueError("Hãy chọn một mã lý do huỷ hợp lệ — huỷ FAQ bắt buộc có mã lý do.")
    if reason["ocr_only"] and str(row.get("source_kind") or "") != SOURCE_OCR:
        raise ValueError(f"Mã {code} chỉ dùng cho FAQ sinh từ văn bản OCR.")
    text = _note(note, required=bool(reason["requires_note"]),
                 message=f"Mã {code} bắt buộc nhập ghi chú (tối đa {NOTE_MAX} ký tự).")
    access.claim(conn, tenant_id, int(faq_id), row_version)
    level = 2 if fa.holds_final(chain, scoped) else 1
    first = chain[0].id == stage.id
    edited = _edited_before(conn, tenant_id, row)
    faq_store.add_revision(conn, tenant_id, int(faq_id), note=f"huỷ: {code}", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), status=gate.DECISION_REJECTED,
                         reject_reason=(text or str(reason["label"]))[:500], embedding=None,
                         bump_revision=True)
    set_lifecycle_fields(conn, tenant_id, int(faq_id), cancel_by_level=level,
                         cancel_stage=1 if first else 2, cancel_reason_code=code,
                         cancel_note=text or None, cancel_revision=int(row.get("revision") or 1),
                         cancel_edited_before=edited)
    fa.mark_first_decision(conn, tenant_id, row, gate.DECISION_REJECTED)
    fa.journal(conn, tenant_id, row, decision=gate.DECISION_REJECTED, stage=stage,
                actor=actor, roles=scoped, reason=code,
                detail=f"huỷ cấp {level} ở bước {stage.stage_key}: {text or reason['label']}")
    kb_events.faq_decided(conn, tenant_id, row, level=level, decision=gate.DECISION_REJECTED,
                          actor=actor, reason_code=code, note=text or str(reason["label"]))
    fa.recompute_serving(conn, tenant_id, row.get("source_document_id"), actor=actor)
    logger.info("kb faq %s cancelled code=%s level=%s actor=%s", faq_id, code, level, actor)
    return access.load_faq(conn, tenant_id, faq_id)


def remove_faq(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
               reason: str, row_version: int | None = None) -> dict[str, Any] | None:
    """Gỡ lẻ (R-8 / UC10). Caller commits. ``None`` when the FAQ does not exist."""
    from . import faq_approval as fa

    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    fa.assert_not_terminal(row)
    if str(row.get("status") or "") != faq_store.STATUS_PUBLISHED:
        raise fa.ChainStateError("Chỉ gỡ được FAQ đã duyệt. FAQ đang chờ duyệt thì dùng Huỷ.",
                                 code="NOT_PUBLISHED", status=str(row.get("status") or ""))
    text = _note(reason, required=True, message="Gỡ FAQ bắt buộc nhập lý do.")
    chain = fa.chain_for_row(conn, tenant_id, row)
    scoped = access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    final = chain[-1] if chain else None
    if final is not None and not fa.may_act(final, scoped):
        raise fa.refusal_error(chain, final, scoped or roles)
    access.claim(conn, tenant_id, int(faq_id), row_version)
    faq_store.add_revision(conn, tenant_id, int(faq_id), note="gỡ lẻ", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, int(faq_id), status=gate.DECISION_RETRACTED,
                         retract_reason=gate.REASON_MANUAL, bump_revision=True)
    set_lifecycle_fields(conn, tenant_id, int(faq_id), removal_code=REMOVAL_LEAD_SINGLE,
                         removal_note=text)
    fa.journal(conn, tenant_id, row, decision=gate.DECISION_RETRACTED, stage=final,
                actor=actor, roles=scoped, reason=REMOVAL_LEAD_SINGLE, detail=text)
    kb_events.faq_decided(conn, tenant_id, row, level=2, decision=gate.DECISION_RETRACTED,
                          actor=actor, reason_code=REMOVAL_LEAD_SINGLE)
    fa.recompute_serving(conn, tenant_id, row.get("source_document_id"), actor=actor)
    logger.info("kb faq %s removed actor=%s", faq_id, actor)
    return access.load_faq(conn, tenant_id, faq_id)


__all__ = ["DeleteNotPermitted", "NOTE_MAX", "cancel_faq", "cancel_reason", "delete_faq",
           "remove_faq"]
