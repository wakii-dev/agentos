"""The FAQ doors outside the chain verdicts — send back, re-enter, retract, restore,
acknowledge — split out of :mod:`services.api._kb_faq_db` for the 500-LOC budget
(rules.md §6.2). NOT a second path: ``_kb_faq_db`` re-exports every function here and
stays the one module the routes call; helpers are imported from it at call time.

Each door runs the department rule (D-5) and the version claim (D-12) before it writes.
Under a chain (lifecycle) the historical doors are CLOSED (spec v2 R-34 / D-20): HTTP
``retract`` / ``restore`` / ``acknowledge`` answer 409 ``RETRACT_DISABLED`` /
``RESTORE_DISABLED`` / ``ACKNOWLEDGE_DISABLED`` and ``request_changes`` 409
``SEND_BACK_DISABLED`` (D-4) — Gỡ is ``POST /kb/faq/{id}/remove``. Tenants without a
chain keep them.
"""
from __future__ import annotations

from typing import Any, Sequence

from services.runtime.knowledge import department_access as access
from services.runtime.knowledge import faq_approval, faq_gate as gate, faq_store

#: v2 R-34: the historical doors refused on a lifecycle (chain) FAQ — door → 409 code.
DISABLED_UNDER_CHAIN = {"retract": "RETRACT_DISABLED", "restore": "RESTORE_DISABLED",
                        "acknowledge": "ACKNOWLEDGE_DISABLED"}
_DISABLED_TEXT = {"retract": "Thu hồi kiểu cũ", "restore": "Khôi phục",
                  "acknowledge": "“Xác nhận vẫn đúng”"}


def _refuse_under_chain(conn: Any, tenant_id: str, row: dict[str, Any], door: str) -> None:
    """409 when ``row`` is governed by a chain: the door does not exist in the lifecycle."""
    if faq_approval.chain_for_row(conn, tenant_id, row):
        raise faq_approval.ChainStateError(
            f"{_DISABLED_TEXT[door]} không còn dùng cho FAQ theo vòng đời — FAQ Đã duyệt "
            "chỉ sửa hoặc gỡ (Trưởng bộ phận).", code=DISABLED_UNDER_CHAIN[door],
            status=str(row.get("status") or ""))


def _core() -> Any:
    """``_kb_faq_db`` at call time (it imports this module at its end)."""
    from . import _kb_faq_db

    return _kb_faq_db


