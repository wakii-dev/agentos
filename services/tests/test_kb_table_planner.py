"""T-14 of ``docs/specs/kb-harness-wave-3.html`` — the BOUNDED tool planner (R-6).

The stub LLM replays the shape GATE 0 measured on the real CI endpoint
(``docs/_handoff/kb-harness-wave-3-stage-3-toolcall-smoke.md``): one ``tool_calls``
entry per assistant turn, openai_compat ``raw_response`` layout, and the
``tbl_describe → tbl_lookup → tbl_rate_total → prose`` sequence that endpoint
actually produced. So these tests exercise the planner against *observed* provider
behaviour rather than an imagined one.

Red-when-reverted map:

* ``TestBoundedLoop`` — the ≤4 budget and the loop that feeds results back. Remove the
  bound and a model can call tools forever; remove the feedback and the chain stops at
  the first tool (measured: that is exactly what the wrong history shape did).
* ``TestNumbersComeFromTools`` — the model's prose is DISCARDED and every number in
  the plan carries a citation. Let the planner return model text and R-8 loses its
  ground truth.
* ``TestSchemaRepair`` — an off-schema call is corrected ONCE, then abstains. Measured
  case: probe D produced ``tbl_lookup`` with empty arguments.
* ``TestAskBack`` — ``ambiguous=true`` stops the plan with candidates instead of
  guessing (degrade-to-resolvable).
* ``TestEmptyTurn`` — an empty assistant turn reuses ``recover_tool_input`` VERBATIM
  (and its existing fallback metric), then abstains.
* ``TestPromptAndSchemas`` — the model is shown the REGISTERED schemas, so prompt and
  gate cannot drift.
"""
from __future__ import annotations

import json
from typing import Any

import pytest

from services.runtime.ai import kb_table_planner as planner
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.tools import kb_table_tools as kt
from services.runtime.tools.builtin_tools import register_builtin_tools
from services.runtime.tools.registry import ToolRegistry
from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

TABLE = "tbl_t14_plan"


# ── stubs ────────────────────────────────────────────────────────────────────


class _Resp:
    """An ``LLMResponse``-shaped stub carrying the openai_compat raw layout."""

    def __init__(self, *, tool: str | None = None, arguments: Any = None,
                 text: str = "", call_id: str = "call_1"):
        calls = []
        if tool is not None:
            raw_args = (arguments if isinstance(arguments, str)
                        else json.dumps(arguments or {}, ensure_ascii=False))
            calls = [{"id": call_id, "type": "function",
                      "function": {"name": tool, "arguments": raw_args}}]
        message: dict[str, Any] = {"role": "assistant", "content": text or None}
        if calls:
            message["tool_calls"] = calls
        self.text = text
        self.provider = "openai_compat"
        self.raw_response = {"raw": {"choices": [{"message": message}]},
                             "tool_input": None}


class _StubLLM:
    """Replays a queue of turns and records what the planner sent."""

    def __init__(self, turns: list[_Resp]):
        self._turns = list(turns)
        self.calls: list[dict[str, Any]] = []

    def complete(self, **kwargs: Any) -> _Resp:
        self.calls.append(kwargs)
        if not self._turns:
            return _Resp(text="(hết lượt)")
        return self._turns.pop(0)


def _fake_tools(monkeypatch, results: dict[str, Any]) -> list[str]:
    """Replace the four handlers with deterministic stand-ins. Returns the call log.

    The planner's job is orchestration; the handlers are tested for real in
    ``test_kb_table_tools.py`` (including against PG), so here they are pinned so a
    failure can only mean the planner misbehaved.
    """
    log: list[str] = []

    def _make(name: str):
        def _handler(**kwargs: Any) -> Any:
            log.append(name)
            payload = results[name]
            if isinstance(payload, Exception):
                raise payload
            return payload
        return _handler

    monkeypatch.setattr(planner.tools, "HANDLERS",
                        {name: _make(name) for name in results}, raising=True)
    monkeypatch.setattr(planner.tools, "validate_result", lambda *a, **k: None)
    return log


