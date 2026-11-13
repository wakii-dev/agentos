"""DB helpers for the FAQ edit screen (spec R-28, T-21; ADR-0055 §6b) and the
hand-made FAQ rules of spec kb-doc-faq-lifecycle (R-9, R-10, R-10b, D-10, D-14).

Thin API-side layer over the runtime stores (``faq_store`` / ``faq_gate`` /
``faq_approval`` / ``department_access``) — NOT a second implementation: a human edit
and an automatic publish write the same row shape, revision history and gate journal.

What this module adds: the source link is MANDATORY; every number/date of a
hand-written answer must exist in the source (:func:`grounding_verdict`, the ONE
grounding check the edit, the manual add and the chain's direct release share); the
final stage may save past a refused gate only with a recorded reason (D-14).
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from services.runtime.ai import kb_citation_compact as compact
from services.runtime.knowledge import faq_approval, faq_gate as gate
from services.runtime.knowledge import department_access as access
from services.runtime.knowledge import faq_lifecycle, faq_provenance, faq_store, kb_events
from services.runtime.knowledge.faq_lifecycle_store import (
    allocate_display_seq, set_lifecycle_fields,
)
from services.runtime.migrations._kb_vocab import ORIGIN_MANUAL_AUTHOR, ORIGIN_MANUAL_LEAD

logger = logging.getLogger("agentos.api._kb_faq_db")

#: Fields of ``kb_faq`` the edit screen may change.
EDITABLE = ("question", "answer", "paraphrases", "effective_from", "effective_to")


class TransitionError(ValueError):
    """A transition the FAQ's current status does not allow — 409, not 422 (R-6)."""

    def __init__(self, message: str, *, status: str) -> None:
        super().__init__(message)
        self.status = status


def _gate_version() -> str:
    from .config_flags_extra import kb_gate_version

    return kb_gate_version()


def source_text(conn: Any, tenant_id: str, row: dict[str, Any]) -> tuple[str, str]:
    """``(section_text, section_path)`` an FAQ's claims are verified against — the whole
    document without a section link; ``("", "")`` when the source is gone (⇒ refuse)."""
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


_NO_SOURCE = ("Không tìm thấy văn bản nguồn của FAQ này — không thể kiểm chứng số/ngày "
              "trong đáp án, nên không lưu được. Hãy gắn lại văn bản nguồn.")


def grounding_verdict(conn: Any, tenant_id: str, row: dict[str, Any],
                      answer: str) -> gate.GateOutcome:
    """Every number/date of ``answer`` exists in the FAQ's source section (R-28, D-10)."""
    text, _path = source_text(conn, tenant_id, row)
    if not text:
        return gate.GateOutcome(False, gate.REASON_SECTION_MISSING, _NO_SOURCE)
    return gate.verify_manual_claims(answer, text)


