"""kb-faq-admin-restore T-8 (R-2, R-5 code part, OQ-4): context + configurable variants
for the FAQ proposer.

Each test is red when its piece is reverted:

* R-2 — the derive payload carries the document title, the FULL heading chain (the
  heading lines as written, not the ``Khoản 1`` labels of ``section_path``) and the
  lead-in (last line of the preceding section ending in ``:``). Modelled on v3 doc 308
  (RCA §2.2): the clause ``"1. Đối với CBNV level 2:"`` must reach the model.
* the context is evidence for the QUESTION only: a span copied from the lead-in is
  refused by the gate (``answer_not_verbatim``) because spans are verified against
  ``section_text`` alone;
* ``kb.faq.context = False`` sends exactly the v2 payload (measurement matrix V0);
* prompt variants A (v2 ``a51e47ba``) and B (v2 ``6cf1bc79``) are selected by
  ``kb.faq.prompt_variant``; B is rules 1–4 only (no 2b, no 5);
* ``kb.faq.reasoning_effort`` travels as a PER-CALL ``extra_body`` through the gateway
  and ``kb.faq.max_tokens`` as the call's budget — the shared tier config is untouched
  and gateway-owned keys stay reserved (rules §4.2).

All synthetic text (no HR document content).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import gateway
from services.runtime.ai.gateway import ToolCallOutcome
from services.runtime.knowledge import faq_gate as gate
from services.runtime.knowledge import faq_gen, faq_gen_context, faq_gen_prompts
from services.runtime.knowledge.structure import Section, split_sections

TENANT = "fptshop"
TITLE = "Chính sách FPT Care"

#: PDF-shaped: inside an Điều, ``1. …`` opens a Khoản whose LABEL loses "level 2".
CLAUSE_DOC = """Điều 2. Đối tượng và điều kiện áp dụng
1. Đối với CBNV level 2:
- Có thâm niên làm việc tại công ty từ 5 năm trở lên.
2. Đối với CBNV level 4 trở lên:
- Có thâm niên làm việc tại công ty từ 3 năm trở lên.
"""

#: The heading becomes its OWN section (a sibling), so the next section only has a lead-in.
LEAD_IN_DOC = """# Chính sách FPT Care
## 1. Đối với CBNV level 2:
## Điều kiện thâm niên
Có thâm niên làm việc tại công ty từ 5 năm trở lên.
"""


def _sections(markdown: str) -> list[Section]:
    return split_sections(markdown)


class _Recorder:
    """Stand-in for ``gateway.call_tool``: records every argument, answers nothing."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def __call__(self, _llm, **kwargs):
        self.calls.append(kwargs)
        return ToolCallOutcome(data={"faqs": [], "facts": []})


@pytest.fixture()
def recorder(monkeypatch) -> _Recorder:
    rec = _Recorder()
    monkeypatch.setattr("services.runtime.ai.gateway.call_tool", rec)
    return rec


@pytest.fixture()
def settings(monkeypatch):
    """Pin the variant settings without a DB (the reader resolves through ``effective``)."""
    from services.runtime import kb_settings_store

    values: dict[str, object] = {}
    real = kb_settings_store.effective

    def fake(key, store=None):
        return values[key] if key in values else real(key, store)

    monkeypatch.setattr(kb_settings_store, "effective", fake)
    return values


# ── R-2: the context the proposer reads ───────────────────────────────────────


def test_heading_chain_keeps_the_clause_text_the_path_label_loses():
    sections = _sections(CLAUSE_DOC)
    level2 = next(s for s in sections if "5 năm" in s.text)
    assert level2.section_path == "Điều 2 › Khoản 1", "the label alone loses 'level 2'"
    ctx = faq_gen_context.build_context(sections, level2.ord, document_title=TITLE)
    assert ctx.heading_chain == ("Điều 2. Đối tượng và điều kiện áp dụng",
                                 "1. Đối với CBNV level 2:")
    assert ctx.document_title == TITLE


def test_lead_in_is_the_last_line_of_the_previous_section_when_it_ends_with_a_colon():
    sections = _sections(LEAD_IN_DOC)
    body = next(s for s in sections if "5 năm" in s.text)
    ctx = faq_gen_context.build_context(sections, body.ord)
    assert ctx.lead_in == "## 1. Đối với CBNV level 2:"
    first = faq_gen_context.build_context(sections, sections[0].ord)
    assert first.lead_in == "", "no preceding section, no lead-in"


