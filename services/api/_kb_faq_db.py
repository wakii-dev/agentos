"""DB helpers for the FAQ edit screen (spec R-28, T-21; ADR-0055 §6b).

Thin API-side layer over the runtime stores (``knowledge.faq_store`` /
``faq_gate`` / ``faq_lifecycle``) — deliberately NOT a second implementation: a
human edit and an automatic publish must write the same row shape, the same
revision history and the same gate journal, or the two paths drift (which is how a
"manual" row would end up unservable or unauditable).

What this module adds on top of the stores is the **manual-edit contract**:

* the source link is MANDATORY (``source_document_id``) — a manual FAQ without a
  document behind it has no evidence and would be unverifiable (ADR-0055 §6b);
* a human may rephrase, but every number and date in the answer must exist in the
  source section (:func:`services.runtime.knowledge.faq_gate.verify_manual_claims`).
  Failing that, the save is REFUSED with a Vietnamese message, never saved-with-a-
  warning;
* editing flips ``origin='manual'`` and records ``edited_by``/``edited_at`` plus a
  revision, which is what makes regeneration skip the row afterwards.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_lifecycle, faq_store

logger = logging.getLogger("agentops.api._kb_faq_db")

#: Fields of ``kb_faq`` the edit screen may change.
EDITABLE = ("question", "answer", "paraphrases", "effective_from", "effective_to")


def _gate_version() -> str:
    from .config_flags_extra import kb_gate_version

    return kb_gate_version()


def source_text(conn: Any, tenant_id: str, row: dict[str, Any]) -> tuple[str, str]:
    """``(section_text, section_path)`` an FAQ's claims are verified against.

    Falls back to the WHOLE document when the row has no section link (a manual FAQ
    may cite a document without pinning an article). Returns ``("", "")`` when the
    source document is gone, which the callers treat as "cannot verify ⇒ refuse".
    """
    document_id = row.get("source_document_id")
    if not document_id:
        return "", ""
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        return "", ""
    content = str(doc.get("content") or "")
    section_id = row.get("section_id")
    if not section_id:
        return content, str(row.get("section_path") or "")
    sections = gate.load_sections(conn, tenant_id, int(document_id), content)
    for section in sections.values():
        if int(section["id"]) == int(section_id):
            return str(section["text"]), str(section.get("section_path") or "")
    # Section row vanished or its hash moved — verify against the full document so a
    # correct edit is still possible, and say so in the path.
    return content, str(row.get("section_path") or "")


def _assert_claims_grounded(conn: Any, tenant_id: str, row: dict[str, Any],
                            answer: str) -> None:
    text, _path = source_text(conn, tenant_id, row)
    if not text:
        raise ValueError(
            "Không tìm thấy văn bản nguồn của FAQ này — không thể kiểm chứng số/ngày "
            "trong đáp án, nên không lưu được. Hãy gắn lại văn bản nguồn.")
    outcome = gate.verify_manual_claims(answer, text)
    if not outcome.ok:
        raise ValueError(outcome.detail)


def _document_scopes(conn: Any, tenant_id: str, document_id: int) -> list[int]:
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        raise ValueError(f"Không tìm thấy văn bản nguồn #{document_id} trong tenant này.")
    scopes = sorted({int(s) for s in (doc.get("scope_ids") or [])})
    if not scopes:
        raise ValueError(
            f"Văn bản nguồn #{document_id} chưa khai phạm vi áp dụng — FAQ sinh ra từ "
            "nó sẽ không được trả lời. Hãy khai phạm vi cho văn bản trước.")
    return scopes


def _section_for(conn: Any, tenant_id: str, document_id: int,
                 section_id: int | None) -> dict[str, Any] | None:
    if not section_id:
        return None
    doc = gate.load_document(conn, tenant_id, int(document_id))
    sections = gate.load_sections(conn, tenant_id, int(document_id),
                                  str((doc or {}).get("content") or ""))
    for section in sections.values():
        if int(section["id"]) == int(section_id):
            return section
    raise ValueError(f"Không tìm thấy mục #{section_id} trong văn bản #{document_id}.")


def detail(conn: Any, tenant_id: str, faq_id: int) -> dict[str, Any] | None:
    """One FAQ + its revision history + the source text its claims are checked against."""
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    text, path = source_text(conn, tenant_id, row)
    threshold, window = faq_lifecycle.thresholds()
    return {
        **row,
        "revisions": faq_store.list_revisions(conn, tenant_id, faq_id),
        "source_section_path": path or row.get("section_path") or "",
        "source_section_text": text,
        "unhelpful_in_window": faq_lifecycle.unhelpful_in_window(
            conn, tenant_id, faq_id, window),
        "retract_threshold": threshold,
        "retract_window_days": window,
    }


def create_manual(
    conn: Any, tenant_id: str, *, question: str, answer: str, document_id: int,
    section_id: int | None, paraphrases: Sequence[str], actor: str,
) -> dict[str, Any]:
    """Create a hand-written FAQ bound to a source document (R-28). Caller commits."""
    question = " ".join(str(question or "").split())
    answer = str(answer or "").strip()
    if not question or not answer:
        raise ValueError("Câu hỏi và đáp án không được để trống.")
    scopes = _document_scopes(conn, tenant_id, document_id)
    section = _section_for(conn, tenant_id, document_id, section_id)
    probe = {"source_document_id": int(document_id),
             "section_id": int(section["id"]) if section else None,
             "section_path": str((section or {}).get("section_path") or "")}
    _assert_claims_grounded(conn, tenant_id, probe, answer)
    doc = gate.load_document(conn, tenant_id, int(document_id)) or {}
    faq_id = faq_store.insert_faq(
        conn, tenant_id, question=question, answer=answer, answer_spans=[],
        paraphrases=paraphrases, document_id=int(document_id),
        section_id=probe["section_id"], section_path=probe["section_path"],
        origin="manual", status="published",
        effective_from=doc.get("effective_from"), effective_to=doc.get("effective_to"),
        published_by=f"manual:{actor}"[:120],
        source_content_hash=(section or {}).get("content_hash"),
        embedding=faq_store.embed_question(question), edited_by=actor)
    faq_store.write_applicability(conn, tenant_id, faq_id, scopes)
    faq_store.add_revision(conn, tenant_id, faq_id, note="tạo thủ công", edited_by=actor)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_PUBLISHED, subject_id=faq_id,
                       document_id=int(document_id),
                       section_path=probe["section_path"], reason_code=gate.REASON_MANUAL,
                       detail="FAQ thêm thủ công", gate_version=_gate_version(),
                       actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id) or {}


def update_manual(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
                  **changes: Any) -> dict[str, Any] | None:
    """Apply a human edit: validate claims, snapshot history, flip to ``manual``.

    Only :data:`EDITABLE` fields are accepted. Editing an answer re-verifies every
    number/date against the source section and raises ``ValueError`` (Vietnamese) when
    one is missing — the save is refused, not warned about. Caller commits.
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"Trường không cho phép sửa: {sorted(unknown)}")
    patch = {k: v for k, v in changes.items() if v is not None}
    if not patch:
        return row
    answer = str(patch.get("answer") or row.get("answer") or "").strip()
    if not answer:
        raise ValueError("Đáp án không được để trống.")
    if "answer" in patch:
        _assert_claims_grounded(conn, tenant_id, row, answer)
    question = " ".join(str(patch.get("question") or row.get("question") or "").split())
    if not question:
        raise ValueError("Câu hỏi không được để trống.")

    faq_store.add_revision(conn, tenant_id, faq_id, note="sửa thủ công", edited_by=actor)
    fields: dict[str, Any] = {
        "question": question, "answer": answer, "origin": "manual",
        "status": "published", "needs_review": False, "needs_review_reason": None,
        "reject_reason": None, "retract_reason": None,
        "published_by": f"manual:{actor}"[:120], "edited_by": actor,
        "bump_revision": True, "touch_edited_at": True,
    }
    if "paraphrases" in patch:
        fields["paraphrases"] = list(patch["paraphrases"])
    for key in ("effective_from", "effective_to"):
        if key in patch:
            fields[key] = patch[key]
    # A manual answer is NOT a set of verified spans, so the spans are cleared: the
    # serving layer joins answer_spans when present, and leaving stale generated spans
    # behind would make T1 show the OLD wording after the edit.
    fields["answer_spans"] = []
    if question != str(row.get("question") or ""):
        fields["embedding"] = faq_store.embed_question(question)
    faq_store.update_faq(conn, tenant_id, faq_id, **fields)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_PUBLISHED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL, detail="sửa thủ công",
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def retract(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
            reason: str = "") -> dict[str, Any] | None:
    """Manual retraction (soft — the row stays visible to KB admins). Caller commits."""
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    faq_store.add_revision(conn, tenant_id, faq_id, note="gỡ thủ công", edited_by=actor)
    faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                         retract_reason=gate.REASON_MANUAL, bump_revision=True)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RETRACTED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       detail=(reason or "quản trị KB gỡ")[:500],
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def restore(conn: Any, tenant_id: str, faq_id: int, *, actor: str) -> dict[str, Any] | None:
    """Put a retracted/rejected FAQ back into T1 — but only if it still passes the gate.

    "Restore" is NOT "set status = published": the same conditions that admitted it
    originally are re-checked (source live, answer grounded, no conflict), because the
    reason it left T1 may still hold. Raises ``ValueError`` with the blocking reason.
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    document_id = row.get("source_document_id")
    if not document_id:
        raise ValueError("FAQ không còn liên kết văn bản nguồn — không thể khôi phục.")
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        raise ValueError("Không tìm thấy văn bản nguồn — không thể khôi phục.")
    live = gate.verify_source_live(doc)
    if not live.ok:
        raise ValueError(live.detail)
    text, _path = source_text(conn, tenant_id, row)
    spans = row.get("answer_spans") if isinstance(row.get("answer_spans"), list) else []
    check = (gate.verify_spans(text, [s for s in spans if isinstance(s, str)])
             if spans else gate.verify_manual_claims(str(row.get("answer") or ""), text))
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
        reject_reason=None, needs_review=False, needs_review_reason=None,
        embedding=faq_store.embed_question(str(row.get("question") or "")),
        bump_revision=True)
    faq_store.write_applicability(conn, tenant_id, faq_id,
                                 [int(s) for s in (doc.get("scope_ids") or [])])
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RESTORED, subject_id=int(faq_id),
                       document_id=int(document_id),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def acknowledge(conn: Any, tenant_id: str, faq_id: int, *, actor: str) -> dict[str, Any] | None:
    """Clear ``needs_review`` after a human has re-checked a manual FAQ (R-28).

    The answer is re-verified against the CURRENT source text first — confirming a row
    whose figures no longer exist in the (changed) document is exactly what the flag is
    there to prevent.
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    text, _path = source_text(conn, tenant_id, row)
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
                         status="published", edited_by=actor, touch_edited_at=True)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RESTORED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       detail="đã xác nhận sau khi nguồn thay đổi",
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = [
    "EDITABLE", "acknowledge", "create_manual", "detail", "restore", "retract",
    "source_text", "update_manual",
]