def row_grounding(conn: Any, tenant_id: str, row: dict[str, Any]) -> gate.GateOutcome:
    """The gate for an EXISTING row: verbatim spans when it has them, else its claims."""
    spans = row.get("answer_spans") if isinstance(row.get("answer_spans"), list) else []
    if not spans:
        return grounding_verdict(conn, tenant_id, row, str(row.get("answer") or ""))
    text, _path = source_text(conn, tenant_id, row)
    return gate.verify_spans(text, [s for s in spans if isinstance(s, str)])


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
    """One FAQ + lifecycle columns (``row_version``, D-12) + revisions + source text."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    text, path = source_text(conn, tenant_id, row)
    threshold, window = faq_lifecycle.thresholds()
    resolved_path = path or row.get("section_path") or ""
    return {
        **row,
        "revisions": faq_store.list_revisions(conn, tenant_id, faq_id),
        "source_section_path": resolved_path,
        # R-5: the coordinate-free label of the RESOLVED path (same rule as the chip).
        "source_section_label": compact.section_label(str(resolved_path)),
        "source_section_text": text,
        "unhelpful_in_window": faq_lifecycle.unhelpful_in_window(
            conn, tenant_id, faq_id, window),
        "retract_threshold": threshold,
        "retract_window_days": window,
    }


def _assert_document_open_for_add(doc: dict[str, Any], document_id: int) -> None:
    """BR-18 — the ONE rule ``doc_actions`` also asks for the ``add_faq`` button."""
    from services.runtime.knowledge.doc_actions import rule_add_faq

    rule_add_faq(doc, document_id)


def _document_lifecycle(conn: Any, tenant_id: str, document_id: int) -> dict[str, Any]:
    with conn.cursor() as cur:
        cur.execute("SELECT d.status, d.lifecycle_status, d.category_id FROM kb_document d "
                    "JOIN kb_collection c ON c.id = d.collection_id "
                    "WHERE d.id = %s AND c.tenant_id = %s", (int(document_id), tenant_id))
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"Không tìm thấy văn bản nguồn #{document_id} trong tenant này.")
    return dict(row)


def _duplicate_warnings(conn: Any, tenant_id: str, row: dict[str, Any],
                        exact: dict[str, Any] | None) -> list[dict[str, Any]]:
    """R-9 / BR-11: a suspected duplicate is SAID, never blocked."""
    found = []
    if exact is not None:
        found.append({"code": "DUPLICATE_QUESTION", "faq_id": int(exact["id"]),
                      "message_vi": f"Câu hỏi trùng với FAQ #{exact['id']} của cùng văn bản."})
    if row.get("near_dup_of"):
        found.append({"code": "NEAR_DUPLICATE", "faq_id": int(row["near_dup_of"]),
                      "message_vi": f"Nghi trùng ý với FAQ #{row['near_dup_of']}: "
                                    f"“{row.get('near_dup_question') or ''}”."})
    return found


def create_manual(
    conn: Any, tenant_id: str, *, question: str, answer: str, document_id: int,
    section_id: int | None, paraphrases: Sequence[str], actor: str,
    source_unanswered_id: int | None = None, roles: Sequence[str] = (),
    override_reason: str = "",
) -> dict[str, Any]:
    """Add one FAQ by hand (R-28, R-9 / UC13). entry-by-creator (D-4): level 1 ⇒ Chờ
    duyệt (``MANUAL_AUTHOR``); final stage ⇒ Đã duyệt (``MANUAL_LEAD``) through the
    grounding gate it may override with a reason (D-14). Department (D-5), admin read-only
    (D-15); duplicates only warn; the backlog row resolves on release. Caller commits."""
    question = " ".join(str(question or "").split())
    answer = str(answer or "").strip()
    if not question or not answer:
        raise ValueError("Câu hỏi và đáp án không được để trống.")
    _assert_document_open_for_add(_document_lifecycle(conn, tenant_id, document_id),
                                  document_id)
    scopes = _document_scopes(conn, tenant_id, document_id)
    section = _section_for(conn, tenant_id, document_id, section_id)
    doc = gate.load_document(conn, tenant_id, int(document_id)) or {}
    category_id = faq_approval.category_of_document(conn, document_id)
    scoped = access.scope_roles(conn, tenant_id, actor=actor, roles=roles,
                                department=access.owner_department(conn, tenant_id, category_id))
    chain = faq_approval.resolve_chain(conn, tenant_id, category_id=category_id).require()
    if chain and faq_approval.refusal_code(chain, scoped) == faq_approval.CODE_ADMIN_READ_ONLY:
        raise faq_approval.refusal_error(chain, chain[0], scoped)
    entry = faq_approval.entry_after_creator(chain, scoped)
    published = entry is None
    if override_reason and not (chain and faq_approval.holds_final(chain, scoped)):
        raise faq_approval.ChainRoleError("Chỉ cấp duyệt cuối được vượt cổng bám văn bản.",
                                          stage=chain[-1] if chain else None,
                                          code=faq_approval.CODE_OVERRIDE_FORBIDDEN)
    probe = {"source_document_id": int(document_id),
             "section_id": int(section["id"]) if section else None,
             "section_path": str((section or {}).get("section_path") or "")}
    verdict = grounding_verdict(conn, tenant_id, probe, answer)
    if not verdict.ok and not (published and override_reason):
        raise faq_approval.GateBlocked(verdict)
    backlog_id = (faq_approval.assert_unanswered_exists(conn, tenant_id, source_unanswered_id)
                  if source_unanswered_id else None)
    exact = faq_store.find_existing(conn, tenant_id, question=question,
                                    section_id=probe["section_id"], document_id=document_id)
    faq_id = faq_store.insert_faq(
        conn, tenant_id, question=question, answer=answer, answer_spans=[],
        paraphrases=paraphrases, document_id=int(document_id),
        section_id=probe["section_id"], section_path=probe["section_path"],
        origin="manual",
        status=faq_store.STATUS_PUBLISHED if published else faq_store.STATUS_CANDIDATE,
        approval_stage_id=(chain[-1].id if chain else None) if published else entry.id,
        section_ord=int(section["ord"]) if section else None,
        source_unanswered_id=backlog_id,
        effective_from=doc.get("effective_from"), effective_to=doc.get("effective_to"),
        published_by=f"manual:{actor}"[:120],
        source_content_hash=(section or {}).get("content_hash"),
        embedding=faq_store.embed_question(question), edited_by=actor)
    faq_store.write_applicability(conn, tenant_id, faq_id, scopes)
    faq_store.add_revision(conn, tenant_id, faq_id, note="tạo thủ công", edited_by=actor)
    set_lifecycle_fields(
        conn, tenant_id, faq_id,
        origin_kind=(ORIGIN_MANUAL_LEAD if chain and faq_approval.holds_final(chain, scoped)
                     else ORIGIN_MANUAL_AUTHOR),
        source_kind=faq_provenance.document_provenance(conn, tenant_id, document_id).source_kind,
        display_seq=allocate_display_seq(conn, tenant_id, document_id=int(document_id)))
    row = access.load_faq(conn, tenant_id, faq_id) or {}
    stage = chain[-1] if published and chain else entry
    faq_approval.journal(conn, tenant_id, row,
                         decision=(gate.DECISION_PUBLISHED if published
                                   else faq_approval.DECISION_SUBMITTED),
                         stage=stage, actor=actor, roles=scoped, reason=gate.REASON_MANUAL,
                         detail="FAQ thêm thủ công")
    if published:
        if not verdict.ok:
            faq_approval.record_gate_override(conn, tenant_id, row, actor=actor, roles=scoped,
                                              stage=stage, reason=override_reason,
                                              outcome=verdict)
        faq_approval.mark_first_decision(conn, tenant_id, row, faq_store.STATUS_PUBLISHED)
        if backlog_id:
            faq_approval.resolve_unanswered(conn, tenant_id, backlog_id)
        faq_approval.recompute_serving(conn, tenant_id, document_id, actor=actor)
    kb_events.faq_decided(
        conn, tenant_id, row, actor=actor,
        level=2 if chain and faq_approval.holds_final(chain, scoped) else 1,
        decision=gate.DECISION_PUBLISHED if published else faq_approval.DECISION_SUBMITTED)
    created = access.load_faq(conn, tenant_id, faq_id) or {}
    return {**created, "warnings": _duplicate_warnings(conn, tenant_id, created, exact)}


def _assert_governed_write(conn: Any, tenant_id: str, row: dict[str, Any], *,
                           actor: str, roles: Sequence[str]) -> tuple[tuple, tuple]:
    """A write on an FAQ OUTSIDE the chain (Đã duyệt, or a pre-lifecycle row) belongs to
    the final stage (BR-04) in the FAQ's department. Returns ``(chain, scoped roles)``."""
    faq_approval.assert_not_terminal(row)
    chain = faq_approval.chain_for_row(conn, tenant_id, row)
    scoped = access.scope_roles_for_row(conn, tenant_id, row, actor=actor, roles=roles)
    if chain and faq_approval.pending_stage(chain, row) is None \
            and not faq_approval.may_act(chain[-1], scoped):
        raise faq_approval.refusal_error(chain, chain[-1], scoped)
    return chain, scoped


