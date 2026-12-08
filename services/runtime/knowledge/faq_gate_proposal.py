"""A generated FAQ the publish gate refuses is a PROPOSAL to cancel, not a cancel (#2769).

HR feedback 4.5: ``faq_publish._reject_faq`` wrote every refused proposal as
``rejected`` — which the Portal shows as "Huỷ" (R-2) with no canceller and no reason
code (R-7 makes both mandatory), and under a chain no button at all. Nobody had seen it.

Under an approval chain the refused proposal now enters the chain's first step like
any generated FAQ (Mở), flagged by ONE marker this module owns: ``needs_review`` +
``needs_review_reason = "gate_cancel:<gate reason>"`` (:data:`MARKER`). It is never served
(T1 filters ``NOT needs_review``; the row is also written without an embedding).
``reject_reason`` only carries the gate's sentence for the screen.

The flag is the gate's verdict, so only these end it:

1. a human cancels the row (R-7, with a code);
2. the FINAL stage releases it — overriding the gate, so it needs a reason and is recorded
   like any override (D-14): :func:`release_verdict` replays the refusal;
3. a human EDIT whose new text the gate now passes (:func:`edit_verdict`), or that the
   final stage saves with an override reason (:func:`fields_after_edit`);
4. the gate itself passes a re-derived proposal (:func:`cleared_fields` in ``faq_publish``).

A per-document release leaves flagged rows waiting (:func:`held_back`); they are decided
one by one at any step (:func:`approve_granularity`). A tenant with no chain keeps
``rejected``, shown as "Cổng chặn", never "Huỷ" (:func:`proposal_of` kind ``blocked``).
:func:`write_refused` is the ONE writer (moved out of ``faq_publish`` for its size
budget).
"""

from __future__ import annotations

from typing import Any, Callable, Sequence

from . import department_access as access
from . import faq_gate as gate, faq_provenance, faq_store

#: Override-able check of a release: row → verdict (``faq_approval.GateCheck``).
Check = Callable[[dict[str, Any]], gate.GateOutcome]


def _chain_fields(doc: dict[str, Any], section: dict[str, Any] | None) -> dict[str, Any]:
    """The binding ``faq_publish._publish_faq`` writes for a chain FAQ, so a proposal is
    re-found by a re-run, tracked by the source-change tripwire and dated like its
    siblings (R-23, R-28)."""
    bound = (
        {
            "section_id": int(section["id"]),
            "section_ord": int(section["ord"]),
            "source_content_hash": section.get("content_hash"),
        }
        if section
        else {}
    )
    return {
        **bound,
        "effective_from": doc.get("effective_from"),
        "effective_to": doc.get("effective_to"),
    }