DESCRIBE_OUT = {"title": "Bảng định mức", "measure": "rate", "unit": "VNĐ/ngày",
                "axes": [{"key": "cap", "values": ["Cấp 4"]},
                         {"key": "nhom", "values": ["Nhóm 1", "Nhóm 3"]}],
                "row_count": 2, "truncated": False}
LOOKUP_OUT = {"found": True, "value_text": "150.000", "value_num": 150000.0,
              "unit": "VNĐ/ngày", "ambiguous": False, "candidates": [],
              "citation": {"table_key": TABLE, "evidence_span": "Cấp 4 Nhóm 3 150.000",
                           "row_id": 7}, "truncated": False}
AMBIGUOUS_OUT = {"found": False, "value_text": None, "value_num": None,
                 "unit": "VNĐ/ngày", "ambiguous": True,
                 "candidates": ["cap=Cấp 4 · nhom=Nhóm 1 ⇒ 200.000",
                                "cap=Cấp 4 · nhom=Nhóm 3 ⇒ 150.000"],
                 "citation": None, "truncated": False}
RATE_OUT = {"total": 5250000.0, "formula": "150000 × 35 = 5250000", "capped": False}
SPAN_OUT = {"days": 35, "bucket": "Từ 31 ngày trở lên", "explain": "… = 35 ngày"}

ALL_RESULTS = {"tbl_describe": DESCRIBE_OUT, "tbl_lookup": LOOKUP_OUT,
               "tbl_date_span": SPAN_OUT, "tbl_rate_total": RATE_OUT}

#: The sequence the real endpoint produced for a "rate × days" question.
MEASURED_SEQUENCE = [
    _Resp(tool="tbl_describe", arguments={"table_key": TABLE}, call_id="c1"),
    _Resp(tool="tbl_lookup", call_id="c2",
          arguments={"table_key": TABLE, "keys": {"cap": "Cấp 4", "nhom": "Nhóm 3"}}),
    _Resp(tool="tbl_rate_total", arguments={"rate": 150000, "quantity": 35}, call_id="c3"),
    _Resp(text="Phụ cấp mỗi ngày là 150.000 VNĐ, tổng cộng 5.250.000 VNĐ."),
]


@pytest.fixture()
def registry() -> ToolRegistry:
    reg = ToolRegistry()
    register_builtin_tools(reg)
    return reg


# ── the loop ─────────────────────────────────────────────────────────────────


