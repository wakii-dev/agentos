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

from services.runtime.ai import kb_citation_compact as compact
from services.runtime.knowledge import faq_approval, faq_gate as gate
from services.runtime.knowledge import faq_lifecycle, faq_store

logger = logging.getLogger("agentos.api._kb_faq_db")

#: Fields of ``kb_faq`` the edit screen may change.
EDITABLE = ("question", "answer", "paraphrases", "effective_from", "effective_to")


class TransitionError(ValueError):
    """A review transition the FAQ's current status does not allow (R-6).

    Separate from a plain ``ValueError`` so the route can answer 409 (the request was
    well formed, the ROW is in the wrong state) instead of 422 — the same split
    ``doc_ingest.OcrReviewStateError`` makes for the OCR gate.
    """

    def __init__(self, message: str, *, status: str) -> None:
        super().__init__(message)
        self.status = status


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
    resolved_path = path or row.get("section_path") or ""
    return {
        **row,
        "revisions": faq_store.list_revisions(conn, tenant_id, faq_id),
        "source_section_path": resolved_path,
        # R-5: the coordinate-free label of the RESOLVED path, from the one rule
        # (``kb_citation_compact.section_label``) the chat citation chip uses. The
        # resolved path can differ from ``row["section_path"]`` (the section was
        # re-bound, or verification fell back to the whole document), so the row's
        # own ``section_label`` cannot stand in for it. Raw ladder kept above.
        "source_section_label": compact.section_label(str(resolved_path)),
        "source_section_text": text,
        "unhelpful_in_window": faq_lifecycle.unhelpful_in_window(
            conn, tenant_id, faq_id, window),
        "retract_threshold": threshold,
        "retract_window_days": window,
    }


def create_manual(
    conn: Any, tenant_id: str, *, question: str, answer: str, document_id: int,
    section_id: int | None, paraphrases: Sequence[str], actor: str,
    source_unanswered_id: int | None = None,
) -> dict[str, Any]:
    """Create a hand-written FAQ bound to a source document (R-28). Caller commits.

    Like every other FAQ it enters the approval chain (R-19) instead of publishing
    straight away — "a human typed it" is not "the people accountable for HR content
    released it". Where no chain is configured the historical direct publish stands.

    ``source_unanswered_id`` (R-26b) links the backlog question this answers; the
    backlog row is NOT closed here — it flips to resolved only when this FAQ clears the
    final stage, because a drafted answer answers nobody yet.
    """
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
    backlog_id = (faq_approval.assert_unanswered_exists(conn, tenant_id,
                                                        source_unanswered_id)
                  if source_unanswered_id else None)
    doc = gate.load_document(conn, tenant_id, int(document_id)) or {}
    status, stage_id = faq_approval.entry_state(conn, tenant_id)
    faq_id = faq_store.insert_faq(
        conn, tenant_id, question=question, answer=answer, answer_spans=[],
        paraphrases=paraphrases, document_id=int(document_id),
        section_id=probe["section_id"], section_path=probe["section_path"],
        origin="manual", status=status, approval_stage_id=stage_id,
        section_ord=int(section["ord"]) if section else None,
        source_unanswered_id=backlog_id,
        effective_from=doc.get("effective_from"), effective_to=doc.get("effective_to"),
        published_by=f"manual:{actor}"[:120],
        source_content_hash=(section or {}).get("content_hash"),
        embedding=faq_store.embed_question(question), edited_by=actor)
    faq_store.write_applicability(conn, tenant_id, faq_id, scopes)
    faq_store.add_revision(conn, tenant_id, faq_id, note="tạo thủ công", edited_by=actor)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=(gate.DECISION_PUBLISHED if stage_id is None
                                 else faq_approval.DECISION_SUBMITTED),
                       subject_id=faq_id, document_id=int(document_id),
                       section_path=probe["section_path"], reason_code=gate.REASON_MANUAL,
                       detail="FAQ thêm thủ công", gate_version=_gate_version(),
                       actor=actor, approval_stage_id=stage_id)
    return faq_store.get_faq(conn, tenant_id, faq_id) or {}