def write_refused(
    conn: Any,
    tenant_id: str,
    doc: dict[str, Any],
    proposal: Any,
    outcome: gate.GateOutcome,
    existing: dict[str, Any] | None,
    section_path: str,
    *,
    actor: str,
    version: str,
    section: dict[str, Any] | None = None,
    scope_ids: Sequence[int] = (),
) -> int:
    """Write a proposal the gate refused. Chain ⇒ Mở + "Đề xuất huỷ" (module docstring),
    with the applicability of the document like any chain FAQ. No chain — or no source
    section at all (``section_missing``: nothing HR could check it against) ⇒ ``rejected``
    as before (visible to KB admins, R-24). Either way WITHOUT an embedding, so it can
    never be served — ``find_faq`` requires ``embedding IS NOT NULL``.

    Under a chain an existing row that a person already decided (Huỷ / Đã gỡ) or that is
    still waiting in the chain (flagged or not) is left as it is, with a journal line: a
    re-run must not send it back to Mở or swap the wording someone is reviewing."""
    from .faq_approval import entry_state, is_pending  # faq_approval imports this module

    status, stage_id = entry_state(conn, tenant_id, document_id=doc["id"])
    chain = stage_id is not None and section is not None
    current = access.load_faq(conn, tenant_id, int(existing["id"])) if existing else None
    if (
        chain
        and current is not None
        and outcome.reason == gate.REASON_CONFLICT
        and is_pending(current)
        and not is_proposed_cancel(current)
    ):
        # A conflict is about the QUESTION, not this run's wording: the rival was just
        # retracted, so this side is flagged in place (stage + text kept) — "chặn cả hai".
        faq_store.update_faq(
            conn,
            tenant_id,
            int(current["id"]),
            embedding=None,
            **flag_fields(outcome.reason, outcome.detail),
        )
        return _log(
            conn,
            tenant_id,
            doc,
            int(current["id"]),
            outcome,
            section_path,
            detail=f"{outcome.detail} — đề xuất huỷ, giữ nguyên bước duyệt",
            actor=actor,
            version=version,
        )
    if chain and current is not None and (access.is_terminal(current) or is_pending(current)):
        return _log(
            conn,
            tenant_id,
            doc,
            int(current["id"]),
            outcome,
            section_path,
            detail=f"{outcome.detail} — đã có FAQ này (đang chờ duyệt hoặc đã xử lý), giữ nguyên",
            actor=actor,
            version=version,
        )
    answer = faq_store.answer_from_spans(proposal.answer_spans)
    fields: dict[str, Any] = (
        {"status": "rejected", "reject_reason": f"{outcome.reason}: {outcome.detail}"[:500]}
        if not chain
        else {
            "status": status,
            "approval_stage_id": stage_id,
            **_chain_fields(doc, section),
            **flag_fields(outcome.reason, outcome.detail),
        }
    )
    if existing is not None and existing["origin"] == "generated":
        faq_id = int(existing["id"])
        faq_store.add_revision(
            conn, tenant_id, faq_id, note=f"reject: {outcome.reason}", edited_by=actor
        )
        # Under a chain the row now SHOWS the refused proposal, so the flag describes the
        # text HR reads (the old answer was not re-checked by this run).
        text = (
            {}
            if not chain
            else {
                "question": proposal.question,
                "answer": answer,
                "answer_spans": list(proposal.answer_spans),
                "paraphrases": list(proposal.paraphrases),
            }
        )
        faq_store.update_faq(
            conn, tenant_id, faq_id, embedding=None, bump_revision=True, **text, **fields
        )
    else:
        faq_id = faq_provenance.insert_generated(
            conn,
            tenant_id,
            proposal,
            question=proposal.question,
            answer=answer,
            answer_spans=proposal.answer_spans,
            paraphrases=proposal.paraphrases,
            document_id=int(doc["id"]),
            section_path=section_path,
            origin="generated",
            **fields,
        )
    if chain:  # released later with an override, it must serve where its siblings serve
        faq_store.write_applicability(conn, tenant_id, faq_id, scope_ids)
    detail = outcome.detail if not chain else f"{outcome.detail} — đề xuất huỷ, chờ quyết định ở Mở"
    return _log(
        conn,
        tenant_id,
        doc,
        faq_id,
        outcome,
        section_path,
        detail=detail,
        actor=actor,
        version=version,
    )


def _log(
    conn: Any,
    tenant_id: str,
    doc: dict[str, Any],
    faq_id: int,
    outcome: gate.GateOutcome,
    section_path: str,
    *,
    detail: str,
    actor: str,
    version: str,
) -> int:
    faq_store.log_gate(
        conn,
        tenant_id,
        subject_kind=gate.SUBJECT_FAQ,
        decision=gate.DECISION_REJECTED,
        subject_id=faq_id,
        document_id=int(doc["id"]),
        section_path=section_path,
        reason_code=outcome.reason,
        detail=detail[:500],
        gate_version=version,
        actor=actor,
    )
    return faq_id


#: THE marker (#2769 review): ``needs_review_reason = "gate_cancel:<gate reason>"``. Only
#: :func:`flag_fields` writes it and only :func:`proposal_of` reads it; another check's flag
#: (source changed, rebind, regen) writes its own reason and so is never read as ours.
#: ``reject_reason`` carries the gate's sentence for display only, never the decision.
MARKER = "gate_cancel:"
KIND_PROPOSED = "proposed"   # in the chain, waiting for a human decision
KIND_BLOCKED = "blocked"     # ``rejected`` with no human cancel code: the gate, not a person
#: ``approve_document`` released nothing because every waiting row is a proposal (P3).
CODE_ONLY_PROPOSALS = "ONLY_CANCEL_PROPOSALS"


def flag_fields(reason: str, detail: str) -> dict[str, Any]:
    """Columns that turn a refused proposal into "Đề xuất huỷ · <reason>"."""
    return {
        "needs_review": True,
        "needs_review_reason": f"{MARKER}{reason or ''}"[:100],
        "reject_reason": f"{reason}: {detail}"[:500],
    }


def proposal_of(row: dict[str, Any]) -> dict[str, str] | None:
    """THE one derivation of the gate's verdict on a row (``cancel_proposal`` on the wire):
    ``{kind, reason, detail}`` — ``proposed`` = in the chain with :data:`MARKER`; ``blocked``
    = ``rejected`` with no human cancel code (R-7 makes a code mandatory for a person, so
    the gate wrote it: no chain, ``section_missing``, or rows from before #2769). ``None``
    for anything a person decided or that the gate did not flag — and when the row does not
    carry ``cancel_reason_code`` at all (an unknown fact is never guessed)."""
    status = str(row.get("status") or "")
    marker = str(row.get("needs_review_reason") or "")
    text = str(row.get("reject_reason") or "")
    if status in access.IN_CHAIN_STATUSES and row.get("needs_review") and marker.startswith(MARKER):
        reason = marker[len(MARKER):]
        kind = KIND_PROPOSED
    elif status == "rejected" and "cancel_reason_code" in row and not row["cancel_reason_code"]:
        reason = text.partition(": ")[0] if ": " in text else ""
        kind = KIND_BLOCKED
    else:
        return None
    detail = text[len(reason) + 2:] if reason and text.startswith(f"{reason}: ") else text
    return {"kind": kind, "reason": reason, "detail": detail}


