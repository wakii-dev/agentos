"""T-11 / R-12 (spec kb-harness-hardening): aspect coverage + the bounded revise loop.

Report item B6: one policy section became ONE derived FAQ — usually about whichever number
the model noticed first — so an employee asking about the paperwork or the deadline stated in
the same article matched nothing at T1, and any proposal whose span was summarised instead of
copied was dropped on the floor. Three things close that, and this suite pins each one:

* the aspect checklist is **data** (``faq_aspects.ASPECTS``) rendered into the generation
  prompt, so a section is asked for a question per aspect it STATES — and adding an aspect is
  a data edit, never a prompt edit;
* the per-section cap is **configuration** (``config_tunables.get_kb_faq_max_per_section``),
  truncating from the END, which is why the prompt asks for the aspects in table order;
* a span the gate refuses for a fixable reason is **re-asked at most twice**
  (``faq_revise.revise_proposal``) and kept only if the SAME deterministic gate then passes.

The model is a recording stub installed on the ONE canonical door every forced-tool call goes
through (``ai.gateway.call_tool``), so the real ``faq_gen._llm_section`` / ``faq_revise._ask``
code runs — prompt assembly, leftover-sentinel fail-closed, span widening and coercion
included — with nothing on the network. The gate, the stores and the FAQ rows are real, on
the per-test Postgres clone.

What must NOT change is asserted as hard as what must: a curated HR Q&A row and the
deterministic mock proposer are never sent back to a model, a non-span reject (conflict,
missing section, manual edit) is never re-asked, and an unfixable proposal is quarantined with
byte-identical content to the pre-R-12 path.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.gateway import ToolCallOutcome
from services.runtime.knowledge import faq_aspects, faq_gate as gate
from services.runtime.knowledge import faq_gen, faq_publish, faq_revise, faq_store
from services.runtime.knowledge.ingest import KnowledgeIngestor
from services.runtime.knowledge.structure import split_sections

TENANT = "fptshop"
COLL = "policy"

#: One preamble + ONE article that states an amount AND a deadline (the spec's verification
#: case). Keeping it to a single article makes the model-call count deterministic.
POLICY_DOC = """Quy định công tác QD-2026-077.

