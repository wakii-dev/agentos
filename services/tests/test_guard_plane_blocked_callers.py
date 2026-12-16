"""A prompt the guard blocks costs its caller one unit of work, never a crash (#3291)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai.gateway import ToolCallOutcome
from services.runtime.ai.guard import guard_plane_data
from services.runtime.ai.llm_errors import LLMUnavailableError, PromptBlockedError
from services.runtime.knowledge import faq_gate, faq_gen, faq_revise
from services.runtime.knowledge.structure import split_sections
from services.tests._guard_plane_data_support import PAYLOAD, block_payloads, install

SPAN = "Nhân viên được nghỉ phép năm mười hai ngày làm việc."
DOC = f"""Điều 1. Nghỉ phép năm
{SPAN}
Điều 2. Nội dung khác
{PAYLOAD} là dòng bị chặn của văn bản này, không phải chính sách.
"""


@pytest.fixture
def settings(monkeypatch):
    from services.runtime import kb_settings_store

    values: dict[str, object] = {"kb.faq.generation_mode": "single"}
    real = kb_settings_store.effective
    monkeypatch.setattr(kb_settings_store, "effective",
                        lambda key, store=None: values[key] if key in values else real(key, store))
    return values


def _two_sections(monkeypatch, error):
    def call(_llm, **kw):
        if PAYLOAD in str(kw["payload"].get("text", kw["payload"])):
            raise error
        return ToolCallOutcome(data={"faqs": [
            {"question": "Được nghỉ phép năm mấy ngày?", "answer_spans": [SPAN]}], "facts": []})

    monkeypatch.setattr("services.runtime.ai.gateway.call_tool", call)
    sections = split_sections(DOC)
    good = next(s for s in sections if SPAN in s.text and PAYLOAD not in s.text)
    bad = next(s for s in sections if PAYLOAD in s.text and SPAN not in s.text)
    return good, bad


@pytest.mark.parametrize("mode", ["single", "aspect"])
def test_a_blocked_section_keeps_the_faqs_of_the_others(monkeypatch, settings, mode):
    settings["kb.faq.generation_mode"] = mode
    good, bad = _two_sections(monkeypatch, PromptBlockedError("guard_plane_blocked:builder"))
    out = faq_gen.propose_for_sections([good, bad], tenant_id="t", mock=False)
    assert [f.section_ord for f in out.faqs] == [good.ord]
    assert len(out.errors) == 1 and "PromptBlockedError" in out.errors[0]


@pytest.mark.parametrize("mode", ["single", "aspect"])
def test_a_model_outage_still_fails_the_run_so_the_activity_retries(monkeypatch, settings, mode):
    """Swallowed, an outage would end as a successful run with no FAQ."""
    settings["kb.faq.generation_mode"] = mode
    good, bad = _two_sections(monkeypatch, LLMUnavailableError("down"))
    with pytest.raises(LLMUnavailableError):
        faq_gen.propose_for_sections([good, bad], tenant_id="t", mock=False)


def test_one_refused_aspect_keeps_the_other_aspects(monkeypatch, settings):
    from services.runtime.knowledge.faq_gen_prompts import ASPECT_LIST_TOOL

    settings["kb.faq.generation_mode"] = "aspect"
    other = "Phép năm chưa dùng được chuyển sang quý một năm sau."
    section = next(s for s in split_sections(f"Điều 1. Nghỉ phép năm\n{SPAN}\n{other}\n")
                   if SPAN in s.text)

    def call(_llm, **kw):
        if kw["tool"]["name"] == ASPECT_LIST_TOOL["name"]:
            return ToolCallOutcome(data={"aspects": [
                {"kind": "dieu_kien", "label": "", "evidence_span": SPAN},
                {"kind": "muc_tien_so_lieu", "label": "", "evidence_span": other}]})
        if kw["payload"]["aspect"]["evidence_span"] == other:
            raise PromptBlockedError("guard_plane_blocked:builder")
        return ToolCallOutcome(data={"faqs": [
            {"question": "Được nghỉ phép năm mấy ngày?", "answer_spans": [SPAN]}], "facts": []})

    monkeypatch.setattr("services.runtime.ai.gateway.call_tool", call)
    out = faq_gen.propose_for_sections([section], tenant_id="t", mock=False)
    assert len(out.faqs) == 1 and not out.errors


def test_a_refused_revision_keeps_the_reject(monkeypatch):
    def refused(*args):
        raise PromptBlockedError("guard_plane_blocked:builder")

    monkeypatch.setattr(faq_revise, "_ask", refused)
    proposal = faq_gen.FaqProposal(section_ord=1, question="q", answer_spans=("x",),
                                   proposer=faq_gen.PROPOSER_LLM)
    outcome = SimpleNamespace(reason=faq_gate.REASON_ANSWER_NOT_VERBATIM, detail="")
    assert faq_revise.revise_proposal(proposal, outcome, SPAN, "t") is proposal


@pytest.fixture
def model_calls(monkeypatch):
    """Every model call is recorded: a blocked prompt makes none."""
    from services.runtime.ai import llm_service

    calls: list = []

    def called(self, **kwargs):
        calls.append(kwargs)
        raise LLMUnavailableError("no model in this test")

    monkeypatch.setattr(llm_service.LLMService, "complete", called)
    monkeypatch.setattr(llm_service.LLMService, "complete_with_tool", called)
    return calls


def _block_everything(segments):
    return block_payloads([guard_plane_data.DataSegment(s.id, PAYLOAD, s.source)
                           for s in segments])


def test_a_blocked_paraphrase_request_is_unavailable(monkeypatch, model_calls):
    from services.runtime.ai import kb_faq_paraphrase

    install(monkeypatch, responder=_block_everything, mode="enforce")
    with pytest.raises(kb_faq_paraphrase.ParaphraseUnavailable):
        kb_faq_paraphrase.suggest(question=f"Hỏi {PAYLOAD}", tenant_id="t")
    assert model_calls == []


def test_a_blocked_column_description_is_a_resolvable_error(monkeypatch, model_calls):
    from services.api import config
    from services.runtime.ai import intake_from_columns as columns

    monkeypatch.setattr(config, "llm_mock_enabled", lambda *a: False)
    monkeypatch.setattr(columns, "_feature_disabled", lambda tenant_id: None)
    monkeypatch.setattr(columns, "_validate_args", lambda *a: None)
    monkeypatch.setattr(columns, "_describe_grounded_text", lambda *a: PAYLOAD)
    install(monkeypatch, responder=_block_everything, mode="enforce")
    got = columns.describe_columns_from_example([], {}, tenant_id="t")
    assert (got["ok"], got["error"]) == (False, "LLM_UNAVAILABLE")
    assert model_calls == []