def is_proposed_cancel(row: dict[str, Any]) -> bool:
    """The gate proposed cancelling this row and no human has decided yet."""
    found = proposal_of(row)
    return found is not None and found["kind"] == KIND_PROPOSED


def _refusal(row: dict[str, Any]) -> gate.GateOutcome:
    found = proposal_of(row) or {}
    return gate.GateOutcome(False, found.get("reason") or gate.REASON_MANUAL,
                            found.get("detail") or "")


def release_verdict(row: dict[str, Any], check: Check | None) -> gate.GateOutcome | None:
    """The verdict a FINAL release is judged by (``faq_approval.run_gate``). A proposed
    cancel replays the gate's refusal: the final stage releases it only with an override
    reason (D-14), whatever ``check`` says now — a heading-only answer is verbatim, yet
    the gate refused it. Anything else: ``check(row)`` (``None`` without a check)."""
    if not is_proposed_cancel(row):
        return check(row) if check else None
    refusal = _refusal(row)
    return gate.GateOutcome(False, refusal.reason, f"đề xuất huỷ — {refusal.detail}")


#: Which check OWNS each refusal reason, i.e. what must pass before an edit ends the
#: proposal (review of !1134). A reason not listed is kept: fail-safe, the final stage decides.
_R3_REASONS = frozenset({gate.REASON_ANSWER_HEADING_ONLY, gate.REASON_QUESTION_MISSING_QUALIFIER})
_SPAN_REASONS = frozenset({gate.REASON_ANSWER_NOT_VERBATIM, gate.REASON_ANSWER_EMPTY,
                           gate.REASON_CLAIM_NOT_IN_SOURCE})


def edit_verdict(row: dict[str, Any], *, question_changed: bool, answer_changed: bool,
                 grounded: gate.GateOutcome, in_context: Callable[[], gate.GateOutcome],
                 rivals: Callable[[], gate.GateOutcome]) -> gate.GateOutcome | None:
    """The gate's verdict on a human EDIT of a proposed cancel (``None`` for any other row).
    The refusal ends only when the check that OWNS its reason passes on the new text:
    R-3 reasons ⇒ ``in_context()`` (question or answer changed); span / empty / claim
    reasons ⇒ the ANSWER changed, its D-10 grounding (``grounded``) passed and R-3 holds;
    ``conflict`` ⇒ ``rivals()`` finds no disagreeing published FAQ. Unchanged wording, an
    unanswered objection or an unknown reason ⇒ the refusal is replayed (kept)."""
    if not is_proposed_cancel(row):
        return None
    refusal = _refusal(row)
    changed = question_changed or answer_changed
    owner_ok = ((refusal.reason in _R3_REASONS and changed)
                or (refusal.reason in _SPAN_REASONS and answer_changed and grounded.ok)
                or (refusal.reason == gate.REASON_CONFLICT and changed))
    if not owner_ok:
        return refusal
    # The publish path's order on the new text: R-3, then condition 4 (no new rival).
    checked = in_context()
    return checked if not checked.ok else rivals()


def override_outcome(grounded: gate.GateOutcome, proposal: gate.GateOutcome | None,
                     override_reason: str) -> gate.GateOutcome | None:
    """What a final-stage override on an edit records (D-14): the D-10 refusal, the gate's
    standing refusal, or BOTH in one journal line; ``None`` when nothing is overridden."""
    refused = [o for o in (grounded, proposal) if o is not None and not o.ok]
    if not refused or not override_reason:   # D-10 alone without a reason already raised
        return None
    if len(refused) == 1:
        return refused[0]
    return gate.GateOutcome(False, grounded.reason, f"{grounded.detail}; đề xuất huỷ của cổng: "
                            f"{proposal.reason} — {proposal.detail}")   # type: ignore[union-attr]


def fields_after_edit(row: dict[str, Any], verdict: gate.GateOutcome | None, *,
                      overridden: bool) -> dict[str, Any]:
    """The marker columns an edit writes: ``{}`` for a row that is not a proposal (the
    edit's own defaults apply); cleared when the new text passes or the final stage
    overrode the gate with a recorded reason (D-14, one override — never a second one at
    approve); else the flag of the CURRENT verdict, the text HR reads."""
    if verdict is None:
        return {}
    if verdict.ok or overridden:
        return {"needs_review": False, "needs_review_reason": None, "reject_reason": None}
    return flag_fields(verdict.reason, verdict.detail)