Điều 3. Công tác phí
Nhân viên đi công tác được khoán 450.000 đồng mỗi ngày. Hồ sơ thanh toán phải gửi trước ngày 05 hằng tháng.
"""
ARTICLE_ORD = 1
AMOUNT_SPAN = "Nhân viên đi công tác được khoán 450.000 đồng mỗi ngày."
DEADLINE_SPAN = "Hồ sơ thanh toán phải gửi trước ngày 05 hằng tháng."
#: Verbatim-looking prose that is NOT in the section — what a summarising model returns and
#: what condition 1 exists to refuse.
PARAPHRASED = "Công tác phí là 450.000 đồng một ngày."

DERIVE_TOOL = "propose_kb_knowledge"
REVISE_TOOL = "revise_kb_answer"


# ── the recording model stub ─────────────────────────────────────────────────


class FakeModel:
    """Script for ``gateway.call_tool``: what to answer, and a record of every call.

    ``faqs`` answers the derivation call; ``revisions`` answers the revise calls in order
    (the last entry repeats, so "always wrong" needs one entry). A revision entry may be a
    list of spans, ``None`` (an empty turn), an ``Exception`` to raise, a dict used as the
    tool input verbatim, or a ready ``ToolCallOutcome`` (used for the leftover-sentinel case).
    """

    def __init__(self, *, faqs=(), facts=(), revisions=()):
        self.calls: list[dict] = []
        self._faqs = [dict(f) for f in faqs]
        self._facts = [dict(f) for f in facts]
        self._revisions = list(revisions)

    def __call__(self, _llm, *, feature, system_prompt, payload, tool, policy,
                 tenant_id="", **_kw):
        self.calls.append({"tool": str(tool.get("name")), "feature": feature,
                           "system_prompt": system_prompt, "payload": payload,
                           "tenant_id": tenant_id})
        if str(tool.get("name")) == DERIVE_TOOL:
            return ToolCallOutcome(data={"faqs": self._faqs, "facts": self._facts})
        item = (self._revisions.pop(0) if len(self._revisions) > 1
                else (self._revisions[0] if self._revisions else None))
        if isinstance(item, BaseException):
            raise item
        if isinstance(item, ToolCallOutcome):
            return item
        if isinstance(item, dict):
            return ToolCallOutcome(data=item)
        return ToolCallOutcome(data={"answer_spans": list(item or [])})

    def tools_called(self) -> list[str]:
        return [c["tool"] for c in self.calls]

    def count(self, tool: str) -> int:
        return sum(1 for c in self.calls if c["tool"] == tool)

    def last(self, tool: str) -> dict:
        return [c for c in self.calls if c["tool"] == tool][-1]


def install(monkeypatch, model: FakeModel) -> FakeModel:
    """Patch the ONE gateway door both the derive and the revise call import."""
    monkeypatch.setattr("services.runtime.ai.gateway.call_tool", model)
    return model


def revise_metric(result: str) -> float:
    return faq_revise.REVISE_TOTAL.labels(result=result)._value.get()


def article_sections(markdown: str = POLICY_DOC):
    """Only the ARTICLE section — one derive call, one proposal set, no ambiguity."""
    return [s for s in split_sections(markdown) if int(s.ord) == ARTICLE_ORD]


def llm_proposal(*spans: str, question: str = "Công tác phí bao nhiêu một ngày?",
                 proposer: str = faq_gen.PROPOSER_LLM) -> faq_gen.FaqProposal:
    return faq_gen.FaqProposal(section_ord=ARTICLE_ORD, question=question,
                               answer_spans=tuple(spans), proposer=proposer)


# ── the checklist is data, and the prompt is generated from it ───────────────


def test_the_checklist_is_data_the_prompt_is_generated_from_it():
    """Ten aspects, stable ascii ids, Vietnamese text — and one rendering of the table."""
    assert len(faq_aspects.ASPECTS) == 10
    assert faq_aspects.ASPECT_IDS == tuple(a.aspect_id for a in faq_aspects.ASPECTS)
    assert len(set(faq_aspects.ASPECT_IDS)) == len(faq_aspects.ASPECT_IDS)
    for aspect in faq_aspects.ASPECTS:
        assert aspect.aspect_id == aspect.aspect_id.lower()
        assert aspect.aspect_id.replace("_", "").isalnum() and aspect.aspect_id.isascii()
        assert aspect.label.strip() and aspect.instruction.strip()
        assert not aspect.label.isascii(), "the label is what the model reads, in Vietnamese"
    # The block is DERIVED from the table, so the two cannot drift apart.
    rendered = faq_aspects.checklist_block().splitlines()
    assert len(rendered) == len(faq_aspects.ASPECTS)
    for line, aspect in zip(rendered, faq_aspects.ASPECTS):
        assert line == f"- {aspect.label} ({aspect.aspect_id}): {aspect.instruction}"


def test_the_generation_prompt_asks_for_every_aspect_in_table_order():
    """R-12: the checklist reaches the model, in order, as a COVERAGE instruction."""
    prompt = faq_gen._SYSTEM_PROMPT
    assert "COVERAGE" in prompt
    positions = []
    for aspect in faq_aspects.ASPECTS:
        assert aspect.label in prompt and f"({aspect.aspect_id})" in prompt
        assert aspect.instruction in prompt
        positions.append(prompt.index(f"({aspect.aspect_id})"))
    assert positions == sorted(positions), "the cap truncates from the end — order is meaning"
    # Rule 4 (propose nothing the section does not state) must still outrank coverage.
    assert prompt.index("4. Propose nothing") < prompt.index("COVERAGE")
    assert "rule 4 wins" in prompt


def test_a_section_with_an_amount_and_a_deadline_is_asked_about_both_aspects(monkeypatch):
    """The spec's case: the model is asked to cover the aspects the section states.

    The stub answers with one FAQ per aspect; both survive coercion with their verbatim
    spans, which is what the gate then gets to verify.
    """
    model = install(monkeypatch, FakeModel(faqs=[
        {"question": "Công tác phí bao nhiêu một ngày?", "answer_spans": [AMOUNT_SPAN]},
        {"question": "Hồ sơ thanh toán phải gửi khi nào?", "answer_spans": [DEADLINE_SPAN]},
    ]))
    out = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False)

    assert out.proposer == faq_gen.PROPOSER_LLM and out.errors == ()
    asked = model.last(DERIVE_TOOL)
    amount = next(a for a in faq_aspects.ASPECTS if a.aspect_id == "amount")
    deadline = next(a for a in faq_aspects.ASPECTS if a.aspect_id == "deadline")
    for aspect in (amount, deadline):
        assert aspect.label in asked["system_prompt"], f"{aspect.aspect_id} was not asked for"
    assert AMOUNT_SPAN in asked["payload"]["section_text"], "the section itself must be sent"
    assert asked["feature"] == faq_gen.FEATURE and asked["tenant_id"] == TENANT
    assert [f.answer_spans for f in out.faqs] == [(AMOUNT_SPAN,), (DEADLINE_SPAN,)]
    assert all(f.proposer == faq_gen.PROPOSER_LLM for f in out.faqs)


# ── the per-section cap is configuration ────────────────────────────────────


def _cap_proposals(monkeypatch, count: int):
    install(monkeypatch, FakeModel(faqs=[
        {"question": f"Câu hỏi {i}?", "answer_spans": [AMOUNT_SPAN]} for i in range(count)
    ]))
    return faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False).faqs


def test_the_per_section_cap_is_configuration_and_truncates_from_the_end(monkeypatch):
    from services.api import config_tunables

    assert config_tunables.KB_FAQ_MAX_PER_SECTION_DEFAULT == 5, "today's behaviour by default"
    monkeypatch.delenv("AGENTOS_KB_FAQ_MAX_PER_SECTION", raising=False)
    assert len(_cap_proposals(monkeypatch, 7)) == 5

    monkeypatch.setenv("AGENTOS_KB_FAQ_MAX_PER_SECTION", "2")
    kept = _cap_proposals(monkeypatch, 7)
    assert [f.question for f in kept] == ["Câu hỏi 0?", "Câu hỏi 1?"], "keeps the FIRST ones"

    monkeypatch.setenv("AGENTOS_KB_FAQ_MAX_PER_SECTION", "9")
    assert len(_cap_proposals(monkeypatch, 7)) == 7


@pytest.mark.parametrize("raw,expected", [("0", 1), ("-3", 1), ("nine", 5), ("", 5)])
def test_a_malformed_cap_degrades_to_one_never_to_zero(monkeypatch, raw, expected):
    """A ``0`` cap would silently derive NOTHING from every document ever ingested."""
    from services.api.config_tunables import get_kb_faq_max_per_section

    monkeypatch.setenv("AGENTOS_KB_FAQ_MAX_PER_SECTION", raw)
    assert get_kb_faq_max_per_section() == expected


# ── who proposed it decides whether it may be re-asked ──────────────────────


def test_each_proposal_records_who_proposed_it(monkeypatch):
    """``proposer`` is per-PROPOSAL because one LLM run carries curated rows too."""
    sheet = """Điều 9. Hỏi đáp