def test_payload_of_the_pdf_subsection_carries_title_and_level_2(recorder, settings):
    settings["kb.faq.context"] = True
    sections = _sections(CLAUSE_DOC)
    faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=False,
                                 document_title=TITLE)
    level2 = next(c for c in recorder.calls if "5 năm" in c["payload"]["section_text"])
    payload = level2["payload"]
    assert payload["document_title"] == TITLE
    assert "1. Đối với CBNV level 2:" in payload["heading_chain"]
    assert payload["section_path"] == "Điều 2 › Khoản 1"
    assert level2["feature"] == faq_gen.FEATURE


def test_lead_in_reaches_the_payload(recorder, settings):
    settings["kb.faq.context"] = True
    faq_gen.propose_for_sections(_sections(LEAD_IN_DOC), tenant_id=TENANT, mock=False,
                                 document_title=TITLE)
    body = next(c for c in recorder.calls if "5 năm" in c["payload"]["section_text"])
    assert body["payload"]["lead_in"] == "## 1. Đối với CBNV level 2:"


def test_context_off_sends_exactly_the_v2_payload(recorder, settings):
    settings["kb.faq.context"] = False
    faq_gen.propose_for_sections(_sections(CLAUSE_DOC), tenant_id=TENANT, mock=False,
                                 document_title=TITLE)
    assert recorder.calls
    for call in recorder.calls:
        assert set(call["payload"]) == {"section_path", "section_text"}


def test_a_span_copied_from_the_lead_in_is_not_evidence():
    """Context grounds the question; it never becomes a verifiable answer span."""
    sections = _sections(LEAD_IN_DOC)
    body = next(s for s in sections if "5 năm" in s.text)
    ctx = faq_gen_context.build_context(sections, body.ord)
    refused = gate.verify_spans(body.text, [ctx.lead_in])
    assert not refused.ok and refused.reason == gate.REASON_ANSWER_NOT_VERBATIM
    assert gate.verify_spans(body.text, ["Có thâm niên làm việc tại công ty từ 5 năm"]).ok


# ── R-5: variants are data ────────────────────────────────────────────────────


def test_variant_a_is_the_default_and_the_historical_name():
    assert faq_gen._SYSTEM_PROMPT is faq_gen_prompts.SYSTEM_PROMPT_A
    assert faq_gen._PROPOSE_TOOL is faq_gen_prompts.PROPOSE_TOOL_A
    assert faq_gen_prompts.prompt_for("A") == (faq_gen_prompts.SYSTEM_PROMPT_A,
                                              faq_gen_prompts.PROPOSE_TOOL_A)


def test_variant_b_is_the_sonnet_era_contract_rules_1_to_4_only():
    b = faq_gen_prompts.SYSTEM_PROMPT_B
    for rule in ("1. Every string", "2. `question`", "3. A fact's", "4. Propose nothing"):
        assert rule in b
    assert "2b." not in b and "5. COVERAGE" not in b
    assert "2b." in faq_gen_prompts.SYSTEM_PROMPT_A
    assert "5. COVERAGE" in faq_gen_prompts.SYSTEM_PROMPT_A
    paraphrases_b = (faq_gen_prompts.PROPOSE_TOOL_B["input_schema"]["properties"]["faqs"]
                     ["items"]["properties"]["paraphrases"])
    assert paraphrases_b == {"type": "array", "items": {"type": "string"}}
    assert faq_gen_prompts.PROPOSE_TOOL_B["name"] == faq_gen_prompts.PROPOSE_TOOL_A["name"]


def test_the_setting_variants_match_the_prompt_table():
    from services.runtime.kb_settings_store import FAQ_PROMPT_VARIANTS

    assert tuple(sorted(faq_gen_prompts.VARIANTS)) == FAQ_PROMPT_VARIANTS


def test_variant_b_and_thinking_are_sent_per_call(recorder, settings):
    settings.update({"kb.faq.prompt_variant": "B", "kb.faq.reasoning_effort": "low",
                     "kb.faq.max_tokens": 8192, "kb.faq.context": True})
    faq_gen.propose_for_sections(_sections(CLAUSE_DOC), tenant_id=TENANT, mock=False)
    call = recorder.calls[0]
    assert call["system_prompt"] == faq_gen_prompts.SYSTEM_PROMPT_B
    assert call["tool"] is faq_gen_prompts.PROPOSE_TOOL_B
    assert call["extra_body"] == {"reasoning_effort": "low"}
    assert call["max_tokens"] == 8192


def test_defaults_are_variant_a_thinking_off_4096(recorder, settings):
    faq_gen.propose_for_sections(_sections(CLAUSE_DOC), tenant_id=TENANT, mock=False)
    call = recorder.calls[0]
    assert call["system_prompt"] == faq_gen_prompts.SYSTEM_PROMPT_A
    assert call["extra_body"] == {"reasoning_effort": "none"}
    assert call["max_tokens"] == 4096


# ── OQ-4: the gateway override is per call, reserved keys stay reserved ───────