def _context(conn: Any, tenant_id: str, row: dict[str, Any]) -> tuple[dict, dict, list[int]]:
    doc = gate.load_document(conn, tenant_id, int(row.get("source_document_id") or 0)) or {}
    sections = (gate.load_sections(conn, tenant_id, int(doc["id"]), doc["content"])
                if doc else {})
    return doc, sections, [int(s) for s in doc.get("scope_ids") or ()]


def recheck(conn: Any, tenant_id: str, row: dict[str, Any], *, question: str,
            answer: str) -> gate.GateOutcome:
    """R-3 of the publish gate (``gate.verify_in_context``) on an EDITED proposal. No
    section to judge against ⇒ ``section_missing`` (the flag stays: a human decides)."""
    from types import SimpleNamespace

    _doc, sections, scope_ids = _context(conn, tenant_id, row)
    ord_ = row.get("section_ord")
    if ord_ is None or int(ord_) not in sections:
        return gate.GateOutcome(False, gate.REASON_SECTION_MISSING,
                                "không tìm thấy mục nguồn để kiểm lại bản sửa")
    edited = SimpleNamespace(question=question, answer_spans=(answer,), section_ord=int(ord_))
    return gate.verify_in_context(conn, tenant_id, sections, edited, scope_ids)


def recheck_rivals(conn: Any, tenant_id: str, row: dict[str, Any], *, question: str,
                   answer: str) -> gate.GateOutcome:
    """Gate condition 4 on an EDITED proposal — the publish path's own rival check
    (``faq_store.published_rivals`` + the same answer comparison as ``_gate_one_faq``)."""
    from .faq_publish import _clean_norm   # the one comparison form of condition 4

    doc, _sections, scope_ids = _context(conn, tenant_id, row)
    if not doc or not scope_ids:   # nothing to compare against ⇒ a human decides
        return gate.GateOutcome(False, gate.REASON_CONFLICT,
                                "không kiểm lại được: thiếu văn bản hoặc phạm vi nguồn")
    rivals = faq_store.published_rivals(conn, tenant_id, question=question,
                                        scope_ids=scope_ids, exclude_id=int(row["id"]))
    if any(_clean_norm(r.get("answer")) != _clean_norm(answer) for r in rivals):
        return gate.GateOutcome(False, gate.REASON_CONFLICT,
                                "mâu thuẫn với FAQ đang xuất bản cùng phạm vi")
    return gate.GateOutcome(True)


def approve_granularity(row: dict[str, Any], stage: Any, wanted: str) -> str:
    """``wanted`` for a normal approve; a proposed cancel is decided one by one at ANY
    step (a per-document release leaves it waiting, :func:`held_back`)."""
    return str(stage.granularity) if is_proposed_cancel(row) else wanted


def held_back(row: dict[str, Any], releasing: bool) -> bool:
    """A per-document RELEASE (the final step) leaves a proposed cancel waiting."""
    return releasing and is_proposed_cancel(row)


def nothing_released(waiting: Sequence[dict[str, Any]], releasing: bool,
                     document_id: int, stage_label: str) -> Exception:
    """The 409 of a per-document decision that moved nothing: every waiting row held back
    as a proposal ⇒ :data:`CODE_ONLY_PROPOSALS` (decide them one by one); else
    ``NOTHING_PENDING``."""
    from .approval_chain import ChainStateError

    if waiting and all(held_back(r, releasing) for r in waiting):
        return ChainStateError(
            f"Mọi FAQ còn chờ của văn bản #{document_id} ở bước “{stage_label}” là đề xuất "
            "huỷ của cổng — quyết từng câu (huỷ, hoặc duyệt kèm lý do vượt cổng).",
            code=CODE_ONLY_PROPOSALS)
    return ChainStateError(f"Không có FAQ nào của văn bản #{document_id} đang chờ ở "
                           f"bước “{stage_label}”.", code="NOTHING_PENDING")


def cleared_fields(row: dict[str, Any]) -> dict[str, Any]:
    """Fields that drop the flag once the final stage released the row (with a recorded
    override) or the gate itself now passes. ``{}`` for a flag another check owns."""
    if not is_proposed_cancel(row):
        return {}
    return {"needs_review": False, "needs_review_reason": None}


__all__ = [
    "CODE_ONLY_PROPOSALS",
    "KIND_BLOCKED",
    "KIND_PROPOSED",
    "MARKER",
    "approve_granularity",
    "cleared_fields",
    "edit_verdict",
    "fields_after_edit",
    "flag_fields",
    "held_back",
    "is_proposed_cancel",
    "nothing_released",
    "override_outcome",
    "proposal_of",
    "recheck",
    "recheck_rivals",
    "release_verdict",
    "write_refused",
]
