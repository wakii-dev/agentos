"""Run the publish gate over proposals and persist the decisions (spec T-17; ADR-0055).

:mod:`services.runtime.knowledge.faq_gate` holds the *rules*; this module applies them
to one document's proposals and writes the result — admitted / rejected / retracted rows,
applicability inheritance, revision history, conflicts and the gate journal. Apart, the
rules stay unit-testable with no database.

Order of operations matters and is deliberate. (1) **Reconcile first** — derived rows are
reconciled against the CURRENT section hashes before anything new is written, so a changed
article never leaves a stale answer live next to its replacement; ``origin='manual'`` rows are
never overwritten but flagged ``needs_review`` (thereby pulled from T1) to wait for a human.
(2) **Then the document-level conditions** (5 = source live, 3 = scope) — if either fails
NOTHING is written, and the reason is journalled once per document, not per proposal.
(3) **Then per-proposal conditions** (1 = verbatim answer, 2 = grounded fact, 4 = no
contradiction); a span refused for a ``faq_gate.REVISABLE_REASONS`` reason is re-asked of its
proposer first (:mod:`faq_revise`, R-12) and still has to pass condition 1 to be written.

Since R-19 the FAQ half of this gate no longer PUBLISHES: a passing proposal enters the
approval chain's first stage (:mod:`faq_approval`) and serves only after the final stage.
Facts are unchanged — they are not served verbatim to employees.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Sequence

from . import (faq_approval, fact_store, faq_derived, faq_gate as gate, faq_levels,
               faq_regen, faq_provenance, faq_revise, faq_store, fact_conflict_rules as fcr,
               section_tree)
from .kb_lifecycle_sql import UPSERT_CONFLICT

logger = logging.getLogger(__name__)

#: ``kb_conflict.kind`` for "same question/attribute, same scope, different value".
CONFLICT_KIND_VALUE = "value"

_WS = re.compile(r"\s+")


def _evict_answer_cache_documents(tenant_id: str, subjects: Any) -> None:
    """R-3: evict verified-answer cache entries citing any ``document:<id>`` in
    ``subjects`` (``faq:``/``fact:`` subjects are ignored). Best-effort — a cache
    fault must never fail a conflict write."""
    doc_ids: list[int] = []
    for subject in subjects or ():
        raw = str(subject or "")
        if raw.startswith("document:"):
            try:
                doc_ids.append(int(raw[len("document:"):]))
            except ValueError:
                continue
    if not doc_ids:
        return
    try:
        from services.runtime.ai.answer_cache import evict_documents

        evict_documents(tenant_id, doc_ids)
    except Exception:  # noqa: BLE001 — invalidation is best-effort
        logger.debug("answer-cache evict skipped for %s", subjects, exc_info=True)


def _norm(text: str) -> str:
    return _WS.sub(" ", str(text or "").strip())


def _clean_norm(text: str) -> str:
    """``_norm`` with sheet scaffolding stripped — comparison form for an EXISTING
    row's answer.

    A pre-G3 row carries "- TRẢ LỜI: " in front of the same sentence; compared raw
    against a cleaned proposal it reads as a DIFFERENT value, which condition 4 would
    treat as a contradiction and retract both sides (R-25) over pure formatting.
    Dedupe still compares RAW, so a legacy row is seen as changed and rewritten clean.
    """
    from . import faq_clean

    return _norm(faq_clean.clean_faq_answer(text).text)


def _gate_version() -> str:
    from services.api.config_flags_extra import kb_gate_version

    return kb_gate_version()


def record_value_conflict(
    conn: Any, tenant_id: str, *, attribute: str, subject_a: str, subject_b: str,
    detail: str, scope_id: int | None,
) -> int:
    """File (or refresh) a ``kb_conflict`` row for two disagreeing published values."""
    a, b = sorted((subject_a, subject_b))
    with conn.cursor() as cur:
        cur.execute(
            UPSERT_CONFLICT,
            (tenant_id, scope_id, attribute[:200], a, b, CONFLICT_KIND_VALUE,
             detail[:500]))
        conflict_id = int(cur.fetchone()["id"])
    # R-3 (spec llm-cache-and-serving): a document now caught in an open conflict
    # should not keep serving cached answers. The subjects may be faq:/fact:/document:;
    # evict only the ``document:`` ones (best-effort).
    _evict_answer_cache_documents(tenant_id, (a, b))
    return conflict_id


def _retract(conn: Any, tenant_id: str, row: dict[str, Any], *, reason: str,
             detail: str, actor: str, version: str) -> int | None:
    """Pull one FAQ row out of T1 with an audited reason."""
    faq_id = int(row["id"])
    faq_store.add_revision(conn, tenant_id, faq_id, note=f"retract: {reason}",
                           edited_by=actor)
    ok = faq_store.update_faq(conn, tenant_id, faq_id, status="retracted",
                              retract_reason=reason, bump_revision=True)
    if not ok:
        return None
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_RETRACTED, subject_id=faq_id,
                       document_id=row.get("source_document_id"),
                       section_path=str(row.get("section_path") or ""),
                       reason_code=reason, detail=detail, gate_version=version,
                       actor=actor)
    return faq_id


def _reconcile_existing(
    conn: Any, tenant_id: str, doc: dict[str, Any], sections: dict[int, dict[str, Any]],
    report: gate.GateReport, *, actor: str, version: str,
) -> None:
    """Align already-derived rows with the document's CURRENT sections: a generated row
    whose source section is gone or whose hash changed ⇒ ``retracted`` (re-proposed and
    re-gated in the same run); a manual row in the same situation ⇒ ``needs_review`` +
    pulled from T1, never overwritten (R-28)."""
    live_hashes = {int(s["id"]): s["content_hash"] for s in sections.values()}
    document_id = int(doc["id"])
    rows = faq_store.list_faq(conn, tenant_id, document_id=document_id, limit=500)
    for row in rows:
        if row["status"] not in ("published", "candidate"):
            continue
        section_id, manual = row.get("section_id"), row["origin"] == "manual"   # #2749
        current = (section_tree.current_hashes(sections, int(section_id), own_hash_ok=not manual)
                   if section_id else ())
        stored_hash = row.get("source_content_hash")
        if current and (stored_hash is None or stored_hash in current):
            continue   # unchanged
        detail = ("mục văn bản nguồn không còn tồn tại"
                  if not current else "nội dung mục nguồn đã thay đổi")
        if manual:
            if not row.get("needs_review"):
                faq_store.update_faq(conn, tenant_id, int(row["id"]), needs_review=True,
                                     needs_review_reason=gate.REASON_SOURCE_CHANGED)
                faq_store.log_gate(
                    conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                    decision=gate.DECISION_RETRACTED, subject_id=int(row["id"]),
                    document_id=document_id, section_path=str(row.get("section_path") or ""),
                    reason_code=gate.REASON_SOURCE_CHANGED,
                    detail=f"{detail} — bản sửa tay cần xem lại, tạm gỡ khỏi T1",
                    gate_version=version, actor=actor)
                report.needs_review_ids.append(int(row["id"]))
            continue
        retracted = _retract(conn, tenant_id, row, reason=gate.REASON_SOURCE_CHANGED,
                             detail=detail, actor=actor, version=version)
        if retracted is not None:
            report.retracted_ids.append(retracted)
    # Facts carry no manual origin yet — a changed source simply retracts them.
    stale_sections = [
        sid for sid in _fact_section_ids(conn, tenant_id, document_id)
        if sid not in live_hashes
    ]
    if stale_sections:
        fact_store.retract_facts_for_document(
            conn, tenant_id, document_id, reason=gate.REASON_SOURCE_CHANGED,
            section_ids=stale_sections)


def _fact_section_ids(conn: Any, tenant_id: str, document_id: int) -> list[int]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT f.section_id FROM kb_fact f JOIN kb_section s ON s.id = f.section_id "
            "WHERE f.tenant_id = %s AND s.document_id = %s AND f.section_id IS NOT NULL",
            (tenant_id, int(document_id)))
        return [int(r["section_id"]) for r in cur.fetchall()]


def _publish_faq(
    conn: Any, tenant_id: str, doc: dict[str, Any], section: dict[str, Any],
    proposal: Any, scope_ids: Sequence[int], existing: dict[str, Any] | None,
    *, actor: str, version: str,
) -> int:
    """Write a gate-approved FAQ row INTO THE APPROVAL CHAIN (+ applicability, journal).

    R-19 #15: a generated FAQ never lands on ``published`` — it enters the chain's first stage
    (:func:`faq_approval.entry_state`) and only the FINAL stage's yes crosses the serving
    boundary. A tenant with no chain keeps the historical direct publish, so the gate's
    contract ("what it admits is what it writes") is unchanged; the chain adds WHO must agree
    before employees see it.

    A row whose (already cleaned) answer still addresses the reader as "bạn"/"tôi" keeps
    its tone finding in the JOURNAL only (``reason_code``, :func:`faq_clean.observe_tone`
    + metric) — R-2: it is never written to ``needs_review``, because that column means
    "do not serve this" and a stiff voice is not a reason to withdraw an answer the gate
    just proved verbatim (rules.md §4.7; same posture as ``needs_dup_review``, R-11)."""
    from . import faq_clean

    answer = faq_store.answer_from_spans(proposal.answer_spans)
    published_by = f"gate:{version}"
    tone = faq_clean.observe_tone(answer)
    review_reason = faq_clean.REASON_TONE_PRONOUN if tone else None
    detail = "còn đại từ sai trong thân đáp án — ghi nhận cho HR, vẫn phục vụ ở T1" if tone else ""
    status, stage_id = faq_approval.entry_state(conn, tenant_id, document_id=doc["id"])
    if existing is None:  # R-18: provenance + display number written once, here
        faq_id = faq_provenance.insert_generated(
            conn, tenant_id, proposal, question=proposal.question, answer=answer,
            answer_spans=proposal.answer_spans, paraphrases=proposal.paraphrases,
            document_id=int(doc["id"]), section_id=int(section["id"]),
            section_path=str(section.get("section_path") or ""), origin="generated",
            status=status, approval_stage_id=stage_id, section_ord=int(section["ord"]),
            effective_from=doc.get("effective_from"),
            effective_to=doc.get("effective_to"), published_by=published_by,
            source_content_hash=section.get("content_hash"),
            embedding=faq_store.embed_question(proposal.question))
    else:
        faq_id = int(existing["id"])
        # ``needs_review`` is deliberately absent: tone no longer sets it (R-2) and a flag
        # another check owns (``faq_rebind``'s unproven binding) is not ours to clear.
        faq_store.add_revision(conn, tenant_id, faq_id, note="regenerate", edited_by=actor)
        faq_store.update_faq(
            conn, tenant_id, faq_id, question=proposal.question, answer=answer,
            answer_spans=list(proposal.answer_spans),
            paraphrases=list(proposal.paraphrases), status=status,
            approval_stage_id=stage_id, section_ord=int(section["ord"]),
            published_by=published_by, reject_reason=None, retract_reason=None,
            effective_from=doc.get("effective_from"), effective_to=doc.get("effective_to"),
            section_id=int(section["id"]),
            section_path=str(section.get("section_path") or ""),
            source_content_hash=section.get("content_hash"),
            embedding=faq_store.embed_question(proposal.question), bump_revision=True)
    faq_store.write_applicability(conn, tenant_id, faq_id, scope_ids)
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=(gate.DECISION_PUBLISHED if stage_id is None
                                 else faq_approval.DECISION_SUBMITTED),
                       subject_id=faq_id, document_id=int(doc["id"]),
                       section_path=str(section.get("section_path") or ""),
                       reason_code=review_reason or gate.REASON_OK, detail=detail,
                       gate_version=version, actor=actor, approval_stage_id=stage_id)
    return faq_id


def _reject_faq(
    conn: Any, tenant_id: str, doc: dict[str, Any], proposal: Any,
    outcome: gate.GateOutcome, existing: dict[str, Any] | None, section_path: str,
    *, actor: str, version: str,
) -> int:
    """Quarantine a failed proposal as ``rejected`` (visible to KB admins, R-24).

    Written WITHOUT an embedding so it can never be served even if its status were flipped
    by mistake — ``find_faq`` requires ``embedding IS NOT NULL``."""
    answer = faq_store.answer_from_spans(proposal.answer_spans)
    if existing is not None and existing["origin"] == "generated":
        faq_id = int(existing["id"])
        faq_store.add_revision(conn, tenant_id, faq_id, note=f"reject: {outcome.reason}",
                               edited_by=actor)
        faq_store.update_faq(conn, tenant_id, faq_id, status="rejected",
                             reject_reason=f"{outcome.reason}: {outcome.detail}"[:500],
                             embedding=None, bump_revision=True)
    else:
        faq_id = faq_provenance.insert_generated(
            conn, tenant_id, proposal, question=proposal.question, answer=answer,
            answer_spans=proposal.answer_spans, paraphrases=proposal.paraphrases,
            document_id=int(doc["id"]), section_path=section_path, origin="generated",
            status="rejected", reject_reason=f"{outcome.reason}: {outcome.detail}"[:500])
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                       decision=gate.DECISION_REJECTED, subject_id=faq_id,
                       document_id=int(doc["id"]), section_path=section_path,
                       reason_code=outcome.reason, detail=outcome.detail,
                       gate_version=version, actor=actor)
    return faq_id


def _gate_one_faq(
    conn: Any, tenant_id: str, doc: dict[str, Any], sections: dict[int, dict[str, Any]],
    proposal: Any, scope_ids: Sequence[int], report: gate.GateReport,
    *, actor: str, version: str,
) -> None:
    from . import faq_clean

    # G3: strip sheet scaffolding ONCE, before any condition runs, so verbatim verification,
    # dedupe, conflict detection and the written row all see the SAME text. Cleaning at write
    # time only would make dedupe compare an uncleaned candidate against a cleaned row and
    # republish on every run. Cleaning cuts a prefix/suffix only, so condition 1 (R-24) holds.
    section = sections.get(int(proposal.section_ord))  # #2789: one row ⇒ every level
    proposal = faq_levels.complete(faq_clean.clean_proposal(proposal), section and section["text"])
    if section is None:
        outcome = gate.GateOutcome(False, gate.REASON_SECTION_MISSING,
                                   f"không tìm thấy mục ord={proposal.section_ord}")
        report.rejected_faq_ids.append(_reject_faq(
            conn, tenant_id, doc, proposal, outcome, None, "", actor=actor,
            version=version))
        return
    section_path = str(section.get("section_path") or "")
    existing = faq_store.find_existing(conn, tenant_id, question=proposal.question,
                                       section_id=int(section["id"]),
                                       document_id=int(doc["id"]))
    # A manual edit, or a live row a human released/decided, is authoritative (R-28, R-6).
    if existing is not None and faq_regen.is_protected(conn, tenant_id, existing):
        report.duplicate_faq_ids.append(int(existing["id"]))
        faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                           decision=gate.DECISION_REJECTED,
                           subject_id=int(existing["id"]), document_id=int(doc["id"]),
                           section_path=section_path, reason_code=gate.REASON_MANUAL,
                           detail="đã có bản sửa tay — không ghi đè", gate_version=version,
                           actor=actor)
        return

    outcome = gate.verify_proposal(conn, tenant_id, sections, proposal, scope_ids)
    if not outcome.ok:
        # R-12: re-ask the proposer (≤2 rounds, metered), judged by this SAME check (spans +
        # R-3); unfixable ⇒ unchanged ⇒ the reject below is the pre-R-12 one.
        proposal = faq_revise.revise_proposal(
            proposal, outcome, section["text"], tenant_id,
            verify=lambda p: gate.verify_proposal(conn, tenant_id, sections, p, scope_ids))
        outcome = gate.verify_proposal(conn, tenant_id, sections, proposal, scope_ids)
    if not outcome.ok:
        report.rejected_faq_ids.append(_reject_faq(
            conn, tenant_id, doc, proposal, outcome, existing, section_path,
            actor=actor, version=version))
        return

    answer = faq_store.answer_from_spans(proposal.answer_spans)
    rivals = faq_store.published_rivals(
        conn, tenant_id, question=proposal.question, scope_ids=scope_ids,
        exclude_id=int(existing["id"]) if existing else None)
    disagreeing = [r for r in rivals if _clean_norm(r.get("answer")) != _norm(answer)]
    if disagreeing:
        for rival in disagreeing:
            report.conflict_ids.append(record_value_conflict(
                conn, tenant_id, attribute=f"faq:{faq_store.question_key(proposal.question)}",
                subject_a=f"faq:{rival['id']}", subject_b=f"document:{doc['id']}",
                detail=("cùng câu hỏi, cùng phạm vi nhưng đáp án khác nhau — "
                        "chặn cả hai cho tới khi nguồn được sửa"),
                scope_id=sorted(scope_ids)[0] if scope_ids else None))
            retracted = _retract(conn, tenant_id, rival, reason=gate.REASON_CONFLICT,
                                 detail="mâu thuẫn với nội dung mới nạp", actor=actor,
                                 version=version)
            if retracted is not None:
                report.retracted_ids.append(retracted)
        conflict_outcome = gate.GateOutcome(
            False, gate.REASON_CONFLICT,
            "mâu thuẫn với FAQ đang xuất bản cùng phạm vi")
        report.rejected_faq_ids.append(_reject_faq(
            conn, tenant_id, doc, proposal, conflict_outcome, existing, section_path,
            actor=actor, version=version))
        return

    # An unchanged answer leaves the row ALONE. "Unchanged" now also covers a row still
    # inside the approval chain (R-19): rewriting it would reset it to stage 1 on every
    # ingest and silently discard the approvals already given.
    if (existing is not None and _norm(existing.get("answer")) == _norm(answer)
            and existing.get("has_embedding")
            and (existing["status"] == "published" or faq_approval.is_pending(existing))):
        report.duplicate_faq_ids.append(int(existing["id"]))
        return
    report.published_faq_ids.append(_publish_faq(
        conn, tenant_id, doc, section, proposal, scope_ids, existing, actor=actor,
        version=version))


def _gate_one_fact(
    conn: Any, tenant_id: str, doc: dict[str, Any], sections: dict[int, dict[str, Any]],
    proposal: Any, scope_ids: Sequence[int], report: gate.GateReport,
    *, actor: str, version: str,
) -> None:
    section = sections.get(int(proposal.section_ord))
    section_path = str(section.get("section_path") or "") if section else ""
    outcome = (
        gate.GateOutcome(False, gate.REASON_SECTION_MISSING,
                         f"không tìm thấy mục ord={proposal.section_ord}")
        if section is None else
        gate.verify_fact(section["text"], value=proposal.value, unit=proposal.unit,
                         value_type=proposal.value_type,
                         evidence_span=proposal.evidence_span)
    )
    existing = (fact_store.find_existing_fact(conn, tenant_id, attribute=proposal.attribute,
                                              section_id=int(section["id"]))
                if section else None)
    if not outcome.ok:
        fact_id = existing["id"] if existing else fact_store.insert_fact(
            conn, tenant_id, attribute=proposal.attribute, value=proposal.value,
            value_type=proposal.value_type, evidence_span=proposal.evidence_span,
            unit=proposal.unit, section_id=section["id"] if section else None,
            status="rejected", reject_reason=f"{outcome.reason}: {outcome.detail}"[:500])
        if existing:
            fact_store.set_fact_status(conn, tenant_id, int(fact_id), status="rejected",
                                       reject_reason=f"{outcome.reason}: {outcome.detail}"[:500])
        report.rejected_fact_ids.append(int(fact_id))
        faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FACT,
                           decision=gate.DECISION_REJECTED, subject_id=int(fact_id),
                           document_id=int(doc["id"]), section_path=section_path,
                           reason_code=outcome.reason, detail=outcome.detail,
                           gate_version=version, actor=actor)
        return

    rivals = fact_store.published_fact_rivals(
        conn, tenant_id, attribute=proposal.attribute, scope_ids=scope_ids,
        exclude_id=int(existing["id"]) if existing else None)
    disagreeing = fcr.conflicting_rivals(conn, tenant_id, int(doc["id"]), proposal.value, rivals)
    if disagreeing:
        for rival in disagreeing:
            report.conflict_ids.append(record_value_conflict(
                conn, tenant_id, attribute=f"fact:{proposal.attribute}",
                subject_a=f"fact:{rival['id']}", subject_b=f"document:{doc['id']}",
                detail=(f"cùng thuộc tính, cùng phạm vi nhưng giá trị khác nhau: "
                        f"{rival.get('value')} vs {proposal.value}"),
                scope_id=sorted(scope_ids)[0] if scope_ids else None))
            fact_store.set_fact_status(conn, tenant_id, int(rival["id"]),
                                       status="retracted",
                                       reject_reason=gate.REASON_CONFLICT)
        rejected_id = int(existing["id"]) if existing else fact_store.insert_fact(
            conn, tenant_id, attribute=proposal.attribute, value=proposal.value,
            value_type=proposal.value_type, evidence_span=proposal.evidence_span,
            unit=proposal.unit, section_id=int(section["id"]), status="rejected",
            reject_reason=gate.REASON_CONFLICT)
        if existing:
            fact_store.set_fact_status(conn, tenant_id, rejected_id, status="rejected",
                                       reject_reason=gate.REASON_CONFLICT)
        report.rejected_fact_ids.append(rejected_id)
        faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FACT,
                           decision=gate.DECISION_REJECTED, subject_id=rejected_id,
                           document_id=int(doc["id"]), section_path=section_path,
                           reason_code=gate.REASON_CONFLICT,
                           detail="mâu thuẫn giá trị cùng phạm vi — chặn cả hai",
                           gate_version=version, actor=actor)
        return

    published_by = f"gate:{version}"
    if existing is None:
        fact_id = fact_store.insert_fact(
            conn, tenant_id, attribute=proposal.attribute, value=proposal.value,
            value_type=proposal.value_type, evidence_span=proposal.evidence_span,
            unit=proposal.unit, section_id=int(section["id"]), status="published",
            published_by=published_by)
    else:
        fact_id = int(existing["id"])
        if _norm(existing.get("value")) == _norm(proposal.value) and \
                existing["status"] == "published":
            report.duplicate_fact_ids.append(fact_id)
            return
        fact_store.set_fact_status(conn, tenant_id, fact_id, status="published")
    faq_store.write_applicability(conn, tenant_id, fact_id, scope_ids, subject_kind="fact")
    faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FACT,
                       decision=gate.DECISION_PUBLISHED, subject_id=fact_id,
                       document_id=int(doc["id"]), section_path=section_path,
                       reason_code=gate.REASON_OK, gate_version=version, actor=actor)
    report.published_fact_ids.append(fact_id)


def publish_derived(
    conn: Any, tenant_id: str, document_id: int, proposals: Any, *,
    actor: str = "system", extracted_scope_ids: Sequence[int] | None = None,
) -> gate.GateReport:
    """Gate + persist every proposal for one document. Caller commits.

    Raises ``ValueError`` only when the document does not belong to ``tenant_id`` — every
    other failure is a *decision* (rejected / retracted / conflict) recorded in the journal,
    because "the gate refused" is normal operation, not an error."""
    version = _gate_version()
    doc = gate.load_document(conn, tenant_id, document_id)
    if doc is None:
        raise ValueError(f"document {document_id} không thuộc tenant {tenant_id!r}")
    scope_ids = sorted({int(s) for s in (doc.get("scope_ids") or [])})
    sections = gate.load_sections(conn, tenant_id, int(doc["id"]), doc.get("content") or "")
    report = gate.GateReport()

    _reconcile_existing(conn, tenant_id, doc, sections, report, actor=actor,
                        version=version)

    for check in (gate.verify_source_live(doc), gate.verify_scope(scope_ids, extracted_scope_ids)):
        if not check.ok:
            report.skipped_reason = check.reason
            faq_store.log_gate(conn, tenant_id, subject_kind=gate.SUBJECT_FAQ,
                               decision=gate.DECISION_REJECTED,
                               document_id=int(doc["id"]), reason_code=check.reason,
                               detail=check.detail, gate_version=version, actor=actor)
            logger.info("kb gate: document %s produces nothing (%s: %s)",
                        document_id, check.reason, check.detail)
            return report

    for proposal in getattr(proposals, "faqs", ()):
        _gate_one_faq(conn, tenant_id, doc, sections, proposal, scope_ids, report,
                      actor=actor, version=version)
    faq_derived.hold_batch_duplicates(conn, tenant_id, doc, report, actor=actor, version=version)
    for proposal in getattr(proposals, "facts", ()):
        _gate_one_fact(conn, tenant_id, doc, sections, proposal, scope_ids, report,
                       actor=actor, version=version)
    logger.info("kb gate tenant=%s doc=%s %s", tenant_id, document_id, report.as_dict())
    return report


# ── R-7: promoting a frequently cache-answered question to a FAQ candidate lives in
# ``faq_promote.py`` (500-LOC budget); it reuses this gate + the same ``faq_store`` writers.
__all__ = ["CONFLICT_KIND_VALUE", "publish_derived", "record_value_conflict"]