def test_per_call_extra_body_merges_over_the_tier_and_leaves_it_untouched(monkeypatch):
    from services.runtime.ai import llm_openai_compat
    from services.runtime.ai.llm_service import LLMService

    seen: list[dict] = []

    def fake_invoke(**kwargs):
        seen.append(dict(kwargs.get("extra_body") or {}))
        return "", {}, {}

    monkeypatch.setattr(llm_openai_compat, "invoke_openai_compat", fake_invoke)
    tier = {"base_url": "http://h100.test/v1", "model": "gemma",
            "extra_body": {"reasoning_effort": "none", "top_k": 20}}
    base = LLMService(api_key="unused")
    wrapped = gateway.with_extra_body(base, {"reasoning_effort": "low"})
    kw = dict(system_prompt="s", user_prompt="u", history=None, max_tokens=10, tools=None,
              tool_choice=None, temperature=None)
    wrapped._invoke_openai_compat(tier_cfg=tier, **kw)
    base._invoke_openai_compat(tier_cfg=tier, **kw)
    assert seen == [{"reasoning_effort": "low", "top_k": 20},
                    {"reasoning_effort": "none", "top_k": 20}]
    assert tier["extra_body"] == {"reasoning_effort": "none", "top_k": 20}, "tier mutated"
    assert isinstance(wrapped, LLMService) and type(base) is LLMService


@pytest.mark.parametrize("key", ["max_tokens", "model", "tools", "response_format"])
def test_per_call_extra_body_refuses_gateway_owned_keys(key):
    from services.runtime.ai.llm_service import LLMService

    with pytest.raises(ValueError, match="gateway-owned"):
        gateway.with_extra_body(LLMService(api_key="unused"), {key: 1})


def test_call_tool_passes_max_tokens_and_keeps_the_default_when_unset():
    class _Llm:
        def __init__(self):
            self.kwargs: list[dict] = []

        def complete_with_tool(self, **kwargs):
            self.kwargs.append(kwargs)

            class _R:
                tool_input = {"faqs": []}
                model, usage, latency_ms, cost_usd, provider = "m", {}, 1.0, 0.0, "openai_compat"
            return _R()

    llm = _Llm()
    policy = gateway.capture_spec_policy()
    gateway.call_tool(llm, feature="kb_derive", system_prompt="s", payload={"a": 1},
                      tool={"name": "t"}, policy=policy, tenant_id=TENANT, max_tokens=8192)
    gateway.call_tool(llm, feature="kb_derive", system_prompt="s", payload={"a": 1},
                      tool={"name": "t"}, policy=policy, tenant_id=TENANT)
    assert llm.kwargs[0]["max_tokens"] == 8192
    assert "max_tokens" not in llm.kwargs[1], "None keeps LLMService's own default"


# ── R-7 + OQ-4 end to end: the cap actually sent is the cap counted ───────────


def test_cap_and_thinking_reach_the_endpoint_and_a_cap_hit_is_counted(monkeypatch, settings):
    """Through the REAL gateway + LLMService: ``kb.faq.max_tokens`` / ``reasoning_effort``
    are what the openai_compat request carries, and a call whose output reached that cap
    increments ``agentos_kb_derive_max_tokens_hit_total{feature="kb_derive"}``."""
    from services.runtime.ai import llm_openai_compat, llm_service
    from services.runtime.knowledge import metrics_extra

    settings.update({"kb.faq.max_tokens": 6000, "kb.faq.reasoning_effort": "low"})
    tier = {"provider": "openai_compat", "base_url": "http://h100.test/v1", "model": "gemma",
            "api_key": "", "image_mode": "auto", "extra_body": {"reasoning_effort": "none"}}
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda *a, **k: ("light", tier))
    monkeypatch.setattr(llm_service.LLMService, "_audit", lambda self, **kw: None)
    sent: list[dict] = []

    def fake_invoke(**kwargs):
        sent.append(kwargs)
        return "", {"input_tokens": 10, "output_tokens": kwargs["max_tokens"]}, {
            "tool_input": {"faqs": [], "facts": []}}

    monkeypatch.setattr(llm_openai_compat, "invoke_openai_compat", fake_invoke)
    counter = metrics_extra.DERIVE_MAX_TOKENS_HIT.labels(feature=faq_gen.FEATURE)
    before = counter._value.get()
    sections = [s for s in _sections(CLAUSE_DOC) if "5 năm" in s.text]
    faq_gen.propose_for_sections(sections, tenant_id=TENANT, mock=False)
    assert [(c["max_tokens"], c["extra_body"]) for c in sent] == [
        (6000, {"reasoning_effort": "low"})]
    assert counter._value.get() == before + 1
    assert tier["extra_body"] == {"reasoning_effort": "none"}, "shared tier untouched"
