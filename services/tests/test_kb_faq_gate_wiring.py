"""kb-faq-admin-restore T-3 wiring (R-3, R-4): ``faq_publish.publish_derived`` — the ONE
publish path of generated FAQ — runs the new answer-quality gate and holds same-document
near-duplicates. Red when either call is removed from ``publish_derived``.

Synthetic text modelled on v3 doc 308 (RCA §2.2). Question vectors are placed BY HAND
(the test embedder is a hash), the rest is the production path on the per-test PG clone.
"""
from __future__ import annotations

import math

from services.api._kb_db import kb_connection
from services.api.config import get_embedding_dim
from services.runtime.knowledge import faq_gate as gate, faq_publish, faq_store
from services.runtime.knowledge.faq_gen import PROPOSER_LLM, DerivedProposals, FaqProposal
from services.runtime.knowledge.structure import split_sections
from services.tests._kb_doc_fixtures import TENANT, doc, scope

FPT_CARE = """Điều 2. Đối tượng và điều kiện áp dụng
1. Đối với CBNV level 2:
- Có thâm niên làm việc tại công ty từ 5 năm trở lên.
2. Đối với CBNV level 4 trở lên:
- Có thâm niên làm việc tại công ty từ 3 năm trở lên.
Điều 3. Hiệu lực thi hành
Quyết định có hiệu lực kể từ ngày 01/06/2023.
"""


def _ord(needle: str) -> int:
    return next(s.ord for s in split_sections(FPT_CARE) if needle in s.text)


def _p(question: str, span: str) -> FaqProposal:
    return FaqProposal(section_ord=_ord(span), question=question, answer_spans=(span,),
                       proposer=PROPOSER_LLM)


def _vec(axis: int, cos: float) -> list[float]:
    vec = [0.0] * get_embedding_dim()
    vec[axis] = float(cos)
    vec[axis + 1] = math.sqrt(max(0.0, 1.0 - cos * cos))
    return vec


def _publish(proposals, monkeypatch, vectors: dict[str, list[float]] | None = None):
    # No model in this test: the revise loop must not be reached for a real call.
    monkeypatch.setattr("services.runtime.knowledge.faq_revise.revise_proposal",
                        lambda proposal, *a, **k: proposal)
    if vectors:
        monkeypatch.setattr(faq_store, "embed_question",
                            lambda q: vectors.get(q) or _vec(10, 1.0))
    document_id = doc(scope_id=scope(TENANT), title="Chính sách FPT Care", doc_code="FC-W1",
                      body=FPT_CARE)
    with kb_connection() as conn:
        report = faq_publish.publish_derived(conn, TENANT, document_id,
                                             DerivedProposals(faqs=tuple(proposals),
                                                              proposer=PROPOSER_LLM))
        conn.commit()
    return document_id, report


def _reasons(document_id: int) -> dict[int, str]:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT subject_id, reason_code FROM kb_gate_log WHERE tenant_id = %s "
                    "AND document_id = %s AND decision = 'rejected'", (TENANT, document_id))
        return {int(r["subject_id"]): str(r["reason_code"]) for r in cur.fetchall()}


def test_publish_derived_rejects_heading_only_and_missing_qualifier(monkeypatch):
    document_id, report = _publish([
        _p("Chế độ này áp dụng cho đối tượng nào?", "1. Đối với CBNV level 2:"),       # 3998
        _p("Điều kiện để được hưởng chế độ FPT Care là gì?",
           "- Có thâm niên làm việc tại công ty từ 5 năm trở lên."),                  # 3999
        _p("Nhân viên level 2 cần thâm niên bao lâu để hưởng FPT Care?",
           "- Có thâm niên làm việc tại công ty từ 5 năm trở lên."),                  # v2 shape
    ], monkeypatch)
    assert len(report.published_faq_ids) == 1
    assert sorted(_reasons(document_id).values()) == sorted(
        [gate.REASON_ANSWER_HEADING_ONLY, gate.REASON_QUESTION_MISSING_QUALIFIER])


def test_publish_derived_holds_same_document_near_duplicates(monkeypatch):
    span = "Quyết định có hiệu lực kể từ ngày 01/06/2023."
    # Reworded TWINS: only template words differ (R-4 v2 — same subject, same span).
    questions = ["Quyết định có hiệu lực từ khi nào?", "Quyết định có hiệu lực từ khi nào vậy?",
                 "Quyết định này có hiệu lực từ khi nào?"]
    vectors = {q: _vec(0, c) for q, c in zip(questions, (1.0, 0.97, 0.95))}
    document_id, report = _publish([_p(q, span) for q in questions], monkeypatch, vectors)
    assert len(report.published_faq_ids) == 1 and len(report.needs_review_ids) == 2
    with kb_connection() as conn:
        held = [faq_store.get_faq(conn, TENANT, i) for i in report.needs_review_ids]
    assert {(r["status"], r["needs_dup_review"]) for r in held} == {("candidate", True)}


