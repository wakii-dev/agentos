"""kb-doc-faq-lifecycle T-5 / R-18: every machine-made FAQ records its provenance at
creation — ``origin_kind``, ``ai_model_version``, ``prompt_version``, ``source_kind`` — plus
a never-reused ``display_seq``, and enters the 2-level chain at its FIRST stage.

Each test is red when its piece is reverted: the gateway-reported model is stamped (not the
configured default); OCR provenance ⇒ ``OCR``; a lead-uploaded document ⇒ ``LEAD``; a prompt
edit changes ``prompt_version``; a regeneration never rewrites provenance; numbering only
moves forward. Synthetic text; no network (the gateway call is stubbed).
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import (
    approval_chain, faq_gen, faq_gen_prompts, faq_promote, faq_provenance, faq_publish,
    faq_store)
from services.runtime.knowledge.faq_gen import (
    PROPOSER_CURATED, PROPOSER_LLM, PROPOSER_MOCK, DerivedProposals, FaqProposal)
from services.runtime.knowledge.faq_lifecycle_store import set_lifecycle_fields
from services.runtime.knowledge.structure import split_sections
from services.runtime.migrations._kb_vocab import (
    ORIGIN_AI, ORIGIN_LEAD, SOURCE_OCR, SOURCE_TEXT)
from services.tests._kb_doc_fixtures import TENANT, doc, scope
from services.tests._kb_identity import GROUPS, claims, fake_idp, grant  # noqa: F401

BODY = """Điều 2. Đối tượng và điều kiện áp dụng
1. Đối với CBNV level 2:
- Có thâm niên làm việc tại công ty từ 5 năm trở lên.
Điều 3. Hiệu lực thi hành
Quyết định có hiệu lực kể từ ngày 01/06/2023.
Các quy định trước đây trái với Quyết định này đều bị bãi bỏ.
"""
EFFECTIVE = "Quyết định có hiệu lực kể từ ngày 01/06/2023."
REPEAL = "Các quy định trước đây trái với Quyết định này đều bị bãi bỏ."
TENURE = "- Có thâm niên làm việc tại công ty từ 5 năm trở lên."
Q_EFFECTIVE = "Quyết định có hiệu lực từ khi nào?"
Q_TENURE = "Nhân viên level 2 cần thâm niên bao lâu để hưởng FPT Care?"

_COLS = ("origin_kind", "ai_model_version", "prompt_version", "source_kind", "display_seq",
         "status", "approval_stage_id")


@pytest.fixture(autouse=True)
def _no_revise(monkeypatch):
    # No model in this suite: the revise loop must never reach a real call.
    monkeypatch.setattr("services.runtime.knowledge.faq_revise.revise_proposal",
                        lambda proposal, *a, **k: proposal)


def _ord(span: str) -> int:
    return next(s.ord for s in split_sections(BODY) if span in s.text)


def _p(question: str, *spans: str, model: str = "gemma-reported",
       prompt: str = "A-0123456789", proposer: str = PROPOSER_LLM) -> FaqProposal:
    return FaqProposal(section_ord=_ord(spans[0]), question=question, answer_spans=spans,
                       proposer=proposer, model_version=model, prompt_version=prompt)


def _doc(code: str) -> int:
    return doc(scope_id=scope(TENANT), title=f"Chính sách {code}", doc_code=code, body=BODY)


def _publish(document_id: int, *proposals: FaqProposal):
    with kb_connection() as conn:
        report = faq_publish.publish_derived(
            conn, TENANT, document_id,
            DerivedProposals(faqs=tuple(proposals), proposer=PROPOSER_LLM))
        conn.commit()
    return report


def _row(faq_id: int) -> dict:
    with kb_connection() as conn, conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join(_COLS)} FROM kb_faq WHERE id = %s", (faq_id,))
        return dict(cur.fetchone())


def _sql(statement: str, params: tuple) -> None:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(statement, params)
        conn.commit()


# ── creation: all four fields + number + first stage ─────────────────────────

def test_a_generated_faq_records_its_provenance_number_and_enters_stage_one():
    document_id = _doc("PV-1")
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert len(report.published_faq_ids) == 1
    row = _row(report.published_faq_ids[0])
    assert (row["origin_kind"], row["ai_model_version"], row["prompt_version"],
            row["source_kind"], row["display_seq"]) == (
        ORIGIN_AI, "gemma-reported", "A-0123456789", SOURCE_TEXT, 1)
    with kb_connection() as conn:
        first = approval_chain.first_stage(approval_chain.resolve_chain(
            conn, TENANT, category_id=approval_chain.category_of_document(
                conn, document_id)).require())
    assert first is not None and first.stage_key == "author-review"
    assert (row["status"], row["approval_stage_id"]) == ("candidate", first.id)


def test_a_gate_rejected_row_is_stamped_too():
    document_id = _doc("PV-2")
    report = _publish(document_id, _p("Chế độ này áp dụng cho đối tượng nào?",
                                      "1. Đối với CBNV level 2:"))
    assert len(report.rejected_faq_ids) == 1
    row = _row(report.rejected_faq_ids[0])
    assert (row["origin_kind"], row["ai_model_version"], row["display_seq"]) == (
        ORIGIN_AI, "gemma-reported", 1)


def test_ocr_document_yields_ocr_source_kind():
    document_id = _doc("PV-3")
    _sql("UPDATE kb_document SET provenance = 'ocr' WHERE id = %s", (document_id,))
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["source_kind"] == SOURCE_OCR


def _owned_by(document_id: int, slug: str, uploader: str, kb_role: str) -> None:
    """``hr`` owns the category; the uploader's TOKEN held ``kb/hr/<level>`` at upload,
    recorded by the upload door (``kb_claims.level_snapshot`` — ADR-0097)."""
    import json

    from services.runtime.knowledge.kb_claims import level_snapshot

    _sql("INSERT INTO kb_category (tenant_id, slug, label, owner_department_slug) "
         "VALUES (%s, %s, %s, %s)", (TENANT, slug, f"Nhóm {slug}", "hr"))
    grant(uploader, "hr", kb_role)
    _sql("UPDATE kb_document SET uploader_username = %s, uploader_levels = %s::jsonb, "
         "category_id = (SELECT id FROM kb_category WHERE tenant_id = %s AND slug = %s) "
         "WHERE id = %s", (uploader, json.dumps(level_snapshot(claims(uploader))), TENANT,
                           slug, document_id))


def test_a_document_uploaded_by_the_final_stage_lead_yields_lead_origin():
    document_id = _doc("PV-4")
    _owned_by(document_id, "pv-lead", "HR.Lead.Pv", "kb.lead")
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["origin_kind"] == ORIGIN_LEAD


def test_the_level_held_at_upload_time_counts_not_a_later_one():
    """Origin is read from the snapshot taken at upload — the IdP losing the group later
    (or gaining it) does not rewrite it; no directory / membership read at generation."""
    document_id = _doc("PV-4B")
    _owned_by(document_id, "pv-lead-b", "hr.lead.b", "kb.lead")
    GROUPS.clear()                                   # the IdP no longer grants it
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["origin_kind"] == ORIGIN_LEAD


def test_a_lead_of_another_department_uploading_stays_ai():
    document_id = _doc("PV-4C")
    _owned_by(document_id, "pv-other", "fin.lead.pv", "kb.author")
    grant("fin.lead.pv", "finance", "kb.lead")       # lead elsewhere, author in hr
    _sql("UPDATE kb_document SET uploader_levels = jsonb_set(uploader_levels, "
         "'{departments,finance}', '\"kb.lead\"') WHERE id = %s", (document_id,))
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["origin_kind"] == ORIGIN_AI


def test_an_author_uploader_stays_ai():
    document_id = _doc("PV-5")
    _owned_by(document_id, "pv-author", "hr.author.pv", "kb.author")
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["origin_kind"] == ORIGIN_AI


def test_an_uploader_outside_every_department_stays_ai():
    document_id = _doc("PV-5B")
    _sql("UPDATE kb_document SET uploader_username = 'nobody' WHERE id = %s", (document_id,))
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE))
    assert _row(report.published_faq_ids[0])["origin_kind"] == ORIGIN_AI


# ── write-once + never-reused numbers ────────────────────────────────────────

def test_regeneration_keeps_the_original_provenance_and_number():
    document_id = _doc("PV-6")
    first = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE, model="model-one",
                                     prompt="A-1111111111"))
    faq_id = first.published_faq_ids[0]
    _sql("UPDATE kb_document SET provenance = 'ocr' WHERE id = %s", (document_id,))
    again = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE, REPEAL, model="model-two",
                                     prompt="B-2222222222"))
    assert again.published_faq_ids == [faq_id]  # the SAME row was rewritten
    with kb_connection() as conn:
        assert faq_store.get_faq(conn, TENANT, faq_id)["answer_spans"] == [EFFECTIVE, REPEAL]
    row = _row(faq_id)
    assert (row["ai_model_version"], row["prompt_version"], row["source_kind"],
            row["display_seq"]) == ("model-one", "A-1111111111", SOURCE_TEXT, 1)


def test_numbers_keep_increasing_after_a_cancel():
    document_id = _doc("PV-7")
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE), _p(Q_TENURE, TENURE))
    ids = report.published_faq_ids
    assert sorted(_row(i)["display_seq"] for i in ids) == [1, 2]
    cancelled = max(ids, key=lambda i: _row(i)["display_seq"])
    with kb_connection() as conn:
        faq_store.update_faq(conn, TENANT, cancelled, status="rejected")
        set_lifecycle_fields(conn, TENANT, cancelled, cancel_by_level=1, cancel_stage=1,
                             cancel_reason_code="SAI_NOI_DUNG")
        conn.commit()
    later = _publish(document_id, _p("Các quy định trái với Quyết định này còn hiệu lực "
                                     "không?", REPEAL))
    assert [_row(i)["display_seq"] for i in later.published_faq_ids] == [3]


# ── where the two versions come from ─────────────────────────────────────────

def _stub_gateway(monkeypatch, *, model: str) -> None:
    from services.runtime.ai import gateway

    data = {"faqs": [{"question": Q_EFFECTIVE, "answer_spans": [EFFECTIVE]}], "facts": []}
    monkeypatch.setattr(gateway, "call_tool", lambda *a, **k: gateway.ToolCallOutcome(
        data=data, model=model, _leftover=[]))


def _sections():
    return [s for s in split_sections(BODY) if EFFECTIVE in s.text]


def test_the_model_is_the_one_the_gateway_reported(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "openai_compat")
    monkeypatch.setenv("LLM_MODEL_LIGHT", "configured-default")
    _stub_gateway(monkeypatch, model="gemma-actually-used")
    got = faq_gen.propose_for_sections(_sections(), tenant_id=TENANT, mock=False)
    llm = [f for f in got.faqs if f.proposer == PROPOSER_LLM]
    assert llm and {f.model_version for f in llm} == {"gemma-actually-used"}
    assert {f.prompt_version for f in llm} == {faq_provenance.current_prompt_version()}


def test_without_a_reported_model_the_resolved_tier_model_is_recorded(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "openai_compat")
    monkeypatch.setenv("LLM_MODEL_LIGHT", "configured-default")
    _stub_gateway(monkeypatch, model="")
    got = faq_gen.propose_for_sections(_sections(), tenant_id=TENANT, mock=False)
    assert {f.model_version for f in got.faqs if f.proposer == PROPOSER_LLM} == {
        "configured-default"}


def test_a_prompt_edit_changes_the_prompt_version(monkeypatch):
    system, tool = faq_gen_prompts.prompt_for(faq_gen_prompts.VARIANT_A)
    before = faq_gen_prompts.prompt_version(system, tool)
    assert before.startswith("A-") and before == faq_gen_prompts.prompt_version(system, tool)
    assert faq_gen_prompts.prompt_version(system, tool, generation_mode="aspect") \
        .startswith("A+aspect-")
    b_system, b_tool = faq_gen_prompts.prompt_for(faq_gen_prompts.VARIANT_B)
    assert faq_gen_prompts.prompt_version(b_system, b_tool).startswith("B-")
    monkeypatch.setitem(faq_gen_prompts.VARIANTS, faq_gen_prompts.VARIANT_A,
                        (system + "\n6. Một quy tắc mới.", tool))
    edited = faq_gen_prompts.prompt_version(
        *faq_gen_prompts.prompt_for(faq_gen_prompts.VARIANT_A))
    assert edited.startswith("A-") and edited != before


@pytest.mark.parametrize("proposer", [PROPOSER_MOCK, PROPOSER_CURATED])
def test_a_non_model_proposer_names_itself_instead_of_a_guess(proposer):
    document_id = _doc(f"PV-8{proposer}")
    report = _publish(document_id, _p(Q_EFFECTIVE, EFFECTIVE, model="", prompt="",
                                      proposer=proposer))
    row = _row(report.published_faq_ids[0])
    assert (row["ai_model_version"], row["prompt_version"]) == (proposer, proposer)


def test_a_cache_promoted_candidate_is_stamped_and_numbered():
    document_id = _doc("PV-9")
    with kb_connection() as conn:
        faq_id = faq_promote.promote_cached_question(
            conn, TENANT, question="Quy định có hiệu lực từ ngày nào?",
            document_id=document_id, section_path="", section_ord=_ord(EFFECTIVE))
        conn.commit()
    assert faq_id is not None
    row = _row(faq_id)
    assert (row["origin_kind"], row["ai_model_version"], row["prompt_version"],
            row["source_kind"], row["display_seq"]) == (
        ORIGIN_AI, faq_promote.PROMOTE_SOURCE, faq_promote.PROMOTE_SOURCE, SOURCE_TEXT, 1)
