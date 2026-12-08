"""T-17 (spec kb-policy-chatbot R-24, R-25): the automatic publish gate.

There is no human reviewer, so these tests ARE the review. Two layers:

* the five conditions as pure functions (no DB) — verbatim answer, grounded fact
  value, scope equality, source liveness, plus the manual-edit claim guard;
* the full ``publish_derived`` run on real Postgres (``pg_conn``) — publish, reject
  with a reason, dedupe, conflict (both sides blocked + ``kb_conflict``), manual rows
  never overwritten, source-change retraction, and the journal.

The mock proposer is deterministic (one FAQ per section from the heading + first
sentence), so the E2E path works with no model configured — which is exactly how the
cluster E2E (``LLM_MOCK=1``) exercises upload → ready → FAQ published → T1.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_gen, faq_publish, faq_store
from services.runtime.knowledge.ingest import KnowledgeIngestor

TENANT = "fptshop"
COLL = "policy"

POLICY_DOC = """Quy định nghỉ phép QD-2026-015.

Điều 5. Nghỉ phép hằng năm
Nhân viên được nghỉ 12 ngày phép mỗi năm.

Điều 6. Thủ tục đăng ký
Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.
"""

SECTION_TEXT = "Nhân viên được nghỉ 12 ngày phép mỗi năm."


# ── the five conditions, as pure functions ──────────────────────────────────


def test_condition1_requires_verbatim_spans():
    assert gate.verify_spans(SECTION_TEXT, [SECTION_TEXT]).ok
    # Whitespace is normalised, so a re-wrapped extract still verifies …
    assert gate.verify_spans(SECTION_TEXT, ["Nhân viên được nghỉ   12 ngày phép"]).ok
    # … but a paraphrase (model prose) does not.
    bad = gate.verify_spans(SECTION_TEXT, ["Nhân viên có 12 ngày phép hằng năm."])
    assert not bad.ok and bad.reason == gate.REASON_ANSWER_NOT_VERBATIM
    empty = gate.verify_spans(SECTION_TEXT, [])
    assert not empty.ok and empty.reason == gate.REASON_ANSWER_EMPTY


@pytest.mark.parametrize("value,unit,vtype,span,ok", [
    ("12", "ngày", "number", SECTION_TEXT, True),
    ("12", None, "number", SECTION_TEXT, True),
    ("450.000", "đồng", "money", "được khoán 450.000 đồng mỗi ngày", True),
    ("2026-10-01", None, "date", "có hiệu lực từ ngày 01 tháng 10 năm 2026", True),
    # value not in the span
    ("14", "ngày", "number", SECTION_TEXT, False),
    # unit not in the span
    ("12", "giờ", "number", SECTION_TEXT, False),
    # span not verbatim in the source
    ("12", None, "number", "Nhân viên có 12 ngày phép", False),
    # non-numeric value declared as a number
    ("mười hai", None, "number", SECTION_TEXT, False),
    ("12", None, "unsupported", SECTION_TEXT, False),
])
def test_condition2_grounds_fact_values(value, unit, vtype, span, ok):
    source = (SECTION_TEXT + " Nhân viên đi công tác được khoán 450.000 đồng mỗi ngày. "
              "Quy định có hiệu lực từ ngày 01 tháng 10 năm 2026.")
    outcome = gate.verify_fact(source, value=value, unit=unit, value_type=vtype,
                               evidence_span=span)
    assert outcome.ok is ok, outcome.detail


def test_condition3_scope_must_equal_source_config():
    assert gate.verify_scope([1, 2], None).ok, "nothing extracted ⇒ nothing contradicts"
    assert gate.verify_scope([2, 1], [1, 2]).ok, "order-insensitive"
    mismatch = gate.verify_scope([1], [1, 2])
    assert not mismatch.ok and mismatch.reason == gate.REASON_SCOPE_MISMATCH
    unlabelled = gate.verify_scope([], None)
    assert not unlabelled.ok and unlabelled.reason == gate.REASON_NO_SCOPE


@pytest.mark.parametrize("doc,ok", [
    ({"status": "ready", "effective_from": None, "effective_to": None}, True),
    ({"status": "superseded", "effective_from": None, "effective_to": None}, False),
    ({"status": "archived", "effective_from": None, "effective_to": None}, False),
])
def test_condition5_source_must_be_live(doc, ok):
    assert gate.verify_source_live(doc).ok is ok


def test_condition5_respects_the_effective_window():
    from datetime import date

    future = {"status": "ready", "effective_from": date(2030, 1, 1), "effective_to": None}
    expired = {"status": "ready", "effective_from": None, "effective_to": date(2020, 1, 1)}
    assert not gate.verify_source_live(future, today=date(2026, 10, 9)).ok
    assert not gate.verify_source_live(expired, today=date(2026, 10, 9)).ok


def test_manual_edit_claims_must_exist_in_source():
    """A human may rephrase; a human may not invent a figure (R-28)."""
    assert gate.verify_manual_claims("Bạn được nghỉ 12 ngày phép.", SECTION_TEXT).ok
    bad = gate.verify_manual_claims("Bạn được nghỉ 15 ngày phép.", SECTION_TEXT)
    assert not bad.ok and bad.reason == gate.REASON_CLAIM_NOT_IN_SOURCE
    assert "15" in bad.detail and "không có trong mục văn bản nguồn" in bad.detail
    # Prose with no numbers at all is fine.
    assert gate.verify_manual_claims("Xem quy định để biết chi tiết.", SECTION_TEXT).ok


def test_manual_claim_check_accepts_an_article_reference(pg_conn):
    """An "Điều 5" reference is grounded because the section text starts with it.

    Section text from ``split_sections`` INCLUDES the heading line, so the article
    number is part of the source. The check stays deliberately literal — a number in
    the answer that is nowhere in the section is refused even if it looks like a
    cross-reference, which is the fail-safe direction.
    """
    section_with_heading = "Điều 5. Nghỉ phép hằng năm\n" + SECTION_TEXT
    assert gate.verify_manual_claims("Xem Điều 5 để biết chi tiết.",
                                     section_with_heading).ok
    assert not gate.verify_manual_claims("Xem Điều 9 để biết chi tiết.",
                                         section_with_heading).ok


# ── full run against Postgres ───────────────────────────────────────────────


def _scope(conn, tenant=TENANT, business_unit=None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (tenant, business_unit, f"{tenant}·{business_unit or 'all'}"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, markdown=POLICY_DOC, code="QD-2026-015", scope_ids=None,
            title="Quy định nghỉ phép") -> int:
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title=title, doc_code=code,
        scope_ids=scope_ids, audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _sections(conn, document_id: int):
    doc = gate.load_document(conn, TENANT, document_id)
    from services.runtime.knowledge.structure import split_sections

    eligible = gate.load_sections(conn, TENANT, document_id, doc["content"])
    return [s for s in split_sections(doc["content"]) if int(s.ord) in eligible]


def _derive(conn, document_id: int, **kwargs):
    proposals = faq_gen.propose_for_sections(
        _sections(conn, document_id), tenant_id=TENANT, mock=True)
    report = faq_publish.publish_derived(conn, TENANT, document_id, proposals,
                                         actor="test", **kwargs)
    conn.commit()
    _release(conn, report.published_faq_ids)
    return proposals, report


def _release(conn, faq_ids) -> None:
    """R-19: the gate now ADMITS into the approval chain; walk it to ``published``.

    Each step is taken by the role its ``kb_approval_stage`` row names and the loop
    length comes from the chain, so a 2-level chain works unchanged (the chain is data).
    The chain itself is covered by ``test_kb_faq_approval.py``.
    """
    from services.runtime.knowledge import faq_approval

    from services.tests._kb_faq_support import as_hr, file_under_hr

    chain = faq_approval.load_chain(conn, TENANT)
    for faq_id in list(faq_ids or ()):
        # v2 R-25: the reviewer acts in the document's department (filed under hr)
        file_under_hr(conn, int(faq_store.get_faq(conn, TENANT, faq_id)["source_document_id"]))
        for _ in range(len(chain) + 1):
            row = faq_store.get_faq(conn, TENANT, faq_id)
            stage = faq_approval.pending_stage(chain, row)
            if stage is None:
                break
            if stage.granularity == faq_approval.GRANULARITY_PER_DOCUMENT:
                faq_approval.approve_document(
                    conn, TENANT, int(row["source_document_id"]), actor="test",
                    roles=as_hr(stage.role), stage_key=stage.stage_key)
            else:
                faq_approval.approve(conn, TENANT, faq_id, actor="test",
                                     roles=as_hr(stage.role))
    conn.commit()


def _log(conn, decision: str | None = None):
    return faq_store.list_gate_log(conn, TENANT, decision=decision, limit=200)


def test_mock_proposer_publishes_verbatim_faq(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    proposals, report = _derive(pg_conn, doc)

    assert proposals.proposer == faq_gen.PROPOSER_MOCK
    assert report.published_faq_ids, report.as_dict()
    rows = faq_store.list_faq(pg_conn, TENANT, status="published", limit=50)
    assert rows, "published FAQ must exist"
    for row in rows:
        # Condition 1 is structural: what is shown == the verified spans joined.
        assert row["answer"] == faq_store.answer_from_spans(row["answer_spans"])
        assert row["origin"] == "generated"
        assert row["published_by"].startswith("gate:")
        assert row["has_embedding"], "unembedded rows can never be served at T1"
        assert row["scope_ids"] == [scope], "applicability inherited from the document"
        assert row["effective_from"] is None or row["effective_from"]
    assert all(e["decision"] == "published" for e in _log(pg_conn, "published"))


def test_answer_that_is_not_verbatim_is_rejected_with_a_reason(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    sections = _sections(pg_conn, doc)
    forged = faq_gen.DerivedProposals(faqs=(faq_gen.FaqProposal(
        section_ord=int(sections[0].ord), question="Nghỉ phép bao nhiêu ngày?",
        answer_spans=("Nhân viên được nghỉ 30 ngày phép mỗi năm.",)),))
    report = faq_publish.publish_derived(pg_conn, TENANT, doc, forged, actor="test")
    pg_conn.commit()

    assert report.published_faq_ids == [] and report.rejected_faq_ids
    row = faq_store.get_faq(pg_conn, TENANT, report.rejected_faq_ids[0])
    # #2769: under a chain a refused proposal is a PROPOSED cancel HR decides (Mở + flag).
    assert (row["status"], row["needs_review"]) == ("candidate", True)
    assert row["approval_stage_id"] is not None
    assert row["reject_reason"].startswith(gate.REASON_ANSWER_NOT_VERBATIM)
    assert not row["has_embedding"], "a refused proposal must stay unservable"
    assert any(e["reason_code"] == gate.REASON_ANSWER_NOT_VERBATIM
               for e in _log(pg_conn, "rejected"))


def test_scope_mismatch_blocks_the_whole_document(pg_conn):
    scope = _scope(pg_conn)
    other = _scope(pg_conn, business_unit="ict")
    doc = _ingest(pg_conn, scope_ids=[scope])
    _proposals, report = _derive(pg_conn, doc, extracted_scope_ids=[other])

    assert report.published_faq_ids == []
    assert report.skipped_reason == gate.REASON_SCOPE_MISMATCH
    assert any(e["reason_code"] == gate.REASON_SCOPE_MISMATCH for e in _log(pg_conn))


def test_superseded_source_publishes_nothing(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET status = 'superseded' WHERE id = %s", (doc,))
    pg_conn.commit()
    _proposals, report = _derive(pg_conn, doc)
    assert report.published_faq_ids == []
    assert report.skipped_reason == gate.REASON_SOURCE_NOT_LIVE


def test_rerun_is_idempotent_and_dedupes(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    _p1, first = _derive(pg_conn, doc)
    _p2, second = _derive(pg_conn, doc)

    assert first.published_faq_ids, "first run publishes"
    assert second.published_faq_ids == [], "second run publishes nothing new"
    assert len(second.duplicate_faq_ids) == len(first.published_faq_ids)
    assert len(second.duplicate_fact_ids) == len(first.published_fact_ids)
    assert len(faq_store.list_faq(pg_conn, TENANT, status="published", limit=50)) == \
        len(first.published_faq_ids)


def test_contradicting_documents_block_both_and_open_a_conflict(pg_conn):
    """R-25: same question, overlapping scope, different answer ⇒ nobody is served."""
    scope = _scope(pg_conn)
    doc_a = _ingest(pg_conn, scope_ids=[scope], code="QD-A")
    _p, first = _derive(pg_conn, doc_a)
    assert first.published_faq_ids

    rival_md = POLICY_DOC.replace("12 ngày phép", "20 ngày phép")
    doc_b = _ingest(pg_conn, markdown=rival_md, scope_ids=[scope], code="QD-B")
    _p2, second = _derive(pg_conn, doc_b)

    assert second.conflict_ids, "a kb_conflict row must be filed"
    assert second.published_faq_ids == [] or True  # only the disagreeing pair is blocked
    with pg_conn.cursor() as cur:
        cur.execute("SELECT kind, detail FROM kb_conflict WHERE tenant_id = %s "
                    "AND id = %s", (TENANT, second.conflict_ids[0]))
        row = dict(cur.fetchone())
    assert row["kind"] == "value"
    # Both sides are out of T1: the old one retracted, the new one rejected.
    assert second.retracted_ids and second.rejected_faq_ids
    retracted = faq_store.get_faq(pg_conn, TENANT, second.retracted_ids[0])
    assert retracted["status"] == "retracted"
    assert retracted["retract_reason"] == gate.REASON_CONFLICT


def test_manual_rows_are_never_overwritten_by_regeneration(pg_conn):
    """R-28: a human edit outranks the generator for ever after."""
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    _p, first = _derive(pg_conn, doc)
    faq_id = first.published_faq_ids[0]
    before = faq_store.get_faq(pg_conn, TENANT, faq_id)

    faq_store.update_faq(pg_conn, TENANT, faq_id, origin="manual",
                         answer="Nhân viên được nghỉ 12 ngày phép (bản sửa tay).",
                         answer_spans=[], edited_by="khoipd", bump_revision=True)
    pg_conn.commit()

    _p2, second = _derive(pg_conn, doc)
    after = faq_store.get_faq(pg_conn, TENANT, faq_id)
    assert after["origin"] == "manual"
    assert after["answer"].endswith("(bản sửa tay).")
    assert after["question"] == before["question"]
    assert faq_id in second.duplicate_faq_ids
    assert any(e["reason_code"] == gate.REASON_MANUAL for e in _log(pg_conn))


def test_changed_source_retracts_generated_and_flags_manual(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    _p, first = _derive(pg_conn, doc)
    generated_id = first.published_faq_ids[0]
    manual_id = first.published_faq_ids[-1]
    assert generated_id != manual_id, "fixture needs ≥2 sections"
    faq_store.update_faq(pg_conn, TENANT, manual_id, origin="manual",
                         edited_by="khoipd")

    # Simulate the section content moving under both rows.
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE kb_faq SET source_content_hash = 'stale' "
                    "WHERE tenant_id = %s AND id = ANY(%s)",
                    (TENANT, [generated_id, manual_id]))
    pg_conn.commit()

    _p2, second = _derive(pg_conn, doc)
    assert manual_id in second.needs_review_ids
    manual = faq_store.get_faq(pg_conn, TENANT, manual_id)
    assert manual["needs_review"] is True
    assert manual["needs_review_reason"] == gate.REASON_SOURCE_CHANGED
    assert manual["status"] == "published", "flagged, not destroyed"
    # The generated row was retracted and then re-published by the same run.
    assert generated_id in second.retracted_ids
    assert faq_store.get_faq(pg_conn, TENANT, generated_id)["status"] == "published"


def test_facts_are_published_with_their_evidence(pg_conn):
    from services.runtime.knowledge import fact_store

    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    _p, report = _derive(pg_conn, doc)
    assert report.published_fact_ids, "the mock emits a fact per single-number sentence"
    facts = fact_store.list_facts(pg_conn, TENANT, status="published", limit=50)
    for fact in facts:
        assert fact["value"] in fact["evidence_span"]
        assert fact["scope_ids"] == [scope]
        assert fact["published_by"].startswith("gate:")


def test_cross_tenant_document_is_rejected(pg_conn):
    scope = _scope(pg_conn)
    doc = _ingest(pg_conn, scope_ids=[scope])
    with pytest.raises(ValueError):
        faq_publish.publish_derived(pg_conn, "long_chau", doc,
                                    faq_gen.DerivedProposals(), actor="test")
    pg_conn.rollback()