def update_manual(conn: Any, tenant_id: str, faq_id: int, *, actor: str,
                  roles: Sequence[str] = (), row_version: int | None = None,
                  override_reason: str = "", **changes: Any) -> dict[str, Any] | None:
    """A human edit — a NEW revision (BR-05). In the chain the row keeps waiting and the
    pending stage's role + ``can_edit`` decide (skip-ahead, owner-lock). Đã duyệt: final
    stage only, applied at once (UC9) after the grounding gate (D-10) it may override
    with a reason (D-14). Huỷ / Đã gỡ are never edited. Caller commits."""
    row = access.load_faq(conn, tenant_id, faq_id)
    if row is None:
        return None
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"Trường không cho phép sửa: {sorted(unknown)}")
    chain, scoped = _assert_governed_write(conn, tenant_id, row, actor=actor, roles=roles)
    stage = faq_approval.assert_may_edit(chain, row, scoped,
                                         final_only=access.final_stage_only(row))
    if chain and stage is None and str(row.get("status") or "") != faq_store.STATUS_PUBLISHED:
        raise TransitionError("FAQ này không sửa được ở trạng thái hiện tại — chỉ sửa FAQ "
                              "đang chờ duyệt hoặc đã duyệt.", status=str(row.get("status")))
    if override_reason and not (chain and faq_approval.holds_final(chain, scoped)):
        raise faq_approval.ChainRoleError("Chỉ cấp duyệt cuối được vượt cổng bám văn bản.",
                                          stage=stage, code=faq_approval.CODE_OVERRIDE_FORBIDDEN)
    patch = {k: v for k, v in changes.items() if v is not None}
    if not patch:
        return row
    answer = str(patch.get("answer") or row.get("answer") or "").strip()
    if not answer:
        raise ValueError("Đáp án không được để trống.")
    question = " ".join(str(patch.get("question") or row.get("question") or "").split())
    if not question:
        raise ValueError("Câu hỏi không được để trống.")
    status = faq_store.status_after_edit(str(row.get("status") or ""), pending=stage is not None)
    published = status == faq_store.STATUS_PUBLISHED
    verdict = (grounding_verdict(conn, tenant_id, row, answer) if "answer" in patch
               else gate.GateOutcome(True))
    if not verdict.ok and not (published and override_reason):
        raise faq_approval.GateBlocked(verdict)
    access.claim(conn, tenant_id, int(faq_id), row_version)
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
    # A manual answer is not a set of verified spans: stale generated spans would make
    # T1 show the OLD wording after the edit.
    fields["answer_spans"] = []
    if question != str(row.get("question") or ""):
        fields["embedding"] = faq_store.embed_question(question)
    faq_store.update_faq(conn, tenant_id, faq_id, **fields)
    # `candidate` has no journal word; the row IS out of T1, which `retracted` says.
    decision = (gate.DECISION_PUBLISHED if published else gate.DECISION_RETRACTED)
    note = ("sửa thủ công" if published else
            f"sửa ở bước “{stage.label}” — vẫn chờ duyệt" if stage is not None else
            "đã sửa theo yêu cầu chỉnh sửa — chờ duyệt lại (candidate)")
    journal_stage = stage or (chain[-1] if chain and published else None)
    faq_approval.journal(conn, tenant_id, row, decision=decision, stage=journal_stage,
                         actor=actor, roles=scoped, reason=gate.REASON_MANUAL, detail=note)
    if published:
        if not verdict.ok:
            faq_approval.record_gate_override(conn, tenant_id, row, actor=actor, roles=scoped,
                                              stage=journal_stage, reason=override_reason,
                                              outcome=verdict)
        faq_approval.recompute_serving(conn, tenant_id, row.get("source_document_id"),
                                       actor=actor)
    if chain and faq_approval.holds_final(chain, scoped):   # BR-15: Cấp 2 edited it
        kb_events.lead_changed(conn, tenant_id, row, actor=actor, action="edit")
    return access.load_faq(conn, tenant_id, faq_id)


def approve(conn: Any, tenant_id: str, faq_id: int, *, actor: str, roles: Sequence[str],
            note: str = "", row_version: int | None = None,
            override_reason: str = "") -> dict[str, Any] | None:
    """The chain's verdict with :func:`row_grounding` as its gate (D-14)."""
    return faq_approval.approve(
        conn, tenant_id, faq_id, actor=actor, roles=roles, note=note,
        row_version=row_version, override_reason=override_reason,
        gate_check=lambda row: row_grounding(conn, tenant_id, row))


# The pre-lifecycle doors live in ``_kb_faq_doors`` (§6.2 budget split); re-exported so
# ``_kb_faq_db`` stays the ONE module the routes call.
from ._kb_faq_doors import (  # noqa: E402
    acknowledge, request_changes, restore, retract, submit,
)

__all__ = [
    "EDITABLE", "TransitionError", "acknowledge", "approve", "create_manual", "detail",
    "grounding_verdict", "request_changes", "restore", "retract", "row_grounding",
    "source_text", "submit", "update_manual",
]
