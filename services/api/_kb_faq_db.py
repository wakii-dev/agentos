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
from services.runtime.knowledge import faq_approval, faq_gate as gate, faq_levels
from services.runtime.knowledge import department_access as access
from services.runtime.knowledge import faq_lifecycle, faq_provenance, faq_store, kb_events
from services.runtime.knowledge import faq_gate_proposal as gate_proposal
from services.runtime.knowledge import section_tree
from services.runtime.knowledge.faq_lifecycle_store import (
    allocate_display_seq, set_lifecycle_fields,
)
from services.runtime.migrations._kb_vocab import ORIGIN_MANUAL_AUTHOR, ORIGIN_MANUAL_LEAD

from ._kb_faq_manual import (
    DEFAULT_REVISION_NOTE, NO_SOURCE_VI, ManualContext, duplicate_warnings, prepare_document,
    prepare_manual,
)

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
    document without a section link; ``("", "")`` when the source is gone (⇒ refuse).

    A linked section's text includes the sections nested under it
    (:func:`section_tree.nested_run`): an ``Điều`` heading alone is one line while its
    figures sit in ``Điều 4 › Khoản 1`` … Sibling and following sections stay out (#2749)."""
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
    run = section_tree.nested_run(sections, int(section_id))
    if run:
        return section_tree.run_text(run), str(run[0].get("section_path") or "")
    # Section row vanished or its hash moved — verify against the full document so a
    # correct edit is still possible, and say so in the path.
    return content, str(row.get("section_path") or "")


def source_hash(conn: Any, tenant_id: str, row: dict[str, Any]) -> str | None:
    """The ``source_content_hash`` to store once a human checked ``row`` against its
    CURRENT source — the hash of the same run :func:`source_text` reads (R-28)."""
    document_id, section_id = row.get("source_document_id"), row.get("section_id")
    if not document_id or not section_id:
        return None
    doc = gate.load_document(conn, tenant_id, int(document_id))
    if doc is None:
        return None
    sections = gate.load_sections(conn, tenant_id, int(document_id),
                                  str(doc.get("content") or ""))
    run = section_tree.nested_run(sections, int(section_id))
    return section_tree.run_hash(run) if run else None


_NO_SOURCE = NO_SOURCE_VI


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
        "cancel_proposal": gate_proposal.proposal_of(row),   # #2769 "Đề xuất huỷ · <lý do>"
        "revisions": faq_store.list_revisions(conn, tenant_id, faq_id),
        "source_section_path": resolved_path,
        # R-5: the coordinate-free label of the RESOLVED path (same rule as the chip).
        "source_section_label": compact.section_label(str(resolved_path)),
        "source_section_text": text,
        # #2789: "đủ các mức theo bảng nguồn" / a note for HR — the publish path's own rule.
        "answer_levels": faq_levels.review_state(
            str(row.get("question") or ""),
            [s for s in row.get("answer_spans") or [] if isinstance(s, str)], text,
            generated=str(row.get("origin") or "") != "manual"),   # #2813 section floor
        "unhelpful_in_window": faq_lifecycle.unhelpful_in_window(
            conn, tenant_id, faq_id, window),
        "retract_threshold": threshold,
        "retract_window_days": window,
    }