class TestBoundedLoop:
    """≤4 executions, ≤1 retry, results fed back — the shape GATE 0 measured."""

    def test_the_measured_sequence_runs_end_to_end(self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM(list(MEASURED_SEQUENCE))
        out = planner.plan("Cấp 4 Nhóm 3, 35 ngày thì tổng bao nhiêu?", conn=object(),
                           tenant_id="fptshop", table_hint=TABLE, llm=llm,
                           registry=registry)
        assert log == ["tbl_describe", "tbl_lookup", "tbl_rate_total"]
        assert out.reason == planner.REASON_DONE
        assert [r.tool for r in out.results] == log
        assert out.ok is True

    def test_each_tool_result_is_fed_back_in_the_tool_message_shape(
            self, monkeypatch, registry):
        """The shape the endpoint was measured to accept: an assistant turn carrying
        ``tool_calls`` followed by a ``role:'tool'`` message with the SAME id."""
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM(list(MEASURED_SEQUENCE))
        planner.plan("q", conn=object(), tenant_id="t", table_hint=TABLE, llm=llm,
                     registry=registry)
        history = llm.calls[-1]["history"]
        assert history[0]["role"] == "user", "question FIRST (measured: the other order stops early)"
        roles = [m["role"] for m in history]
        assert roles == ["user", "assistant", "tool", "assistant", "tool",
                         "assistant", "tool"]
        assert history[2]["tool_call_id"] == "c1"
        assert json.loads(history[2]["content"])["unit"] == "VNĐ/ngày"

    def test_a_model_that_never_stops_is_cut_at_four_calls(self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(tool="tbl_date_span", call_id=f"c{i}",
                              arguments={"from_date": "2025-09-01", "to_date": "2025-09-02"})
                        for i in range(10)])
        out = planner.plan("q", llm=llm, registry=registry)
        assert len(log) == planner.MAX_TOOL_CALLS == 4
        assert out.reason == planner.REASON_BUDGET
        assert len(out.results) == 4

    def test_the_turn_budget_is_derived_from_the_call_budget(self):
        assert planner.MAX_TURNS == planner.MAX_TOOL_CALLS + planner.MAX_RETRIES + 1

    def test_the_call_is_tier_standard_temperature_zero_auto_choice(
            self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(text="done")])
        planner.plan("q", llm=llm, registry=registry)
        sent = llm.calls[0]
        assert sent["model_tier"] == "standard"
        assert sent["temperature"] == 0
        assert sent["tool_choice"] == {"type": "auto"}
        assert sent["feature"] == planner.FEATURE
        assert len(sent["tools"]) == 5, "four table tools + kb_calc (#2835)"

    def test_identity_is_passed_by_us_and_only_to_the_db_tools(
            self, monkeypatch, registry):
        seen: dict[str, dict] = {}

        def _make(name: str):
            def _handler(**kwargs: Any):
                seen[name] = kwargs
                return ALL_RESULTS[name]
            return _handler

        monkeypatch.setattr(planner.tools, "HANDLERS",
                            {n: _make(n) for n in ALL_RESULTS}, raising=True)
        monkeypatch.setattr(planner.tools, "validate_result", lambda *a, **k: None)
        conn = object()
        llm = _StubLLM([
            _Resp(tool="tbl_describe", arguments={"table_key": TABLE}),
            _Resp(tool="tbl_rate_total", arguments={"rate": 1, "quantity": 2}),
            _Resp(text="xong")])
        planner.plan("q", conn=conn, tenant_id="fptshop", scope_ids=[3], llm=llm,
                     registry=registry)
        assert seen["tbl_describe"]["conn"] is conn
        assert seen["tbl_describe"]["tenant_id"] == "fptshop"
        assert seen["tbl_describe"]["scope_ids"] == [3]
        assert "conn" not in seen["tbl_rate_total"], "a DB-free tool gets no handle"