def test_a_re_derive_never_releases_a_held_near_duplicate(monkeypatch):
    """R-4 must survive the NEXT derivation of the same document (re-ingest, OCR approval,
    ``faq_regen`` re-derive): the kept FAQ comes back unchanged (``duplicate_faq_ids``, not
    in the batch) while each held twin is rewritten into the batch — it must be held again
    against the live partner it duplicates, not released because its partner is absent.
    Red when ``hold_batch_duplicates`` compares only the rows written in this run."""
    span = "Quyết định có hiệu lực kể từ ngày 01/06/2023."
    # Reworded TWINS: only template words differ (R-4 v2 — same subject, same span).
    questions = ["Quyết định có hiệu lực từ khi nào?", "Quyết định có hiệu lực từ khi nào vậy?",
                 "Quyết định này có hiệu lực từ khi nào?"]
    vectors = {q: _vec(0, c) for q, c in zip(questions, (1.0, 0.97, 0.95))}
    proposals = DerivedProposals(faqs=tuple(_p(q, span) for q in questions),
                                 proposer=PROPOSER_LLM)
    document_id, first = _publish(list(proposals.faqs), monkeypatch, vectors)
    assert len(first.published_faq_ids) == 1 and len(first.needs_review_ids) == 2
    with kb_connection() as conn:
        again = faq_publish.publish_derived(conn, TENANT, document_id, proposals)
        conn.commit()
        rows = [faq_store.get_faq(conn, TENANT, i)
                for i in (*first.published_faq_ids, *first.needs_review_ids)]
    # Released = published, or inside the approval chain on its way there.
    released = [r["id"] for r in rows
                if r["status"] == "published" or r["approval_stage_id"] is not None]
    assert released == first.published_faq_ids, "a held twin was released by the re-derive"
    assert {(r["status"], r["approval_stage_id"], r["needs_dup_review"])
            for r in rows if r["id"] in first.needs_review_ids} == {("candidate", None, True)}
    assert sorted(again.needs_review_ids) == sorted(first.needs_review_ids)


def test_the_revise_retry_is_judged_by_the_full_gate_not_the_span_check_alone(monkeypatch):
    """A heading-only answer (R-3) is revisable. A retry that copies the heading AGAIN is
    verbatim — the span check alone would call it fixed and stop, and the publish gate
    would then reject the FAQ. Judged by ``verify_proposal`` the loop spends its second
    round and recovers the clause. Red when ``revise_proposal`` ignores ``verify``."""
    from dataclasses import replace

    from services.runtime.knowledge import faq_revise

    heading, clause = "1. Đối với CBNV level 2:", (
        "- Có thâm niên làm việc tại công ty từ 5 năm trở lên.")
    retries = iter([(heading,), (clause,)])
    monkeypatch.setattr(faq_revise, "_ask",
                        lambda proposal, *a, **k: replace(proposal, answer_spans=next(retries)))
    document_id = doc(scope_id=scope(TENANT), title="Chính sách FPT Care", doc_code="FC-W4",
                      body=FPT_CARE)
    proposal = _p("Nhân viên level 2 cần thâm niên bao lâu để hưởng FPT Care?", heading)
    with kb_connection() as conn:
        report = faq_publish.publish_derived(
            conn, TENANT, document_id, DerivedProposals(faqs=(proposal,), proposer=PROPOSER_LLM))
        conn.commit()
        assert len(report.published_faq_ids) == 1, _reasons(document_id)
        row = faq_store.get_faq(conn, TENANT, report.published_faq_ids[0])
    assert row["answer"] == clause


SINH_CON = """Điều 5. Hỗ trợ sinh con
| Đối tượng | Mức hỗ trợ |
|---|---|
| Phó phòng/ASM trở lên | 10 triệu đồng |
| CBQL | 5 triệu đồng |
| CBNV văn phòng | 2 triệu đồng |
"""


def test_publish_writes_every_level_of_the_block_one_row_was_quoted_from(monkeypatch):
    """#2789 (HR 4.2): a generic question quoting ONE row is published with the WHOLE block
    (verbatim lines, so the span gate still proves it); two such proposals for different
    rows land on one answer instead of a ``kb_conflict``. Red when ``_gate_one_faq`` does
    not call ``faq_levels.complete``."""
    monkeypatch.setattr("services.runtime.knowledge.faq_revise.revise_proposal",
                        lambda proposal, *a, **k: proposal)
    ord_ = split_sections(SINH_CON)[-1].ord
    question = "Mức hỗ trợ sinh con là bao nhiêu?"
    proposals = tuple(FaqProposal(section_ord=ord_, question=question, answer_spans=(row,),
                                  proposer=PROPOSER_LLM)
                      for row in ("| CBQL | 5 triệu đồng |", "| CBNV văn phòng | 2 triệu đồng |"))
    document_id = doc(scope_id=scope(TENANT), title="Chính sách phúc lợi", doc_code="PL-2789",
                      body=SINH_CON)
    with kb_connection() as conn:
        report = faq_publish.publish_derived(conn, TENANT, document_id,
                                             DerivedProposals(faqs=proposals,
                                                              proposer=PROPOSER_LLM))
        conn.commit()
        assert len(report.published_faq_ids) == 1 and not report.conflict_ids, \
            _reasons(document_id)
        row = faq_store.get_faq(conn, TENANT, report.published_faq_ids[0])
    assert row["question"] == question
    assert row["answer"].splitlines() == [
        "| Đối tượng | Mức hỗ trợ |", "|---|---|", "| Phó phòng/ASM trở lên | 10 triệu đồng |",
        "| CBQL | 5 triệu đồng |", "| CBNV văn phòng | 2 triệu đồng |"]