def create_manual(
    conn: Any, tenant_id: str, *, question: str, answer: str, document_id: int,
    section_id: int | None, paraphrases: Sequence[str], actor: str,
    source_unanswered_id: int | None = None, roles: Sequence[str] = (),
    override_reason: str = "", hold_for_review: bool = False,
    revision_note: str = DEFAULT_REVISION_NOTE, ctx: ManualContext | None = None,
) -> dict[str, Any]:
    """Add one FAQ by hand (R-28, R-9 / UC13). entry-by-creator (D-4): level 1 ⇒ Chờ
    duyệt (``MANUAL_AUTHOR``); final stage ⇒ Đã duyệt (``MANUAL_LEAD``) through the
    grounding gate it may override with a reason (D-14). Department (D-5), admin read-only
    (D-15); duplicates only warn; the backlog row resolves on release. Caller commits.

    The read-only checks are :func:`_kb_faq_manual.prepare_manual` (the Excel import
    previews with the same call). ``hold_for_review`` (the import, spec kb-faq-excel-import
    R-5) never publishes: the FAQ waits in Chờ duyệt at the creator's next stage, or at
    the final stage when the creator holds it, or with no stage when the tenant has no
    chain. ``revision_note`` labels the first revision; ``ctx`` is the document-level
    result when the caller already ran :func:`prepare_document` for a whole file."""
    plan = prepare_manual(
        conn, tenant_id, question=question, answer=answer, document_id=document_id,
        section_id=section_id, paraphrases=paraphrases, actor=actor, roles=roles,
        source_unanswered_id=source_unanswered_id, override_reason=override_reason,
        hold_for_review=hold_for_review, ctx=ctx)
    ctx, section = plan.ctx, plan.section
    chain, scoped, entry, published = ctx.chain, ctx.scoped, ctx.entry, ctx.published
    faq_id = faq_store.insert_faq(
        conn, tenant_id, question=plan.question, answer=plan.answer, answer_spans=[],
        paraphrases=paraphrases, document_id=int(document_id),
        section_id=plan.section_id, section_path=str((section or {}).get("section_path") or ""),
        origin="manual",
        status=faq_store.STATUS_PUBLISHED if published else faq_store.STATUS_CANDIDATE,
        approval_stage_id=((chain[-1].id if chain else None) if published
                           else (entry.id if entry is not None else None)),
        section_ord=int(section["ord"]) if section else None,
        source_unanswered_id=plan.backlog_id,
        effective_from=ctx.document.get("effective_from"),
        effective_to=ctx.document.get("effective_to"),
        published_by=f"manual:{actor}"[:120],
        source_content_hash=source_hash(conn, tenant_id, {"source_document_id": int(document_id),
                                                          "section_id": plan.section_id}),
        embedding=faq_store.embed_question(plan.question), edited_by=actor)
    faq_store.write_applicability(conn, tenant_id, faq_id, ctx.scopes)
    faq_store.add_revision(conn, tenant_id, faq_id, note=revision_note, edited_by=actor)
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
                         detail=("FAQ thêm thủ công" if revision_note == DEFAULT_REVISION_NOTE
                                 else f"FAQ {revision_note}"))
    if published:
        if not plan.verdict.ok:
            faq_approval.record_gate_override(conn, tenant_id, row, actor=actor, roles=scoped,
                                              stage=stage, reason=override_reason,
                                              outcome=plan.verdict)
        faq_approval.mark_first_decision(conn, tenant_id, row, faq_store.STATUS_PUBLISHED)
        if plan.backlog_id:
            faq_approval.resolve_unanswered(conn, tenant_id, plan.backlog_id)
        faq_approval.recompute_serving(conn, tenant_id, document_id, actor=actor)
    kb_events.faq_decided(
        conn, tenant_id, row, actor=actor,
        level=2 if chain and faq_approval.holds_final(chain, scoped) else 1,
        decision=gate.DECISION_PUBLISHED if published else faq_approval.DECISION_SUBMITTED)
    created = access.load_faq(conn, tenant_id, faq_id) or {}
    return {**created, "warnings": duplicate_warnings(created, plan.exact)}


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
    stage only, applied at once (UC9). Every answer change passes the grounding gate
    (D-10); only the final stage may override it with a reason (D-14), in the chain or
    on Đã duyệt. Huỷ / Đã gỡ are never edited. Caller commits."""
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
    # D-14: only the final stage gets this far with a reason (checked above). It counts
    # in the chain too, where ``faq_actions`` offers ``override_gate`` (#2749).
    if not verdict.ok and not override_reason:
        raise faq_approval.GateBlocked(verdict)
    # #2769: the gate's "Đề xuất huỷ" ends only when the check owning its reason passes on
    # the NEW text; a final-stage override on this edit decides it (no second override).
    proposal = gate_proposal.edit_verdict(
        row, question_changed=question != " ".join(str(row.get("question") or "").split()),
        answer_changed=answer != str(row.get("answer") or "").strip(), grounded=verdict,
        in_context=lambda: gate_proposal.recheck(conn, tenant_id, row, question=question,
                                                 answer=answer),
        rivals=lambda: gate_proposal.recheck_rivals(conn, tenant_id, row, question=question,
                                                    answer=answer))
    overridden = gate_proposal.override_outcome(verdict, proposal, override_reason)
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
    fields.update(gate_proposal.fields_after_edit(row, proposal, overridden=bool(overridden)))
    if "paraphrases" in patch:
        fields["paraphrases"] = list(patch["paraphrases"])
    for key in ("effective_from", "effective_to"):
        if key in patch:
            fields[key] = patch[key]
    # A manual answer is not a set of verified spans: stale generated spans would make
    # T1 show the OLD wording after the edit.
    fields["answer_spans"] = []
    if "answer" in patch:   # just checked against the CURRENT source run (R-28, #2749) —
        # the same check ``acknowledge`` runs, and under a chain saving is the only way to
        # confirm a still-right answer. No run found ⇒ keep the old hash: NULL would read
        # as "unchanged" for ever.
        fields["source_content_hash"] = (source_hash(conn, tenant_id, row)
                                         or row.get("source_content_hash"))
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
    if overridden is not None:
        faq_approval.record_gate_override(conn, tenant_id, row, actor=actor, roles=scoped,
                                          stage=journal_stage, reason=override_reason,
                                          outcome=overridden)
    if published:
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
    "grounding_verdict", "prepare_document", "prepare_manual", "request_changes", "restore",
    "retract", "row_grounding", "source_hash", "source_text", "submit", "update_manual",
]