- Câu hỏi: Công tác phí bao nhiêu một ngày?
- Trả lời: Được khoán 450.000 đồng mỗi ngày.
"""
    section = split_sections(sheet)[-1]
    curated = faq_gen.qa_row_proposal(section)
    assert curated is not None and curated.proposer == faq_gen.PROPOSER_CURATED

    mocked = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=True)
    assert mocked.faqs and all(f.proposer == faq_gen.PROPOSER_MOCK for f in mocked.faqs)

    install(monkeypatch, FakeModel(faqs=[
        {"question": "Công tác phí bao nhiêu một ngày?", "answer_spans": [AMOUNT_SPAN]}]))
    live = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False)
    assert live.faqs[0].proposer == faq_gen.PROPOSER_LLM
    # A hand-built proposal (a test fixture, a future call site) defaults to "do not re-ask".
    assert faq_gen.FaqProposal(section_ord=0, question="q", answer_spans=("a",)).proposer == ""


def test_widening_a_span_carries_every_other_field(monkeypatch):
    """``_with_full_sentences`` must not drop a field it does not know about.

    It rebuilds the proposal, so the revise-eligibility tag (and the ways of asking) ride
    on ``dataclasses.replace``; a re-construction silently loses whatever was added last.
    """
    install(monkeypatch, FakeModel(faqs=[{
        "question": "Công tác phí bao nhiêu một ngày?",
        "answer_spans": ["450.000 đồng"],          # a fragment — gets widened
        "paraphrases": ["cong tac phi bao nhieu", "công tác phí 1 ngày?", "phí đi công tác"],
    }]))
    faq = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT,
                                       mock=False).faqs[0]
    assert faq.answer_spans == (AMOUNT_SPAN,), "widened to the whole sentence"
    assert faq.proposer == faq_gen.PROPOSER_LLM
    assert len(faq.paraphrases) == 3


# ── the revise loop: bounded, gated, and only for the model's own spans ─────


@pytest.mark.parametrize("reason", [
    gate.REASON_CONFLICT, gate.REASON_SECTION_MISSING, gate.REASON_MANUAL,
    gate.REASON_SCOPE_MISMATCH, gate.REASON_OK,
])
def test_only_a_refused_span_is_ever_re_asked(monkeypatch, reason):
    """A refusal about the SUBJECT must never be overruled by a second model opinion."""
    model = install(monkeypatch, FakeModel(revisions=[[AMOUNT_SPAN]]))
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.GateOutcome(False, reason, "…")

    assert faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT) is proposal
    assert model.calls == [], "no model call for a non-span reject"


def test_both_span_reasons_are_declared_revisable():
    # kb-faq-admin-restore R-3 adds the two answer-quality reasons (heading-only answer,
    # question without its qualifier): the section still answers, so a re-ask may recover it.
    assert gate.REVISABLE_REASONS == (gate.REASON_ANSWER_NOT_VERBATIM,
                                      gate.REASON_ANSWER_EMPTY,
                                      gate.REASON_ANSWER_HEADING_ONLY,
                                      gate.REASON_QUESTION_MISSING_QUALIFIER)
    assert all(r in gate.REASONS for r in gate.REVISABLE_REASONS)


@pytest.mark.parametrize("proposer", [faq_gen.PROPOSER_CURATED, faq_gen.PROPOSER_MOCK, ""])
def test_only_the_models_own_proposal_is_re_asked(monkeypatch, proposer):
    model = install(monkeypatch, FakeModel(revisions=[[AMOUNT_SPAN]]))
    proposal = llm_proposal(PARAPHRASED, proposer=proposer)
    outcome = gate.verify_spans(AMOUNT_SPAN, proposal.answer_spans)

    assert faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT) is proposal
    assert model.calls == []


def test_a_retry_may_change_the_spans_and_nothing_else(monkeypatch):
    """The question is the search key the caller already matched a row against."""
    model = install(monkeypatch, FakeModel(revisions=[
        {"answer_spans": [AMOUNT_SPAN], "question": "MỘT CÂU HỎI KHÁC",
         "paraphrases": ["lạc đề"]},
    ]))
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.verify_spans(AMOUNT_SPAN, proposal.answer_spans)
    before = revise_metric("accepted")

    fixed = faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT)
    assert fixed.answer_spans == (AMOUNT_SPAN,)
    assert fixed.question == proposal.question and fixed.paraphrases == proposal.paraphrases
    assert fixed.proposer == faq_gen.PROPOSER_LLM and fixed.section_ord == ARTICLE_ORD
    assert revise_metric("accepted") == before + 1
    # The reason the gate gave is what the model is told to fix.
    asked = model.last(REVISE_TOOL)
    assert asked["payload"]["reject_reason"] == gate.REASON_ANSWER_NOT_VERBATIM
    assert asked["payload"]["rejected_spans"] == [PARAPHRASED]
    assert AMOUNT_SPAN in asked["payload"]["section_text"]
    assert asked["payload"]["question"] == proposal.question


def test_the_loop_stops_after_two_retries(monkeypatch):
    model = install(monkeypatch, FakeModel(revisions=[["vẫn sai"], ["lại sai"], ["sai nữa"]]))
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.verify_spans(AMOUNT_SPAN, proposal.answer_spans)
    before = revise_metric("exhausted")

    assert faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT) is proposal
    assert model.count(REVISE_TOOL) == faq_revise.MAX_REVISIONS == 2
    assert revise_metric("exhausted") == before + 1
    # Round 2 is told what round 1 got wrong, not what the first proposal got wrong.
    assert model.last(REVISE_TOOL)["payload"]["rejected_spans"] == ["vẫn sai"]


@pytest.mark.parametrize("script,result", [
    ([None], "empty"),
    ([[]], "empty"),
    ([RuntimeError("model unavailable")], "error"),
    ([TimeoutError("read timeout")], "error"),
    ([ValueError("bad tool input")], "error"),
])
def test_a_retry_that_produces_nothing_keeps_the_original_reject(monkeypatch, script, result):
    """A model fault is a RECALL problem: degrade to the historical reject, never raise."""
    install(monkeypatch, FakeModel(revisions=script))
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.verify_spans(AMOUNT_SPAN, proposal.answer_spans)
    before = revise_metric(result)

    assert faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT) is proposal
    assert revise_metric(result) == before + 1


def test_an_unrestored_redaction_sentinel_is_never_revised_into_an_answer(monkeypatch):
    """Fail closed: a masked token the gateway could not restore would be published as
    part of a span the gate certifies as "verbatim"."""
    install(monkeypatch, FakeModel(revisions=[
        ToolCallOutcome(data={"answer_spans": [AMOUNT_SPAN]}, _leftover=["«NAME_1»"]),
    ]))
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.verify_spans(AMOUNT_SPAN, proposal.answer_spans)
    before = revise_metric("empty")

    assert faq_revise.revise_proposal(proposal, outcome, AMOUNT_SPAN, TENANT) is proposal
    assert revise_metric("empty") == before + 1


def test_the_revise_metric_labels_stay_bounded():
    """``result`` is a Prometheus label: an unknown value folds, never creates a series."""
    assert faq_revise.REVISE_RESULTS == ("accepted", "exhausted", "empty", "error")
    before = revise_metric("other")
    faq_revise._metered(object(), "something-new")
    assert revise_metric("other") == before + 1


def test_sheet_scaffolding_is_stripped_from_a_retry_too(monkeypatch):
    """A retry goes through the same cleaner as the first proposal, or the two paths would
    write different text for the same answer (and dedupe would republish for ever)."""
    install(monkeypatch, FakeModel(revisions=[[f"- TRẢ LỜI: {AMOUNT_SPAN}"]]))
    section_text = f"- TRẢ LỜI: {AMOUNT_SPAN}"
    proposal = llm_proposal(PARAPHRASED)
    outcome = gate.verify_spans(section_text, proposal.answer_spans)

    fixed = faq_revise.revise_proposal(proposal, outcome, section_text, TENANT)
    assert fixed.answer_spans == (AMOUNT_SPAN,), "the label was cut, the sentence kept"


# ── the full gate run on real Postgres ──────────────────────────────────────


def _scope(conn, business_unit=None) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_scope (tenant_id, business_unit, label) VALUES (%s, %s, %s) "
            "ON CONFLICT (coalesce(tenant_id, ''), coalesce(business_unit, '')) "
            "DO UPDATE SET label = EXCLUDED.label RETURNING id",
            (TENANT, business_unit, f"{TENANT}·{business_unit or 'all'}"))
        scope_id = int(cur.fetchone()["id"])
    conn.commit()
    return scope_id


def _ingest(conn, *, markdown=POLICY_DOC, code="QD-2026-077") -> int:
    """Ingest through the real ingestor, so sections + hashes are what the gate loads."""
    result = KnowledgeIngestor(conn, TENANT).ingest_document(
        collection_name=COLL, markdown=markdown, title="Quy định công tác",
        doc_code=code, scope_ids=[_scope(conn)], audience=[{"kind": "all"}])
    conn.commit()
    return int(result["document_id"])


def _publish(conn, document_id: int, proposals):
    report = faq_publish.publish_derived(conn, TENANT, document_id, proposals, actor="test")
    conn.commit()
    return report


def _gate_log(conn, decision: str):
    return faq_store.list_gate_log(conn, TENANT, decision=decision, limit=50)


def test_a_refused_span_is_fixed_on_the_retry_and_admitted(pg_conn, monkeypatch):
    """R-12 end to end: summarised ⇒ refused ⇒ re-asked ⇒ verbatim ⇒ into the chain."""
    doc = _ingest(pg_conn)
    model = install(monkeypatch, FakeModel(
        faqs=[{"question": "Công tác phí bao nhiêu một ngày?",
               "answer_spans": [PARAPHRASED]}],
        revisions=[[AMOUNT_SPAN]]))
    proposals = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False)
    assert proposals.faqs[0].answer_spans == (PARAPHRASED,), "the model summarised"
    before = revise_metric("accepted")

    report = _publish(pg_conn, doc, proposals)

    assert report.rejected_faq_ids == [], report.as_dict()
    assert len(report.published_faq_ids) == 1
    assert model.count(REVISE_TOOL) == 1 and revise_metric("accepted") == before + 1
    row = faq_store.get_faq(pg_conn, TENANT, report.published_faq_ids[0])
    assert row["answer"] == AMOUNT_SPAN, "the SOURCE's words, not the model's"
    assert row["answer"] == faq_store.answer_from_spans(row["answer_spans"])
    assert row["question"] == "Công tác phí bao nhiêu một ngày?"
    assert row["origin"] == "generated" and row["has_embedding"]
    assert PARAPHRASED not in str(row["answer_spans"])
    journal = _gate_log(pg_conn, "published") + _gate_log(pg_conn, "submitted")
    assert any(e["reason_code"] == gate.REASON_OK for e in journal), journal


def test_two_failed_retries_quarantine_exactly_what_the_old_path_did(pg_conn, monkeypatch):
    """Unfixable ⇒ the pre-R-12 row, reason and detail — the retry leaves no trace in it."""
    doc = _ingest(pg_conn)
    model = install(monkeypatch, FakeModel(
        faqs=[{"question": "Công tác phí bao nhiêu một ngày?",
               "answer_spans": [PARAPHRASED]}],
        revisions=[["Cũng không có trong mục này."]]))
    proposals = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False)
    before = revise_metric("exhausted")

    report = _publish(pg_conn, doc, proposals)

    assert report.published_faq_ids == [] and len(report.rejected_faq_ids) == 1
    assert model.count(REVISE_TOOL) == 2 and revise_metric("exhausted") == before + 1
    row = faq_store.get_faq(pg_conn, TENANT, report.rejected_faq_ids[0])
    # #2769: under a chain the refused proposal waits for HR as "Đề xuất huỷ", not "Huỷ".
    assert (row["status"], row["needs_review"]) == ("candidate", True)
    assert row["needs_review_reason"] == gate.REASON_ANSWER_NOT_VERBATIM
    assert row["reject_reason"].startswith(gate.REASON_ANSWER_NOT_VERBATIM)
    assert PARAPHRASED in row["reject_reason"], "the ORIGINAL span is what was refused"
    assert row["answer"] == PARAPHRASED and "Cũng không có" not in str(row["answer"])
    assert not row["has_embedding"], "a rejected row must stay unservable"
    assert any(e["reason_code"] == gate.REASON_ANSWER_NOT_VERBATIM
               for e in _gate_log(pg_conn, "rejected"))


def test_a_curated_qa_row_is_never_sent_back_to_the_model(pg_conn, monkeypatch):
    """HR's approved wording is not a model's draft: a refused curated span is a SOURCE
    problem for a human, and "fixing" it would quietly replace the vetted answer."""
    sheet = """Hỏi đáp công tác phí.