def _claim_scoped(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
                  roles: Sequence[str], row_version: int | None) -> dict[str, Any] | None:
    """Department rule (D-5) + version claim (D-12) FIRST, for the doors whose engine
    takes neither; ``None`` when the FAQ does not exist."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is not None:
        access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
        access.claim(conn, tenant_id, int(faq_id), row_version)
    return row


def request_changes(conn: Any, tenant_id: str, faq_id: int, *, note: str, actor: str,
                    roles: Sequence[str] = (),
                    row_version: int | None = None) -> dict[str, Any] | None:
    """:func:`faq_approval.request_changes` — 409 ``SEND_BACK_DISABLED`` under a chain."""
    if _claim_scoped(conn, tenant_id, faq_id, actor=actor, roles=roles,
                     row_version=row_version) is None:
        return None
    return faq_approval.request_changes(conn, tenant_id, faq_id, note=note, actor=actor,
                                        roles=roles)


def submit(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
           row_version: int | None = None) -> dict[str, Any] | None:
    """:func:`faq_approval.submit` behind the version claim (the engine bumps again)."""
    if _claim_scoped(conn, tenant_id, faq_id, actor=actor, roles=roles,
                     row_version=row_version) is None:
        return None
    return faq_approval.submit(conn, tenant_id, faq_id, actor=actor, roles=roles)


def _assert_cleared_chain(conn: Any, tenant_id: str, row: dict[str, Any]) -> None:
    """``restore`` / ``acknowledge`` write ``published``: refuse (409) a row still waiting
    at a stage, or one never released — the chain is the ONE door onto T1 (R-19)."""
    chain = faq_approval.chain_for_row(conn, tenant_id, row)
    if not chain:
        return
    stage = faq_approval.pending_stage(chain, row)
    if stage is not None:
        raise _core().TransitionError(
            f"FAQ đang chờ duyệt ở bước “{stage.label}” — hãy duyệt theo chuỗi phê duyệt, "
            "không khôi phục/xác nhận trực tiếp.", status=str(row.get("status") or ""))
    if not row.get("published_at"):
        raise _core().TransitionError(
            "FAQ này chưa từng được phát hành — hãy gửi duyệt lại (submit) và đi qua "
            "chuỗi phê duyệt thay vì khôi phục trực tiếp.",
            status=str(row.get("status") or ""))


def retract(conn: Any, tenant_id: str, faq_id: int, *, actor: str, reason: str = "",
            roles: Sequence[str] | None = None,
            row_version: int | None = None) -> dict[str, Any] | None:
    """Take an FAQ out of T1 (historical). From HTTP (``roles`` given) under a chain: 409
    ``RETRACT_DISABLED`` (R-34; Gỡ is ``faq_delete.remove_faq``)."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    if roles is not None:
        _refuse_under_chain(conn, tenant_id, row, "retract")
    if roles is not None:   # no chain: the department rule still holds (D-5)
        access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    access.claim(conn, tenant_id, int(faq_id), row_version)
    faq_store.add_revision(conn, tenant_id, faq_id, note="gỡ thủ công", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                         retract_reason=gate.REASON_MANUAL, bump_revision=True)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RETRACTED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       detail=(reason or "quản trị KB gỡ")[:500],
                       gate_version=_core()._gate_version(), actor=actor)
    # D-2: a published FAQ left T1 — the serving flag / BR-06 (a) in the same transaction.
    faq_approval.recompute_serving(conn, tenant_id, row.get("source_document_id"), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def restore(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
            roles: Sequence[str] | None = None,
            row_version: int | None = None) -> dict[str, Any] | None:
    """Re-admit a pre-lifecycle retracted FAQ if it still passes the gate. Huỷ / Đã gỡ
    never come back (R-2); from HTTP the final stage of its department decides."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    if roles is not None:
        _refuse_under_chain(conn, tenant_id, row, "restore")
        _core()._assert_governed_write(conn, tenant_id, row, actor=actor, roles=roles)
    faq_approval.assert_not_terminal(row)
    if str(row.get("status") or "") == faq_store.STATUS_PUBLISHED:
        raise _core().TransitionError("FAQ đang được phục vụ — không cần khôi phục.",
                                      status=faq_store.STATUS_PUBLISHED)
    _assert_cleared_chain(conn, tenant_id, row)
    access.claim(conn, tenant_id, int(faq_id), row_version)
    document_id = row.get("source_document_id")
    if not document_id:
        raise ValueError("FAQ không còn liên kết văn bản nguồn — không thể khôi phục.")
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        raise ValueError("Không tìm thấy văn bản nguồn — không thể khôi phục.")
    live = gate.verify_source_live(doc)
    if not live.ok:
        raise ValueError(live.detail)
    check = _core().row_grounding(conn, tenant_id, row)
    if not check.ok:
        raise ValueError(check.detail)
    rivals = faq_store.published_rivals(
        conn, tenant_id, question=str(row.get("question") or ""),
        scope_ids=[int(s) for s in (row.get("scope_ids") or [])], exclude_id=int(faq_id))
    if rivals:
        raise ValueError(
            "Đang có FAQ khác xuất bản cho cùng câu hỏi trong cùng phạm vi "
            f"(#{rivals[0]['id']}) — xử lý mâu thuẫn trước khi khôi phục.")
    faq_store.add_revision(conn, tenant_id, faq_id, note="khôi phục", edited_by=actor)
    faq_store.update_faq(
        conn, tenant_id, faq_id, status="published", retract_reason=None,
        reject_reason=None, review_note=None, needs_review=False,
        needs_review_reason=None,
        embedding=faq_store.embed_question(str(row.get("question") or "")),
        bump_revision=True)
    faq_store.write_applicability(conn, tenant_id, faq_id,
                                  [int(s) for s in (doc.get("scope_ids") or [])])
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RESTORED, subject_id=int(faq_id),
                       document_id=int(document_id),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       gate_version=_core()._gate_version(), actor=actor)
    faq_approval.recompute_serving(conn, tenant_id, document_id, actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def acknowledge(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
                roles: Sequence[str] | None = None,
                row_version: int | None = None) -> dict[str, Any] | None:
    """Clear ``needs_review`` after a human re-checked a manual FAQ (R-28) against the
    CURRENT source. Clears the flag and nothing else (TD-0710)."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    if roles is not None:
        _refuse_under_chain(conn, tenant_id, row, "acknowledge")
        _core()._assert_governed_write(conn, tenant_id, row, actor=actor, roles=roles)
    _assert_cleared_chain(conn, tenant_id, row)
    if not row.get("needs_review"):
        raise _core().TransitionError("FAQ này không có cảnh báo “cần xem lại” để xác nhận.",
                                      status=str(row.get("status") or ""))
    access.claim(conn, tenant_id, int(faq_id), row_version)
    text, _path = _core().source_text(conn, tenant_id, row)
    outcome = gate.verify_manual_claims(str(row.get("answer") or ""), text)
    if not outcome.ok:
        raise ValueError(outcome.detail)
    section_hash = None
    doc = gate.load_document(conn, tenant_id, int(row["source_document_id"])) \
        if row.get("source_document_id") else None
    if doc is not None and row.get("section_id"):
        sections = gate.load_sections(conn, tenant_id, int(doc["id"]),
                                      str(doc.get("content") or ""))
        for section in sections.values():
            if int(section["id"]) == int(row["section_id"]):
                section_hash = section.get("content_hash")
    faq_store.update_faq(conn, tenant_id, faq_id, needs_review=False,
                         needs_review_reason=None, source_content_hash=section_hash,
                         review_note=None, edited_by=actor, touch_edited_at=True)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RESTORED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       detail="đã xác nhận sau khi nguồn thay đổi",
                       gate_version=_core()._gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = ["DISABLED_UNDER_CHAIN", "acknowledge", "request_changes", "restore", "retract",
           "submit"]