def update_manual(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
                  roles: Sequence[str] = (), **changes: Any) -> dict[str, Any] | None:
    """Apply a human edit: validate claims, snapshot history, flip to ``manual``.

    Only :data:`EDITABLE` fields are accepted. Editing an answer re-verifies every
    number/date against the source section and raises ``ValueError`` (Vietnamese) when
    one is missing — the save is refused, not warned about. Caller commits.

    The status the edit lands in is :func:`faq_store.status_after_edit`: inside the chain
    it stays ``candidate`` at the SAME stage (an edit is authoring, never a release); a
    row the reviewer sent back goes to ``candidate``; every other row keeps publishing on
    save. Both outcomes are journalled in ``kb_gate_log``; ``review_note`` survives the
    trip back to the queue (the approver needs to see what was asked) and is cleared the
    moment the row is published, so "published ⇒ no open review note" holds.

    **R-19 can_edit.** While the row waits at a stage, both halves of the editing right
    come from that stage's DATA — its ``role`` (``roles`` must hold it, or be
    ``platform.admin``) and its ``can_edit`` flag — so a review-only step cannot rewrite
    content even though its holder has ``kb.faq.edit``
    (:func:`faq_approval.assert_may_edit` raises ⇒ 403).
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"Trường không cho phép sửa: {sorted(unknown)}")
    # The row's OWN category chain, strict (TD-0710): the tolerant tenant-wide floor
    # would judge a category step by the floor's role — or, with no floor, see "not
    # pending" and publish the edit of a row still waiting for approval.
    stage = faq_approval.assert_may_edit(
        faq_approval.chain_for_row(conn, tenant_id, row), row, roles)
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

    status = faq_store.status_after_edit(str(row.get("status") or ""),
                                        pending=stage is not None)
    published = status == faq_store.STATUS_PUBLISHED
    faq_store.add_revision(conn, tenant_id, faq_id, note="sửa thủ công", edited_by=actor)
    fields: dict[str, Any] = {
        "question": question, "answer": answer, "origin": "manual",
        "status": status, "needs_review": False, "needs_review_reason": None,
        "reject_reason": None, "retract_reason": None,
        "published_by": f"manual:{actor}"[:120] if published else None,
        "review_note": None if published else row.get("review_note"),
        "edited_by": actor, "bump_revision": True, "touch_edited_at": True,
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
    # R-6: the journal must be able to name EVERY transition. `candidate` is not a
    # publication outcome, so the vocabulary (kb_gate_log_decision_chk) has no word
    # for it; the row IS out of T1, which `retracted` says truthfully, and the detail
    # carries the rest. Publishing keeps the historical `published` entry.
    decision = (gate.DECISION_PUBLISHED if published else gate.DECISION_RETRACTED)
    detail = ("sửa thủ công" if published else
              f"sửa ở bước “{stage.label}” — vẫn chờ duyệt" if stage is not None else
              "đã sửa theo yêu cầu chỉnh sửa — chờ duyệt lại (candidate)")
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=decision, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL, detail=detail,
                       gate_version=_gate_version(), actor=actor,
                       approval_stage_id=stage.id if stage else None,
                       actor_role=(faq_approval.acting_role(stage, roles)
                                   if stage else ""))
    return faq_store.get_faq(conn, tenant_id, faq_id)


def request_changes(conn: Any, tenant_id: str, faq_id: int, *, note: str, actor: str,
                    roles: Sequence[str] = ()) -> dict[str, Any] | None:
    """Send an FAQ back for changes with a MANDATORY note (R-6 + R-19). Caller commits.

    Thin delegation to :func:`faq_approval.request_changes` — the chain movement (back
    one stage), the ``changes_requested`` status and the journal entry live in ONE place,
    so this surface and the approval screen cannot drift apart. ``ChainStateError`` is
    re-raised as :class:`TransitionError` to keep this module's 409 contract.
    """
    try:
        return faq_approval.request_changes(conn, tenant_id, faq_id, note=note,
                                            actor=actor, roles=roles)
    except faq_approval.ChainStateError as exc:
        raise TransitionError(str(exc), status=exc.status) from exc


def _assert_cleared_chain(conn: Any, tenant_id: str, row: dict[str, Any]) -> None:
    """Refuse a direct publish for a row that has not cleared the approval chain.

    ``restore`` and ``acknowledge`` both write ``status='published'``; without this they
    would be two more doors onto T1 that skip every stage. R-19 wants exactly ONE way in,
    so two cases are sent back (409):

    * still waiting at a stage ⇒ approve it through the chain;
    * never released (``published_at IS NULL``) — e.g. a row a stage REJECTED, whose
      status is no longer "pending" ⇒ re-submit and let the chain decide again.

    A tenant with no chain keeps the historical behaviour untouched. The chain is the
    row's OWN category chain (``chain_for_row``), the same one every verdict uses.
    """
    chain = faq_approval.chain_for_row(conn, tenant_id, row)
    if not chain:
        return
    stage = faq_approval.pending_stage(chain, row)
    if stage is not None:
        raise TransitionError(
            f"FAQ đang chờ duyệt ở bước “{stage.label}” — hãy duyệt theo chuỗi phê duyệt, "
            "không khôi phục/xác nhận trực tiếp.", status=str(row.get("status") or ""))
    if not row.get("published_at"):
        raise TransitionError(
            "FAQ này chưa từng được phát hành — hãy gửi duyệt lại (submit) và đi qua "
            "chuỗi phê duyệt thay vì khôi phục trực tiếp.",
            status=str(row.get("status") or ""))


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

    This is also the APPROVE door of the R-6 review loop: a row sitting in
    ``candidate`` (a fix sent back after "Yêu cầu chỉnh sửa") enters service through
    exactly these checks, so a human approval can never put ungrounded text in front
    of employees. The open ``review_note`` is cleared on the way in.
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    _assert_cleared_chain(conn, tenant_id, row)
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
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


def acknowledge(conn: Any, tenant_id: str, faq_id: int, *, actor: str) -> dict[str, Any] | None:
    """Clear ``needs_review`` after a human has re-checked a manual FAQ (R-28).

    The answer is re-verified against the CURRENT source text first — confirming a row
    whose figures no longer exist in the (changed) document is exactly what the flag is
    there to prevent.

    It clears the flag and NOTHING else: the status is left as it is (TD-0710). Writing
    ``published`` here made acknowledge a second way back into T1 for a retracted row,
    skipping the source-live and rival checks that :func:`restore` runs.
    """
    row = faq_store.get_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    _assert_cleared_chain(conn, tenant_id, row)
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
                         review_note=None, edited_by=actor,
                         touch_edited_at=True)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RESTORED, subject_id=int(faq_id),
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=gate.REASON_MANUAL,
                       detail="đã xác nhận sau khi nguồn thay đổi",
                       gate_version=_gate_version(), actor=actor)
    return faq_store.get_faq(conn, tenant_id, faq_id)


__all__ = [
    "EDITABLE", "TransitionError", "acknowledge", "create_manual", "detail",
    "request_changes", "restore", "retract", "source_text", "update_manual",
]