Điều 9. Hỏi đáp
- Câu hỏi: Công tác phí bao nhiêu một ngày?
- Trả lời: Được khoán 450.000 đồng mỗi ngày.
"""
    doc = _ingest(pg_conn, markdown=sheet, code="QD-2026-078")
    row = faq_gen.qa_row_proposal(split_sections(sheet)[-1])
    assert row is not None and row.proposer == faq_gen.PROPOSER_CURATED
    # Tamper the span so the gate must refuse it (a sheet whose cell no longer matches
    # the stored section — the only way a curated row fails condition 1).
    from dataclasses import replace

    tampered = replace(row, answer_spans=("Được khoán 500.000 đồng mỗi ngày.",))
    model = install(monkeypatch, FakeModel(revisions=[["Được khoán 450.000 đồng mỗi ngày."]]))

    report = _publish(pg_conn, doc, faq_gen.DerivedProposals(faqs=(tampered,)))

    assert len(report.rejected_faq_ids) == 1 and report.published_faq_ids == []
    assert model.calls == [], "a curated row must never reach a model"


def test_a_mock_proposal_is_never_sent_back_to_the_model(pg_conn, monkeypatch):
    """The mock proposer exists so a cluster with no model still derives; a revise call
    from it would be a model call on the no-model path."""
    doc = _ingest(pg_conn)
    forged = llm_proposal(PARAPHRASED, proposer=faq_gen.PROPOSER_MOCK)
    model = install(monkeypatch, FakeModel(revisions=[[AMOUNT_SPAN]]))

    report = _publish(pg_conn, doc, faq_gen.DerivedProposals(faqs=(forged,)))

    assert len(report.rejected_faq_ids) == 1 and model.calls == []


def test_a_section_stating_two_aspects_yields_a_faq_for_each(pg_conn, monkeypatch):
    """The spec's verification line: amount + deadline ⇒ one published FAQ per aspect."""
    doc = _ingest(pg_conn)
    install(monkeypatch, FakeModel(faqs=[
        {"question": "Công tác phí bao nhiêu một ngày?", "answer_spans": [AMOUNT_SPAN]},
        {"question": "Hồ sơ thanh toán phải gửi khi nào?", "answer_spans": [DEADLINE_SPAN]},
    ]))
    proposals = faq_gen.propose_for_sections(article_sections(), tenant_id=TENANT, mock=False)

    report = _publish(pg_conn, doc, proposals)

    assert len(report.published_faq_ids) == 2, report.as_dict()
    answers = {faq_store.get_faq(pg_conn, TENANT, i)["answer"]
               for i in report.published_faq_ids}
    assert answers == {AMOUNT_SPAN, DEADLINE_SPAN}
