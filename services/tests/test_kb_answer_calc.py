"""#2835 S4 — the computed part of a KB answer is CODE's, and a missing total is said.

Pure (no DB, no model): drives the REAL :func:`kb_answer_progressive._emit_verified`
/ :func:`stream_compose` with the composer stream, the output guard, the condition
audit and the owner-contact read doubled. The table plan is a real
:class:`kb_table_planner.TablePlan` carrying a real ``kb_calc`` run, so the claim
layer (operand provenance + recompute) decides — exactly as in a live turn.

Red-when-reverted map:

* ``test_a_proven_total_ships_the_code_built_block`` — revert the block wiring and
  the header never reaches a delta / the reply;
* ``test_an_attempted_calculation_without_a_total_says_so`` — revert the gap and the
  turn is a silent ``answered`` with no reason (RC #2835 L5);
* ``test_a_question_that_only_looks_like_a_calculation_gets_no_gap_line`` — key the
  gap on the word shape again and a correct lookup answer is told "chưa tính được";
* ``test_a_refusing_composer_gets_the_context_line_then_code_answers`` — revert Q1
  and the turn stays ``composer_no_answer`` with a proven total in hand.

Fixtures are synthetic and PII-free.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_cache as cache_mod
from services.runtime.ai import kb_answer_calc as calc_mod
from services.runtime.ai import kb_answer_progressive as progressive
from services.runtime.ai import kb_answer_prompt as copy
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_persona
from services.runtime.ai import kb_turn_outcome as turn_outcome
from services.runtime.ai.kb_table_planner import TablePlan, ToolRun
from services.runtime.tools import kb_table_tools as kt

from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

pytestmark = pytest.mark.usefixtures("calc_display_on")

RULE = ("Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày cho "
        "mỗi 5 năm làm việc liên tục.")
ASKED = "Tôi làm 7 năm thì được mấy ngày phép?"
HITS = [{"chunk_id": 41, "document_id": 9, "text": RULE, "title": "Quy định nghỉ phép"}]
ANSWER = ("Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày cho "
          "mỗi 5 năm làm việc liên tục [c:41].")
STEP = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
    {"op": "floor", "args": [{"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]},
    {"ref": "p3"}]}]}
OPERANDS = {
    "p1": {"value": 12, "source": "passage", "chunk_id": 41, "span": "nghỉ 12 ngày phép"},
    "q1": {"value": 7, "source": "question", "chunk_id": None, "span": "làm 7 năm"},
    "p2": {"value": 5, "source": "passage", "chunk_id": 41, "span": "mỗi 5 năm"},
    "p3": {"value": 1, "source": "passage", "chunk_id": 41, "span": "thêm một ngày"},
}


def _plan(*, evidence=None) -> TablePlan:
    args = {"expr": STEP, "operands": OPERANDS}
    return TablePlan(reason="done", results=(
        ToolRun(tool="kb_calc", arguments=args, result=kt.kb_calc(**args)),),
        evidence={41: RULE} if evidence is None else evidence, asked=ASKED,
        calc_attempted=True)


def _turn(question=ASKED, plan=None):
    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.gateway import capture_spec_policy

    red = TurnRedaction(capture_spec_policy(), "t1")
    turn = SimpleNamespace(search_question=question, turn_id="kbt_calc", tenant_id="t1",
                           conversation_id="conv_calc",
                           conn=SimpleNamespace(commit=lambda: None), security_events=[],
                           red=red, redacted_search_question=red.redact_text(question))
    if plan is not None:
        setattr(turn, grounding.TURN_ATTR, plan)
    return turn


@pytest.fixture()
def guard(monkeypatch):
    """Output-guard double: allow, and record every text it was shown."""
    seen: list[str] = []

    def _check(question, text, **_kw):
        seen.append(text)
        return SimpleNamespace(action="allow", category="none")

    monkeypatch.setattr(progressive, "check_output", _check)
    monkeypatch.setattr(progressive.condition_audit, "augment", lambda *a, **k: None)
    monkeypatch.setattr(progressive.store, "owner_contact_for", lambda *a, **k: "")
    return seen


def _run(gen):
    frames = []
    try:
        while True:
            frames.append(next(gen))
    except StopIteration as stop:
        return frames, stop.value


def _emit(turn, text):
    stream = iter([{"type": "text", "text": text}])
    return _run(progressive._emit_verified(turn, HITS, stream, mock=False,
                                           prior_replies=["đã trả lời trước"]))


def _deltas(frames) -> str:
    return "".join(f["data"]["text"] for f in frames if f["event"] == "delta")


class TestIntent:

    @pytest.mark.parametrize("question", [
        "làm 7 năm được mấy ngày phép", "sinh 2 lần thì được tổng bao nhiêu tiền",
        "nghỉ sinh mổ nhiều hơn sinh thường mấy ngày",
        "sinh con hai lần thì công ty hỗ trợ tổng cộng bao nhiêu"])
    def test_a_calculation_question_is_recognised(self, question):
        assert calc_mod.asks_a_calculation(question)

    @pytest.mark.parametrize("question", [
        "mức hỗ trợ cho cán bộ quản lý là bao nhiêu", "hồ sơ cần những gì",
        "tổng giám đốc ký quyết định nào"])
    def test_a_lookup_or_non_figure_question_is_not(self, question):
        assert not calc_mod.asks_a_calculation(question)


class TestPartTwo:

    def test_a_proven_total_ships_the_code_built_block(self, guard):
        turn = _turn(plan=_plan())
        frames, outcome = _emit(turn, ANSWER)
        assert outcome.kind == cache_mod.ANSWERED
        assert grounding.CALC_BLOCK_HEADER in _deltas(frames)
        assert grounding.CALC_BLOCK_HEADER in outcome.body
        assert "= 13" in outcome.body and f"7 ({grounding.SOURCE_ASKED})" in outcome.body
        assert any(grounding.CALC_BLOCK_HEADER in text for text in guard), \
            "the block passed the output guard before it shipped"
        assert getattr(turn, "_kb_verify_note", None) is None

    def test_an_attempted_calculation_without_a_total_says_so(self, guard):
        """The planner CALLED kb_calc and the claim layer refuses the run (its span
        is not in the admitted evidence) ⇒ no block, and the gap is SAID."""
        turn = _turn(plan=_plan(evidence={41: "khác"}))
        frames, outcome = _emit(turn, ANSWER)
        assert outcome.kind == cache_mod.ANSWERED, "Q2: no new verdict"
        assert grounding.CALC_BLOCK_HEADER not in outcome.body
        gap = kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT)
        assert outcome.body.endswith(gap) and gap in _deltas(frames)
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_NOT_COMPUTED

    def test_a_wrongly_structured_formula_degrades_to_the_gap(self, guard):
        """#2867 (ci, 08/12): ``12 + (1 + ⌊7 ÷ 5⌋) = 14`` — every operand proven, the
        total re-computes, the structure is not the rule's ⇒ no block, the gap is
        SAID, and "14" reaches nobody. RED when the unit check is reverted."""
        wrong = {"op": "+", "args": [{"ref": "p1"}, {"op": "+", "args": [
            {"ref": "p3"},
            {"op": "floor", "args": [{"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]}]}]}
        args = {"expr": wrong, "operands": OPERANDS}
        plan = TablePlan(reason="done", results=(
            ToolRun(tool="kb_calc", arguments=args, result=kt.kb_calc(**args)),),
            evidence={41: RULE}, asked=ASKED, calc_attempted=True)
        assert plan.results[0].result["total"] == 14
        turn = _turn(plan=plan)
        frames, outcome = _emit(turn, ANSWER)
        assert outcome.kind == cache_mod.ANSWERED
        assert grounding.CALC_BLOCK_HEADER not in outcome.body + _deltas(frames)
        assert "14" not in outcome.body
        assert outcome.body.endswith(kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT))
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_NOT_COMPUTED
        assert calc_mod.calc_runs(turn) == []

    @pytest.mark.parametrize("kind, expr, operands, evidence, total", [
        # 12 + 1 × 7 = 19: the period division is gone, ngày × năm has no name
        ("unit_product", {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
            {"ref": "p3"}, {"ref": "q1"}]}]}, OPERANDS, RULE, "19"),
        # the span of 12 gives no unit ⇒ the sum cannot be unit-checked
        ("unreadable_unit", STEP,
         {**OPERANDS, "p1": {**OPERANDS["p1"], "span": "được nghỉ 12"}}, RULE, "13"),
        # a per-day rate added to a bare amount: the "per" may or may not be implied
        ("rate_beside_amount", {"op": "+", "args": [{"ref": "r"}, {"ref": "f"}]},
         {"r": {"value": 170000, "source": "passage", "chunk_id": 41,
                "span": "170.000 đồng mỗi ngày"},
          "f": {"value": 200000, "source": "passage", "chunk_id": 41,
                "span": "thêm 200.000 đồng"}},
         "Phụ cấp 170.000 đồng mỗi ngày, thêm 200.000 đồng.", "370000")])
    def test_a_formula_left_in_doubt_never_shows_its_total(
            self, guard, monkeypatch, kind, expr, operands, evidence, total):
        """#2871 (decision on !1258): a formula the checks could not fully judge is
        not proven — the employee sees the gap line, never the number; the metric
        counts the kind and the turn row says why. RED when ``calc_verdict`` admits
        a doubted formula again (the block ships) or the kinds are not recorded."""
        from services.runtime.knowledge import metrics_extra

        counted: list[str] = []
        monkeypatch.setattr(metrics_extra.KB_CALC_UNIT_DOUBT, "labels", lambda **kw: (
            counted.append(kw["kind"]), SimpleNamespace(inc=lambda: None))[1])
        args = {"expr": expr, "operands": operands}
        plan = TablePlan(reason="done", results=(
            ToolRun(tool="kb_calc", arguments=args, result=kt.kb_calc(**args)),),
            evidence={41: evidence}, asked=ASKED, calc_attempted=True)
        assert grounding.number_token(plan.results[0].result["total"]) == total
        turn = _turn(plan=plan)
        frames, outcome = _emit(turn, ANSWER)
        assert outcome.kind == cache_mod.ANSWERED
        shown = outcome.body + _deltas(frames)
        assert grounding.CALC_BLOCK_HEADER not in shown and f"= {total}" not in shown
        assert outcome.body.endswith(kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT))
        assert counted == [kind]
        assert getattr(turn, "_kb_verify_note") == \
            f"{turn_outcome.REASON_CALC_UNIT_DOUBT}:{kind}"
        assert calc_mod.calc_runs(turn) == [], "an unproven run is not re-provable either"

    def test_a_fully_checked_total_parks_no_note(self, guard):
        turn = _turn(plan=_plan())
        _emit(turn, ANSWER)
        assert calc_mod.unit_doubts(turn) == ()
        assert getattr(turn, "_kb_verify_note", None) is None

    @pytest.mark.parametrize("plan", [None, TablePlan(reason="done")])
    def test_a_question_that_only_looks_like_a_calculation_gets_no_gap_line(
            self, guard, monkeypatch, plan):
        """ "làm 7 năm được mấy ngày" has the SHAPE of a calculation, and so has a
        plain lookup. Nothing was attempted ⇒ the answer ships as it is; the doubt
        is counted (``intent_only``), never told to the employee, never a reason."""
        counted: list[tuple[str, bool]] = []
        real = turn_outcome.park_calc_gap
        monkeypatch.setattr(
            turn_outcome, "park_calc_gap",
            lambda turn, *, stage, said=True: (counted.append((stage, said)),
                                               real(turn, stage=stage, said=said))[1])
        turn = _turn(plan=plan)
        frames, outcome = _emit(turn, ANSWER)
        assert outcome.kind == cache_mod.ANSWERED
        assert kb_persona.CALC_GAP_ABOUT not in outcome.body + _deltas(frames)
        assert getattr(turn, "_kb_verify_note", None) is None
        assert counted == [(calc_mod.STAGE_INTENT_ONLY, False)]

    def test_a_guard_held_block_degrades_to_the_gap(self, guard, monkeypatch):
        def _hold_block(question, text, **_kw):
            action = "block" if grounding.CALC_BLOCK_HEADER in text else "allow"
            return SimpleNamespace(action=action, category="x")

        monkeypatch.setattr(progressive, "check_output", _hold_block)
        turn = _turn(plan=_plan())
        frames, outcome = _emit(turn, ANSWER)
        assert grounding.CALC_BLOCK_HEADER not in _deltas(frames) + outcome.body
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_NOT_COMPUTED


class TestQ1ComposerRefusal:

    def _compose(self, monkeypatch, turn):
        from services.runtime.ai import kb_answer_stages as stages
        from services.runtime.ai.llm_service import LLMService

        sent = {}

        def _stream(self, **kwargs):
            sent.update(kwargs)
            return iter([{"type": "text", "text": copy.NO_ANSWER_TOKEN}])

        monkeypatch.setattr(LLMService, "complete_stream", _stream)
        monkeypatch.setattr(stages, "model_history", lambda turn: [])
        monkeypatch.setattr(stages, "prior_assistant_replies", lambda turn: ["trước"])
        resolution = SimpleNamespace(scope=SimpleNamespace(label="Chung"), options=[])
        frames, outcome = _run(progressive.stream_compose(turn, HITS, resolution=resolution,
                                                          mock=False))
        return sent, frames, outcome

    def test_a_refusing_composer_gets_the_context_line_then_code_answers(
            self, guard, monkeypatch):
        sent, frames, outcome = self._compose(monkeypatch, _turn(plan=_plan()))
        assert copy.CALC_CONTEXT_NOTE in sent["user_prompt"], "(b) first"
        assert outcome.kind == cache_mod.ANSWERED, "(a) then: code answers"
        assert "nghỉ 12 ngày phép" in outcome.body and "= 13" in outcome.body
        assert [c["chunk_id"] for c in outcome.citations] == [41]
        assert any(grounding.CALC_BLOCK_HEADER in text for text in guard)

    def test_without_a_proven_total_the_refusal_stands(self, guard, monkeypatch):
        sent, frames, outcome = self._compose(monkeypatch, _turn(plan=None))
        assert copy.CALC_CONTEXT_NOTE not in sent["user_prompt"]
        assert outcome.kind == cache_mod.NO_ANSWER
        assert _deltas(frames) == ""
