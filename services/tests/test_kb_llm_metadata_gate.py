"""#2859 — every KB-chat model call passes the M1 dataset gate (``dataset_kind``).

On ci (``AGENTOS_AI_SYNTHETIC_ONLY`` on, the default) the table planner raised
``DatasetGateError`` on EVERY turn because ``wire_table_plan`` handed it no
``metadata``; the broad ``except`` turned that into a silent "no plan". The suite
never saw it: ``conftest`` switches the gate OFF and planner tests inject ``llm=``.

These tests switch the gate ON for themselves only (env + a stubbed tenant
override, no DB) and replace ``LLMService`` with a double that runs the REAL
:func:`dataset_gate.verify_synthetic_dataset` before answering — so a call site
that forgets ``dataset_kind`` fails here exactly as it fails on ci.

* ``TestPlannerUnderTheGate`` — red on the pre-#2859 wiring (no plan is set).
* ``TestPlannerFaultIsCounted`` — the degrade path is metered, not silent.
* ``TestEveryKbCallSitePassesTheGate`` — contract over the KB-turn call sites:
  rewrite, table planner, composer, condition audit, guard.

    pytest services/tests/test_kb_llm_metadata_gate.py --noconftest -q
"""
from __future__ import annotations

import types

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_table_detect as detect
from services.runtime.ai.dataset_gate import DatasetGateError, verify_synthetic_dataset
from services.runtime.ai.llm_service import LLMService


@pytest.fixture
def gate_on(monkeypatch):
    """M1 synthetic-only ON for this test only, as on ci (no tenant override row)."""
    from services.api import config_flags

    monkeypatch.setenv("AGENTOS_AI_SYNTHETIC_ONLY", "true")
    monkeypatch.setattr(config_flags, "_tenant_flag_override", lambda *a, **k: None)


@pytest.fixture
def gated_llm(monkeypatch, gate_on):
    """``LLMService`` double: the real dataset gate first, then a canned reply."""
    seen: list[dict] = []

    def _gate(kwargs):
        meta = kwargs.get("metadata")
        verify_synthetic_dataset(meta, tenant_id=(meta or {}).get("tenant_id") or None)
        seen.append({"feature": kwargs.get("feature"), "metadata": meta})

    def complete(self, **kwargs):  # noqa: ANN001 — bound to LLMService
        _gate(kwargs)
        return types.SimpleNamespace(text="xong", model="fake", raw_response=None,
                                     tool_calls=None)

    def complete_stream(self, **kwargs):  # noqa: ANN001 — bound to LLMService
        _gate(kwargs)
        raise _StreamReached

    monkeypatch.setattr(LLMService, "complete", complete)
    monkeypatch.setattr(LLMService, "complete_stream", complete_stream)
    return seen


class _StreamReached(Exception):
    """The composer got past the gate to its model stream (end of what we test)."""


def _patch_served(monkeypatch, rows):
    from services.runtime.knowledge import table_verify

    monkeypatch.setattr(table_verify, "served_rows", lambda *a, **k: list(rows))


def _turn(**over):
    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.gateway import capture_spec_policy

    base = dict(search_question="35 ngày nhóm 3 tổng bao nhiêu", conn=_Conn(),
                tenant_id="t1", turn_id="kbt_1", conversation_id="kbc_1",
                security_events=[], red=TurnRedaction(capture_spec_policy(), "t1"))
    base.update(over)
    # mirrors KbTurn.redacted_search_question (#2822): the turn's one redactor
    base.setdefault("redacted_search_question",
                    base["red"].redact_text(base["search_question"]))
    return types.SimpleNamespace(**base)


class _Conn:
    def commit(self) -> None:
        return None


def _assert_turn_meta(meta):
    assert meta["dataset_kind"] == "synthetic"
    assert meta["tenant_id"] == "t1"
    assert meta["turn_id"] == "kbt_1" and meta["conversation_id"] == "kbc_1"


# ══════════════════════════════════════════════════════════════════════════════