class TestNumbersComeFromTools:
    """R-6/R-8: the model never returns a number; the plan's numbers are grounded."""

    def test_the_models_prose_is_discarded(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM(list(MEASURED_SEQUENCE))
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        assert "5.250.000" not in out.message
        assert out.message == "", "the planner returns results, not the model's words"

    def test_every_number_carries_where_it_came_from(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM(list(MEASURED_SEQUENCE))
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        numbers = {(n["tool"], n["field"]): n for n in out.numbers()}
        assert numbers[("tbl_lookup", "value_num")]["value"] == 150000.0
        assert numbers[("tbl_lookup", "value_num")]["citation"]["row_id"] == 7
        assert numbers[("tbl_rate_total", "total")]["value"] == 5250000.0

    def test_a_total_can_only_follow_a_lookup_in_the_plan(self, monkeypatch, registry):
        """The planner does not invent a rate for ``tbl_rate_total``: the number in its
        arguments is the one the previous lookup returned."""
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM(list(MEASURED_SEQUENCE))
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        lookup = next(r for r in out.results if r.tool == "tbl_lookup")
        total = next(r for r in out.results if r.tool == "tbl_rate_total")
        assert total.arguments["rate"] == lookup.result["value_num"]

    def test_a_plan_with_no_results_is_not_ok(self, registry):
        out = planner.plan("q", llm=_StubLLM([_Resp(text="không rõ")]), registry=registry)
        assert (out.reason, out.ok) == (planner.REASON_DONE, False)


class TestSchemaRepair:
    """"sai schema ⇒ sửa 1 lần rồi abstain" — measured case: empty ``arguments``."""

    def test_an_empty_argument_object_is_sent_back_once_then_succeeds(
            self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([
            _Resp(tool="tbl_lookup", arguments={}, call_id="bad"),          # probe D
            _Resp(tool="tbl_lookup", call_id="good",
                  arguments={"table_key": TABLE, "keys": {"cap": "Cấp 4"}}),
            _Resp(text="xong")])
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        assert log == ["tbl_lookup"], "the invalid call never reached a handler"
        assert out.reason == planner.REASON_DONE
        repair = llm.calls[1]["history"][-1]
        assert repair["role"] == "tool"
        assert "sai schema" in json.loads(repair["content"])["error"]

    def test_a_second_invalid_call_abstains_instead_of_guessing(
            self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(tool="tbl_lookup", arguments={}, call_id=f"b{i}")
                        for i in range(4)])
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        assert log == []
        assert out.reason == planner.REASON_ABSTAIN_SCHEMA
        assert out.results == ()

    def test_a_repair_turn_does_not_consume_the_tool_budget(self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([
            _Resp(tool="tbl_date_span", arguments={}, call_id="bad"),
            *[_Resp(tool="tbl_date_span", call_id=f"ok{i}",
                    arguments={"from_date": "2025-09-01", "to_date": "2025-09-02"})
              for i in range(4)]])
        out = planner.plan("q", llm=llm, registry=registry)
        assert len(log) == 4, "the repair cost a turn, not a call"
        assert out.reason == planner.REASON_BUDGET

    def test_an_unknown_tool_name_is_refused(self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(tool="tbl_invent", arguments={"x": 1}, call_id="x"),
                        _Resp(tool="tbl_invent", arguments={"x": 1}, call_id="y")])
        out = planner.plan("q", llm=llm, registry=registry)
        assert log == [] and out.reason == planner.REASON_ABSTAIN_SCHEMA

    def test_non_json_arguments_are_refused(self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(tool="tbl_lookup", arguments="not json", call_id="x"),
                        _Resp(tool="tbl_lookup", arguments="still not json", call_id="y")])
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        assert log == [] and out.reason == planner.REASON_ABSTAIN_SCHEMA

    def test_a_handler_refusal_is_handed_back_once_then_abstains(
            self, monkeypatch, registry):
        _fake_tools(monkeypatch, {**ALL_RESULTS,
                                  "tbl_rate_total": ValueError("rate phải lấy từ tbl_lookup")})
        llm = _StubLLM([_Resp(tool="tbl_rate_total", arguments={"rate": 0, "quantity": 1},
                              call_id=f"c{i}") for i in range(4)])
        out = planner.plan("q", llm=llm, registry=registry)
        assert out.reason == planner.REASON_ABSTAIN_SCHEMA
        assert "tbl_lookup" in out.message


class TestAskBack:
    """``ambiguous=true`` ⇒ ask the user, never pick a row (degrade-to-resolvable)."""

    def test_an_ambiguous_lookup_ends_the_plan_with_candidates(
            self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, {**ALL_RESULTS, "tbl_lookup": AMBIGUOUS_OUT})
        llm = _StubLLM([
            _Resp(tool="tbl_lookup", call_id="c1",
                  arguments={"table_key": TABLE, "keys": {"cap": "Cấp 4"}}),
            _Resp(tool="tbl_rate_total", arguments={"rate": 150000, "quantity": 35},
                  call_id="c2")])
        out = planner.plan("q", conn=object(), tenant_id="t", llm=llm, registry=registry)
        assert out.reason == planner.REASON_ASK_BACK
        assert out.needs_ask_back is True
        assert len(out.candidates) == 2 and "Nhóm 1" in out.candidates[0]
        assert log == ["tbl_lookup"], "the plan stopped BEFORE computing a total"
        assert out.numbers() == (), "an ambiguous plan grounds no number"


class TestEmptyTurn:
    """An empty assistant turn reuses ``recover_tool_input`` verbatim, then abstains."""

    def test_a_recovered_object_is_mapped_to_the_one_schema_that_accepts_it(
            self, monkeypatch, registry):
        log = _fake_tools(monkeypatch, ALL_RESULTS)
        monkeypatch.setattr(
            "services.runtime.ai.llm_structured_fallback.recover_tool_input",
            lambda *a, **k: {"from_date": "2025-09-01", "to_date": "2025-10-05"})
        llm = _StubLLM([_Resp(), _Resp(text="xong")])
        out = planner.plan("q", llm=llm, registry=registry)
        assert log == ["tbl_date_span"], "disjoint required-sets identify the tool"
        assert out.reason == planner.REASON_DONE

    def test_an_unrecoverable_empty_turn_abstains(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        monkeypatch.setattr(
            "services.runtime.ai.llm_structured_fallback.recover_tool_input",
            lambda *a, **k: None)
        out = planner.plan("q", llm=_StubLLM([_Resp()]), registry=registry)
        assert out.reason == planner.REASON_ABSTAIN_EMPTY

    def test_an_object_matching_no_schema_abstains(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        monkeypatch.setattr(
            "services.runtime.ai.llm_structured_fallback.recover_tool_input",
            lambda *a, **k: {"something": "else"})
        out = planner.plan("q", llm=_StubLLM([_Resp()]), registry=registry)
        assert out.reason == planner.REASON_ABSTAIN_EMPTY


class TestPromptAndSchemas:
    """The model sees the REGISTERED descriptors — prompt and gate cannot drift."""

    def test_the_schemas_handed_to_the_model_are_the_registry_ones(self, registry):
        schemas = {s["name"]: s for s in planner.tool_schemas(registry)}
        assert set(schemas) == set(kt.TOOL_NAMES)
        for name, sent in schemas.items():
            assert sent["input_schema"] is registry.lookup(name).input_schema

    def test_an_unregistered_tool_fails_loud(self):
        with pytest.raises(KeyError, match="register_builtin_tools"):
            planner.tool_schemas(ToolRegistry())

    def test_the_system_prompt_forbids_the_model_returning_a_number(self):
        assert "KHÔNG BAO GIỜ tự trả một con số" in planner.SYSTEM_PROMPT
        assert "tbl_rate_total KHÔNG tự tra" in planner.SYSTEM_PROMPT

    def test_the_table_hint_is_passed_as_a_key_not_a_title(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        llm = _StubLLM([_Resp(text="xong")])
        planner.plan("q", table_hint=TABLE, llm=llm, registry=registry)
        assert f"table_key='{TABLE}'" in llm.calls[0]["user_prompt"]


class TestMetrics:
    """``agentos_kb_tool_planner_total`` records why each plan ended."""

    def _value(self, reason: str) -> float:
        return kt.KB_TOOL_PLANNER.labels(reason=reason)._value.get()

    def test_a_terminal_reason_is_counted(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        before = self._value(planner.REASON_DONE)
        planner.plan("q", llm=_StubLLM([_Resp(text="xong")]), registry=registry)
        assert self._value(planner.REASON_DONE) == before + 1

    def test_an_abstain_is_counted_separately(self, monkeypatch, registry):
        _fake_tools(monkeypatch, ALL_RESULTS)
        monkeypatch.setattr(
            "services.runtime.ai.llm_structured_fallback.recover_tool_input",
            lambda *a, **k: None)
        before = self._value(planner.REASON_ABSTAIN_EMPTY)
        planner.plan("q", llm=_StubLLM([_Resp()]), registry=registry)
        assert self._value(planner.REASON_ABSTAIN_EMPTY) == before + 1


# ── #2835: kb_calc operands are CHOSEN by op_id, filled by code ──────────────

_RULE = "Nhân viên được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày cho mỗi 5 năm."
_MENU = [
    {"op_id": "q1", "value": 7, "source": "question", "chunk_id": None,
     "span": "làm 7 năm", "shown": "làm 7 năm"},
    {"op_id": "p1", "value": 12, "source": "passage", "chunk_id": 9,
     "span": "nghỉ 12 ngày phép", "shown": "nghỉ 12 ngày phép"},
    {"op_id": "p2", "value": 5, "source": "passage", "chunk_id": 9,
     "span": "mỗi 5 năm", "shown": "mỗi 5 năm"},
    {"op_id": "p3", "value": 1, "source": "passage", "chunk_id": 9,
     "span": "thêm một ngày", "shown": "thêm một ngày"},
]
_STEP = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
    {"op": "floor", "args": [{"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]},
    {"ref": "p3"}]}]}


def _calc_plan(turns, registry):
    return planner.plan("Tôi làm 7 năm được mấy ngày phép?", llm=_StubLLM(turns),
                        registry=registry, operands=_MENU, evidence={9: _RULE},
                        asked="Tôi làm 7 năm được mấy ngày phép?")


@pytest.mark.usefixtures("calc_display_on")   # #2871: default OFF; these read behind it
class TestKbCalcOperands:
    """RED when op_id resolution / plan-time verdict is reverted. The REAL kb_calc
    handler runs; only the result-schema check reads the process registry, which
    these tests do not populate (same stub as ``_fake_tools``)."""

    @pytest.fixture(autouse=True)
    def _no_singleton_result_check(self, monkeypatch):
        monkeypatch.setattr(planner.tools, "validate_result", lambda *a, **k: None)

    def test_the_menu_reaches_the_model_and_the_total_grounds(self, registry):
        llm = _StubLLM([_Resp(tool="kb_calc", arguments={"expr": _STEP}), _Resp(text="xong")])
        out = planner.plan("Tôi làm 7 năm được mấy ngày phép?", llm=llm, registry=registry,
                           operands=_MENU, evidence={9: _RULE},
                           asked="Tôi làm 7 năm được mấy ngày phép?")
        assert "<toan_hang>" in llm.calls[0]["user_prompt"]
        assert "p3 = 1" in llm.calls[0]["user_prompt"]
        assert out.ok and out.results[0].result["total"] == 13 and out.calc_attempted
        assert grounding.from_plan(out)[0].calc_reject == ""

    def test_operands_the_model_writes_are_replaced_by_the_menu(self, registry):
        forged = {"p1": {"value": 99, "source": "passage", "chunk_id": 9, "span": "99"}}
        out = _calc_plan([_Resp(tool="kb_calc", arguments={"expr": _STEP, "operands": forged}),
                          _Resp(text="xong")], registry)
        assert out.results[0].arguments["operands"]["p1"]["value"] == 12
        assert out.results[0].result["total"] == 13

    def test_an_unknown_op_id_is_repaired_once_then_abstains(self, registry):
        bad = {"op": "+", "args": [{"ref": "p1"}, {"ref": "zz"}]}
        out = _calc_plan([_Resp(tool="kb_calc", arguments={"expr": bad}),
                          _Resp(tool="kb_calc", arguments={"expr": bad})], registry)
        assert out.reason == planner.REASON_ABSTAIN_SCHEMA
        assert "zz" in out.message and out.results == ()

    def test_a_lookup_value_joins_the_menu_for_a_later_calc(self, monkeypatch, registry):
        monkeypatch.setattr(planner.tools, "HANDLERS",
                            {**kt.HANDLERS, "tbl_lookup": lambda **_k: dict(LOOKUP_OUT)})
        expr = {"op": "*", "args": [{"ref": "t1"}, {"ref": "q1"}]}
        llm = _StubLLM([
            _Resp(tool="tbl_lookup", call_id="c1",
                  arguments={"table_key": TABLE, "keys": {"cap": "Cấp 4"}}),
            _Resp(tool="kb_calc", arguments={"expr": expr}, call_id="c2"),
            _Resp(text="xong")])
        menu = [{"op_id": "q1", "value": 3, "source": "question", "chunk_id": None,
                 "span": "3 ngày", "shown": "3 ngày"}]
        out = planner.plan("đi 3 ngày thì tổng bao nhiêu", llm=llm, registry=registry,
                           operands=menu, asked="đi 3 ngày thì tổng bao nhiêu")
        assert [r.tool for r in out.results] == ["tbl_lookup", "kb_calc"]
        assert out.results[1].result["total"] == 450000
        fed = json.loads(llm.calls[1]["history"][-1]["content"])
        assert fed["op_id"] == "t1", "the lookup result names its op_id"
        assert grounding.from_plan(out)[-1].calc_reject == ""

    def test_a_doubted_formula_spends_no_repair_turn_and_is_kept_unproven(self, registry):
        """#2871: ``12 + 1 × 7`` cannot be fully checked. No hint goes back (a hint
        written from a doubt steered the model into ``12 × ⌊7 ÷ 12⌋ = 0``); the run
        stays in the plan so the answer path can record the doubt — its verdict is
        a reject, so it is never shown. RED when a doubt is repaired again."""
        doubted = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
            {"ref": "p3"}, {"ref": "q1"}]}]}
        llm = _StubLLM([_Resp(tool="kb_calc", arguments={"expr": doubted}), _Resp(text="xong")])
        out = planner.plan("Tôi làm 7 năm được mấy ngày phép?", llm=llm, registry=registry,
                           operands=_MENU, evidence={9: _RULE},
                           asked="Tôi làm 7 năm được mấy ngày phép?")
        fed = json.loads(llm.calls[1]["history"][-1]["content"])
        assert "error" not in fed and fed["total"] == 19
        assert out.calc_attempted and [r.result["total"] for r in out.results] == [19]
        assert grounding.from_plan(out)[0].calc_reject == "unproven_formula:unit_product"

    def test_a_certain_reject_still_gets_its_one_repair_turn(self, registry):
        wrong = {"op": "+", "args": [{"ref": "p1"}, {"op": "floor", "args": [
            {"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]}]}
        llm = _StubLLM([_Resp(tool="kb_calc", arguments={"expr": wrong}),
                        _Resp(tool="kb_calc", arguments={"expr": _STEP}), _Resp(text="xong")])
        out = planner.plan("Tôi làm 7 năm được mấy ngày phép?", llm=llm, registry=registry,
                           operands=_MENU, evidence={9: _RULE},
                           asked="Tôi làm 7 năm được mấy ngày phép?")
        fed = json.loads(llm.calls[1]["history"][-1]["content"])
        assert "adds_figures_of_different_units — " in fed["error"]
        assert [r.result["total"] for r in out.results] == [13]

    def test_a_calc_the_claim_layer_refuses_never_enters_the_results(self, registry):
        """Provenance re-checked at plan time: the menu span is not in the evidence."""
        out = planner.plan("Tôi làm 7 năm được mấy ngày phép?",
                           llm=_StubLLM([_Resp(tool="kb_calc", arguments={"expr": _STEP}),
                                         _Resp(tool="kb_calc", arguments={"expr": _STEP})]),
                           registry=registry, operands=_MENU, evidence={9: "khác hẳn"},
                           asked="Tôi làm 7 năm được mấy ngày phép?")
        assert out.reason == planner.REASON_ABSTAIN_SCHEMA and out.results == ()
        assert out.calc_attempted, "the attempt is what lets the answer say the gap"
