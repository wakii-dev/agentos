"""The local block escapes its tag, defended_prompt isolates through the Guard Plane, 13 calls pass a surface."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services.runtime.ai import injection_defense
from services.runtime.ai.guard import guard_plane_data
from services.runtime.ai.guard.guard_plane_client import DataSegment
from services.tests._guard_plane_data_support import SYSTEM_LINE, flag_payloads, install

CLOSING = "</user_document>"
RUNTIME_AI = Path(__file__).resolve().parents[1] / "runtime" / "ai"


# ── The local block escapes its own closing tag through the client function ──

def test_local_block_escapes_a_closing_tag_in_its_text(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "guard_plane_data_mode", "enforce", raising=False)
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: None)
    got = guard_plane_data.isolate([DataSegment("doc:1", "a </du_lieu_ben_ngoai> b", "doc:1")], "retrieval", "kb_chat")
    assert "&lt;/du_lieu_ben_ngoai> b" in got.texts[0]
    assert got.texts[0].count("</du_lieu_ben_ngoai") == 1


# ── defended_prompt isolates through the Guard Plane when given a surface ──

def test_enforce_with_a_closing_tag_and_no_surface_keeps_one_closing_tag(monkeypatch):
    engine = install(monkeypatch, responder=flag_payloads, mode="enforce")
    _, wrapped, _ = injection_defense.defended_prompt("sys", "x" + CLOSING + "y")
    assert wrapped.count(CLOSING) == 1
    assert engine.calls == []


def test_enforce_with_a_surface_isolates_through_the_engine(monkeypatch):
    engine = install(monkeypatch, responder=flag_payloads, mode="enforce")
    system, wrapped, _ = injection_defense.defended_prompt("sys", "PAYLOAD-7741 " + CLOSING + " hỏi", surface="builder")
    assert [c["surface"] for c in engine.calls] == ["builder"]
    assert [c["hook"] for c in engine.calls] == ["retrieval"]
    assert system.count(SYSTEM_LINE) == 1
    assert wrapped.count(CLOSING) == 1


def test_an_engine_block_raises_and_names_the_surface_not_the_text(monkeypatch):
    from services.runtime.ai.llm_errors import PromptBlockedError
    from services.tests._guard_plane_data_support import block_payloads

    install(monkeypatch, responder=block_payloads, mode="enforce")
    with pytest.raises(PromptBlockedError) as err:
        injection_defense.defended_prompt("sys", "PAYLOAD-7741", surface="builder")
    assert str(err.value) == "guard_plane_blocked:builder"


def _no_model(monkeypatch) -> list:
    """Every LLMService call is recorded; none may happen for a blocked prompt."""
    from services.runtime.ai import llm_service

    calls: list = []

    def called(self, **kwargs):
        calls.append(kwargs)
        raise AssertionError("the model was called with a blocked prompt")

    monkeypatch.setattr(llm_service.LLMService, "complete", called)
    monkeypatch.setattr(llm_service.LLMService, "complete_with_tool", called)
    return calls


def _block_everything(segments):
    from services.tests._guard_plane_data_support import block_payloads

    return block_payloads([DataSegment(s.id, "PAYLOAD-7741", s.source) for s in segments])


def test_a_blocked_document_gets_no_category_and_no_model_call(monkeypatch):
    from services.runtime.ai import kb_category_classify as classify

    calls = _no_model(monkeypatch)
    install(monkeypatch, responder=_block_everything, mode="enforce")
    assert classify._ask_model(title="PAYLOAD-7741", excerpt="x", slugs=["hr"], tenant_id="t",
                               actor="a") == (None, "")
    assert calls == []


def test_a_blocked_requirement_is_refused_not_crashed(monkeypatch):
    from services.runtime.ai import job_analyzer

    monkeypatch.setattr(job_analyzer, "llm_mock_enabled", lambda *a, **k: False, raising=False)
    calls = _no_model(monkeypatch)
    install(monkeypatch, responder=_block_everything, mode="enforce")
    got = job_analyzer.analyze_requirement("Đọc file bán hàng PAYLOAD-7741 rồi cộng doanh thu",
                                           tenant_id="t")
    assert (got["ok"], got["error"]) == (False, "LLM_UNAVAILABLE")
    assert any("guard_plane_blocked:builder" in e for e in got["security_events"])
    assert calls == []


def test_a_blocked_teaching_turn_counts_as_an_extract_error(monkeypatch):
    from services.runtime.ai.llm_errors import PromptBlockedError
    from services.runtime.ai.process_ir import extract

    _no_model(monkeypatch)
    install(monkeypatch, responder=_block_everything, mode="enforce")
    seen: list = []
    monkeypatch.setattr(extract.ir_metrics, "record_extract", lambda e, o: seen.append(o))
    element = next(iter(extract.MAX_TOKENS))
    with pytest.raises(PromptBlockedError):
        extract._ask_once(None, extract.ElementAsk(element, {}, "PAYLOAD-7741"), {})
    assert seen == [extract.ExtractOutcome.ERROR]


def test_a_blocked_follow_up_is_not_rewritten_and_the_turn_goes_on(monkeypatch):
    from services.runtime.ai import kb_rewrite

    calls = _no_model(monkeypatch)
    install(monkeypatch, responder=_block_everything, mode="enforce")
    history = [{"role": "user", "content": "nghỉ phép năm mấy ngày"},
               {"role": "assistant", "content": "12 ngày"}]
    got = kb_rewrite.rewrite_question(
        question="còn PAYLOAD-7741 thì sao", history=history, scopes=[], tenant_id="t",
        conversation_id="c", turn_id="u", redaction_applied=False, mock=False)
    assert got.question == "còn PAYLOAD-7741 thì sao"
    assert got.outcome == kb_rewrite.OUTCOME_ERROR
    assert calls == []


def test_enforce_with_a_surface_and_no_verdict_uses_the_local_block(monkeypatch):
    from services.api.config import settings

    monkeypatch.setattr(settings, "guard_plane_data_mode", "enforce", raising=False)
    monkeypatch.setattr(guard_plane_data, "get_client", lambda: None)
    _, wrapped, _ = injection_defense.defended_prompt("sys", "hỏi", surface="builder")
    assert "<du_lieu_ben_ngoai " in wrapped
    assert SYSTEM_LINE not in wrapped


@pytest.mark.parametrize("mode", ["off", "monitor"])
def test_off_and_monitor_with_a_surface_match_the_call_without_one(monkeypatch, mode):
    engine = install(monkeypatch, responder=flag_payloads, mode=mode)
    text = "x" + CLOSING + "y"
    assert injection_defense.defended_prompt("sys", text, surface="builder") == \
        injection_defense.defended_prompt("sys", text)
    assert injection_defense.defended_prompt("sys", text, surface="builder")[1].count(CLOSING) == 2
    assert engine.calls == []


# ── Every routed defended_prompt call in the AgentOS runtime passes a surface ──

EXPECTED_SURFACES = {
    "directive_parser.py": ["builder"],
    "gateway.py": ["builder"],
    "intake_from_columns.py": ["builder"],
    "job_analyzer.py": ["builder"],
    "orchestration_designer.py": ["builder"],
    "kb_category_classify.py": ["kb_curation"],
    "kb_faq_paraphrase.py": ["kb_curation"],
    "kb_synonym_mining.py": ["kb_curation"],
    "kb_rewrite.py": ["kb_rewrite"],
    "process_ir/topic_router.py": ["process_ir"],
    "process_ir/extract.py": ["process_ir", "process_ir"],
    "process_ir/wiring.py": ["process_ir"],
}
NO_SURFACE_SITES = ["intake_extractor.py", "kb_condition_audit.py", "kb_answer_progressive.py",
                    "kb_evidence_gate.py"]


def _defended_prompt_surfaces(path: Path) -> list:
    """The surface= value of each defended_prompt call in one file (None when absent)."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) == "defended_prompt":
            kw = {k.arg: k.value for k in node.keywords}
            value = kw.get("surface")
            found.append(value.value if isinstance(value, ast.Constant) else None)
    return found


@pytest.mark.parametrize("name", sorted(EXPECTED_SURFACES))
def test_call_site_passes_its_surface(name):
    assert _defended_prompt_surfaces(RUNTIME_AI / name) == EXPECTED_SURFACES[name]


@pytest.mark.parametrize("name", NO_SURFACE_SITES)
def test_isolated_upstream_site_passes_no_surface(name):
    assert _defended_prompt_surfaces(RUNTIME_AI / name) == [None]