class TestPlannerUnderTheGate:

    def test_the_gate_double_really_refuses_missing_metadata(self, gated_llm):
        with pytest.raises(DatasetGateError):
            LLMService().complete(feature="x", system_prompt="", user_prompt="")

    def test_wire_table_plan_reaches_the_model_and_records_a_plan(
            self, monkeypatch, gated_llm):
        """RED pre-#2859: ``plan()`` got ``metadata=None`` ⇒ DatasetGateError ⇒ the
        degrade path returned ``None`` and no plan reached the composer."""
        from services.runtime.tools.builtin_tools import register_builtin_tools
        from services.runtime.tools.registry import ToolRegistry

        reg = ToolRegistry()  # the api pod registers these at boot (kb_calc etc.)
        register_builtin_tools(reg)
        monkeypatch.setattr(ToolRegistry, "get_instance", classmethod(lambda cls: reg))
        _patch_served(monkeypatch, [{"table_key": "tbl-326-p5-2"}])
        turn = _turn()
        plan = detect.wire_table_plan(turn, [{"document_id": 326}],
                                      scope_ids=[7], mock=False)
        assert plan is not None, "the planner call was refused (dataset gate)"
        assert getattr(turn, grounding.TURN_ATTR) is plan
        assert [s["feature"] for s in gated_llm] == ["kb_table_plan"]
        _assert_turn_meta(gated_llm[0]["metadata"])


class TestPlannerFaultIsCounted:

    def test_a_planner_fault_bumps_the_planner_error_reason(self, monkeypatch):
        from services.runtime.ai import kb_table_planner

        def _value():
            return REGISTRY.get_sample_value(
                "agentos_kb_tool_planner_total",
                {"reason": detect.REASON_PLANNER_ERROR}) or 0.0

        _patch_served(monkeypatch, [{"table_key": "tbl-1-p1-0"}])

        def _boom(*a, **k):
            raise DatasetGateError("gate")

        monkeypatch.setattr(kb_table_planner, "plan", _boom)
        before = _value()
        assert detect.wire_table_plan(_turn(), [], scope_ids=[1], mock=False) is None
        assert _value() == before + 1


class TestEveryKbCallSitePassesTheGate:
    """Contract: each model call a KB turn can make carries ``dataset_kind``."""

    def test_rewrite(self, monkeypatch, gated_llm):
        from services.runtime.ai import kb_rewrite as rw

        monkeypatch.setattr(rw.rwcache, "ttl", lambda: 0)
        history = [{"role": "user", "content": "Nghỉ phép hằng năm được bao nhiêu ngày?"},
                   {"role": "assistant", "content": "Nhân viên được nghỉ 12 ngày phép."}]
        out = rw.rewrite_question(
            question="vậy còn nghỉ phép hằng năm thì sao", history=history, scopes=[],
            tenant_id="t1", conversation_id="kbc_1", turn_id="kbt_1")
        assert out.outcome != rw.OUTCOME_ERROR, "the rewrite call was refused"
        assert [s["feature"] for s in gated_llm] == [rw.REWRITE_FEATURE]
        _assert_turn_meta(gated_llm[0]["metadata"])

    def test_composer(self, monkeypatch, gated_llm):
        from services.runtime.ai import kb_answer_progressive as progressive
        from services.runtime.ai import kb_answer_stages

        monkeypatch.setattr(kb_answer_stages, "model_history", lambda turn: [])
        resolution = types.SimpleNamespace(scope=types.SimpleNamespace(label="ICT"),
                                           options=())
        hits = [{"chunk_id": 1, "text": "Nghỉ phép 12 ngày mỗi năm."}]
        gen = progressive.stream_compose(_turn(), hits, resolution=resolution, mock=False)
        with pytest.raises(_StreamReached):
            for _ in gen:
                pass
        assert len(gated_llm) == 1
        _assert_turn_meta(gated_llm[0]["metadata"])

    def test_condition_audit(self, gated_llm):
        from services.runtime.ai import kb_condition_audit as audit

        audit._ask(_turn(), "Được nghỉ 12 ngày.",
                   [{"chunk_id": 1, "text": "Nghỉ phép 12 ngày mỗi năm."}])
        assert [s["feature"] for s in gated_llm] == [audit.FEATURE]
        _assert_turn_meta(gated_llm[0]["metadata"])

    def test_guard(self, monkeypatch, gated_llm):
        from services.runtime.ai.guard import engine

        monkeypatch.setattr(engine, "_llm_service", lambda: LLMService())
        engine._call_model("guard.input", "sys", "user", "t1")
        assert gated_llm[0]["metadata"]["dataset_kind"] == "synthetic"
        assert gated_llm[0]["metadata"]["tenant_id"] == "t1"
