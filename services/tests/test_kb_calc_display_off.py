"""#2871 — showing a ``kb_calc`` total is switched OFF (owner decision, 2026-12-09).

Three rounds of checks (#2835, #2867, #2871) still admitted a wrong total
(``12 × ⌊7 ÷ 12⌋ = 0``) and withheld right ones, so until rule templates built by
code replace model-built formulas (#2882) NO ``kb_calc`` total or formula block
reaches the employee: the answer states the rule with its sources and the existing
"chưa tính được" gap line. The judge keeps running in SHADOW.

Pure (no DB, no model); drives the REAL ``_emit_verified`` / ``stream_compose``.
These tests run with the DEFAULT configuration (no ``AGENTOS_KB_CALC_DISPLAY``).

Red-when-reverted map (make ``display_verdict`` return ``calc_verdict``'s answer):

* ``TestNothingComputedIsShown`` — the block and "= 13" ship again on the composer
  path and on the code-fallback path; ``done.calc_runs`` is non-empty;
* ``TestProseCannotStateTheTotal`` — the composer's own "13 ngày" grounds again;
* ``TestShadow`` — nothing is counted as withheld;
* ``TestTheSwitch`` — the one reading of the switch;
* ``TestTheAnswerCache`` — store a body with a ``kb_calc`` block / put the cache
  versions back and a pre-switch total replays for the whole TTL;
* ``TestTheEvalLanes`` — the golden scorer passes a computed turn that shows its
  total or says no gap line (``kb_golden_computed``).

Fixtures are synthetic and PII-free.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
import yaml

from services.api import config_tunables
from services.runtime.ai import kb_answer_cache as cache_mod
from services.runtime.ai import kb_answer_calc as calc_mod
from services.runtime.ai import kb_answer_progressive as progressive
from services.runtime.ai import kb_answer_prompt as copy
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_number_operands as ops
from services.runtime.ai import kb_persona
from services.runtime.ai import kb_turn_outcome as turn_outcome
from services.runtime.ai.eval import kb_golden_computed as computed
from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval import kb_tool_calc as lane
from services.runtime.ai.kb_table_planner import TablePlan, ToolRun
from services.runtime.knowledge import metrics_extra
from services.runtime.tools import kb_table_tools as kt

RULE = ("Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày cho "
        "mỗi 5 năm làm việc liên tục.")
ASKED = "Tôi làm 7 năm thì được mấy ngày phép?"
HITS = [{"chunk_id": 41, "document_id": 9, "text": RULE, "title": "Quy định nghỉ phép"}]
ANSWER = ("Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày cho "
          "mỗi 5 năm làm việc liên tục [c:41].")
GAP = kb_persona.partial_gap_line(kb_persona.CALC_GAP_ABOUT)
PERIODS = {"op": "floor", "args": [{"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]}
RIGHT = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [PERIODS, {"ref": "p3"}]}]}
NO_DIVISION = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
    {"ref": "p3"}, {"ref": "q1"}]}]}                              # 12 + 1 × 7 = 19
OPERANDS = {
    "p1": {"value": 12, "source": "passage", "chunk_id": 41, "span": "nghỉ 12 ngày phép"},
    "q1": {"value": 7, "source": "question", "chunk_id": None, "span": "làm 7 năm"},
    "p2": {"value": 5, "source": "passage", "chunk_id": 41, "span": "mỗi 5 năm"},
    "p3": {"value": 1, "source": "passage", "chunk_id": 41, "span": "thêm một ngày"},
}


@pytest.fixture(autouse=True)
def _default_configuration(monkeypatch):
    monkeypatch.delenv("AGENTOS_KB_CALC_DISPLAY", raising=False)


@pytest.fixture()
def guard(monkeypatch):
    """Output-guard double: allow, and record every text it was shown."""
    seen: list[str] = []
    monkeypatch.setattr(progressive, "check_output", lambda question, text, **_kw: (
        seen.append(text), SimpleNamespace(action="allow", category="none"))[1])
    monkeypatch.setattr(progressive.condition_audit, "augment", lambda *a, **k: None)
    monkeypatch.setattr(progressive.store, "owner_contact_for", lambda *a, **k: "")
    return seen


@pytest.fixture()
def counted(monkeypatch):
    """Every ``(metric, label)`` the calc shadow counters were asked to count."""
    seen: list[tuple[str, str]] = []
    for name, metric in (("withheld", metrics_extra.KB_CALC_WITHHELD),
                         ("doubt", metrics_extra.KB_CALC_UNIT_DOUBT)):
        monkeypatch.setattr(metric, "labels", lambda _n=name, **kw: (
            seen.append((_n, next(iter(kw.values())))), SimpleNamespace(inc=lambda: None))[1])
    return seen


def _plan(*exprs) -> TablePlan:
    runs = []
    for expr in exprs or (RIGHT,):
        args = {"expr": expr, "operands": OPERANDS}
        runs.append(ToolRun(tool="kb_calc", arguments=args, result=kt.kb_calc(**args)))
    return TablePlan(reason="done", results=tuple(runs), evidence={41: RULE}, asked=ASKED,
                     calc_attempted=True)


def _turn(plan=None):
    from services.runtime.ai.chat_turn_redaction import TurnRedaction
    from services.runtime.ai.gateway import capture_spec_policy

    red = TurnRedaction(capture_spec_policy(), "t1")
    turn = SimpleNamespace(search_question=ASKED, turn_id="kbt_off", tenant_id="t1",
                           conversation_id="conv_off",
                           conn=SimpleNamespace(commit=lambda: None), security_events=[],
                           red=red, redacted_search_question=red.redact_text(ASKED))
    if plan is not None:
        setattr(turn, grounding.TURN_ATTR, plan)
    return turn


def _run(gen):
    frames = []
    try:
        while True:
            frames.append(next(gen))
    except StopIteration as stop:
        return frames, stop.value


def _emit(turn, text=ANSWER):
    stream = iter([{"type": "text", "text": text}])
    return _run(progressive._emit_verified(turn, HITS, stream, mock=False,
                                           prior_replies=["đã trả lời trước"]))


def _shown(frames, outcome) -> str:
    deltas = "".join(f["data"]["text"] for f in frames if f["event"] == "delta")
    return deltas + "\n" + str(getattr(outcome, "body", "") or "") \
        + "\n" + str(getattr(outcome, "reply", "") or "")


def _refusing_composer(monkeypatch, turn):
    from services.runtime.ai import kb_answer_stages as stages
    from services.runtime.ai.llm_service import LLMService

    sent: dict = {}
    monkeypatch.setattr(LLMService, "complete_stream", lambda self, **kw: (
        sent.update(kw), iter([{"type": "text", "text": copy.NO_ANSWER_TOKEN}]))[1])
    monkeypatch.setattr(stages, "model_history", lambda turn: [])
    monkeypatch.setattr(stages, "prior_assistant_replies", lambda turn: ["trước"])
    resolution = SimpleNamespace(scope=SimpleNamespace(label="Chung"), options=[])
    frames, outcome = _run(progressive.stream_compose(turn, HITS, resolution=resolution,
                                                      mock=False))
    return sent, frames, outcome


class TestTheSwitch:

    def test_it_is_off_unless_configured_on(self, monkeypatch):
        assert config_tunables.get_kb_calc_display_enabled() is False
        for raw, on in (("true", True), ("1", True), ("TRUE", True), ("0", False),
                        ("off", False), ("", False)):
            monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", raw)
            assert config_tunables.get_kb_calc_display_enabled() is on

    def test_the_judge_admits_and_the_display_door_does_not(self, monkeypatch):
        plan = _plan()
        proof = {"evidence": {41: RULE}, "question": ASKED, "lookups": ()}
        args = plan.results[0].arguments
        assert ops.calc_verdict(args, 13, **proof) == "", "shadow: the judge is unchanged"
        assert ops.display_verdict(args, 13, **proof) == ops.REJECT_DISPLAY_OFF
        assert grounding.from_plan(plan)[0].calc_reject == ops.REJECT_DISPLAY_OFF
        monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", "true")
        assert grounding.from_plan(plan)[0].calc_reject == ""

    def test_a_refused_run_keeps_its_own_reason(self):
        assert grounding.from_plan(_plan(NO_DIVISION))[0].calc_reject == \
            f"{ops.REJECT_DOUBT}:{ops.DOUBT_PRODUCT}"


class TestNothingComputedIsShown:

    def test_the_composer_path_states_the_rule_and_the_gap(self, guard, counted):
        turn = _turn(_plan())
        frames, outcome = _emit(turn)
        shown = _shown(frames, outcome)
        assert outcome.kind == cache_mod.ANSWERED, "no new verdict"
        assert "được nghỉ 12 ngày phép mỗi năm" in outcome.body, "the rule is stated"
        assert [c["chunk_id"] for c in outcome.citations] == [41], "with its source"
        assert outcome.body.endswith(GAP)
        assert grounding.CALC_BLOCK_HEADER not in shown and "13" not in shown
        assert "⌊" not in shown and "÷" not in shown, "no formula either"
        assert not any(grounding.CALC_BLOCK_HEADER in text for text in guard)
        assert calc_mod.calc_runs(turn) == [], "nothing computed on the wire"
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_DISPLAY_OFF
        assert counted == [("withheld", ops.REJECT_DISPLAY_OFF)]

    def test_the_code_fallback_path_states_the_rule_and_the_gap(
            self, guard, counted, monkeypatch):
        """The composer refuses; code quotes the rule the checked run used — and the
        gap line, not the block."""
        turn = _turn(_plan())
        sent, frames, outcome = _refusing_composer(monkeypatch, turn)
        shown = _shown(frames, outcome)
        assert copy.CALC_CONTEXT_NOTE in sent["user_prompt"], \
            "the composer is still told not to compute"
        assert outcome.kind == cache_mod.ANSWERED
        assert "nghỉ 12 ngày phép" in outcome.body and outcome.body.endswith(GAP)
        assert [c["chunk_id"] for c in outcome.citations] == [41]
        assert grounding.CALC_BLOCK_HEADER not in shown and "13" not in shown
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_DISPLAY_OFF
        assert ("withheld", ops.REJECT_DISPLAY_OFF) in counted

    def test_switched_on_the_same_turn_shows_the_block(self, guard, monkeypatch):
        """The mechanism behind the switch is intact (re-enabling needs no code)."""
        monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", "true")
        turn = _turn(_plan())
        _frames, outcome = _emit(turn)
        assert grounding.CALC_BLOCK_HEADER in outcome.body and "= 13" in outcome.body
        assert getattr(turn, "_kb_verify_note", None) is None

    def test_a_turn_without_a_calculation_is_untouched(self, guard, counted):
        turn = _turn()
        _frames, outcome = _emit(turn)
        assert GAP not in outcome.body and counted == []
        assert getattr(turn, "_kb_verify_note", None) is None


class TestProseCannotStateTheTotal:

    def test_a_total_the_composer_writes_itself_is_not_grounded(self):
        """The verifier's number grounding: 13 is in no passage and no shown tool
        result ⇒ the claim layer refuses it (with the switch on it would ground)."""
        numbers = grounding.from_plan(_plan())
        assert grounding.ungrounded_numbers(
            "Anh chị được 13 ngày phép.", RULE, tool_numbers=numbers, question=ASKED)
        assert not grounding.ungrounded_numbers(
            "Được nghỉ 12 ngày phép, thêm một ngày cho mỗi 5 năm.", RULE,
            tool_numbers=numbers, question=ASKED), "the document's own figures still ground"

    def test_an_answer_stating_the_total_never_reaches_the_employee(self, guard):
        turn = _turn(_plan())
        frames, outcome = _emit(turn, ANSWER + " Vậy anh chị được 13 ngày phép [c:41].")
        assert "13" not in _shown(frames, outcome)


class TestShadow:

    def test_each_kept_run_is_counted_by_its_verdict(self, guard, counted):
        """A checked total and a doubted one in the same turn: both withheld, both
        counted, the doubt kind kept; the note says a checked total existed."""
        turn = _turn(_plan(RIGHT, NO_DIVISION))
        frames, outcome = _emit(turn)
        shown = _shown(frames, outcome)
        assert "13" not in shown and "19" not in shown and outcome.body.endswith(GAP)
        assert counted == [("doubt", ops.DOUBT_PRODUCT),
                           ("withheld", ops.REJECT_DISPLAY_OFF),
                           ("withheld", ops.REJECT_DOUBT)]
        assert getattr(turn, "_kb_verify_note") == turn_outcome.REASON_CALC_DISPLAY_OFF

    def test_a_doubt_alone_is_noted_as_a_doubt(self, guard, counted):
        turn = _turn(_plan(NO_DIVISION))
        _emit(turn)
        assert counted == [("doubt", ops.DOUBT_PRODUCT), ("withheld", ops.REJECT_DOUBT)]
        assert getattr(turn, "_kb_verify_note") == \
            f"{turn_outcome.REASON_CALC_UNIT_DOUBT}:{ops.DOUBT_PRODUCT}"


class TestTheAnswerCache:
    """A cache hit replays the stored body through the display door with NO judge
    and NO display switch — so what may not be shown may not be stored."""

    def _written(self, monkeypatch, turn):
        stored: list[str] = []
        monkeypatch.setattr(cache_mod.ac, "put", lambda conn, **kw: (
            stored.append(kw["answer"].body), True)[1])
        monkeypatch.setattr(cache_mod.citations_mod, "valid_citations", lambda cites: cites)
        monkeypatch.setattr(cache_mod.formulations, "resolved_question", lambda turn: ASKED)
        _frames, outcome = _emit(turn)
        assert outcome.kind == cache_mod.ANSWERED
        cache_mod.cache_write(turn, outcome, scope_id=None, resolution=None)
        return outcome, stored

    def test_entries_written_before_the_switch_are_never_read_again(self):
        """v6 answer entries may hold a calculation block (13.4, 11 included); a TTL
        of days and no verifier on a hit ⇒ the versions rotate. RED when put back."""
        from services.runtime import redis_keys as rk

        assert rk.ANSWER_SCHEMA_VERSION >= 7 and rk.SEMANTIC_SCHEMA_VERSION >= 6

    def test_a_body_with_a_computed_total_is_never_cached(self, guard, monkeypatch):
        """Display ON: the block ships to this employee and is NOT stored, so
        switching the display off later needs no cache rotation. RED when
        ``cache_write`` stores a body whose turn showed a ``kb_calc`` total."""
        monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", "true")
        outcome, stored = self._written(monkeypatch, _turn(_plan()))
        assert grounding.CALC_BLOCK_HEADER in outcome.body and stored == []

    def test_what_is_cached_while_off_carries_no_total(self, guard, monkeypatch):
        outcome, stored = self._written(monkeypatch, _turn(_plan()))
        assert stored == [outcome.body] and outcome.body.endswith(GAP)
        assert grounding.CALC_BLOCK_HEADER not in stored[0] and "13" not in stored[0]

    def test_an_answer_without_a_calculation_is_cached_as_before(self, guard, monkeypatch):
        outcome, stored = self._written(monkeypatch, _turn())
        assert stored == [outcome.body]


class TestTheComposerNote:

    def test_it_promises_no_calculation(self):
        """The note is sent whether the block or the gap line follows, so it may
        only say what is true in both cases: quote the rule, do not compute."""
        assert "không tự tính" in copy.CALC_CONTEXT_NOTE
        assert "tự thêm phần tính toán" not in copy.CALC_CONTEXT_NOTE
        assert "đã tự tính" not in copy.CALC_CONTEXT_NOTE


class TestTheEvalLanes:

    def _row(self, expect, tail=GAP):
        done = {"reply": ANSWER.replace(" [c:41]", "") + "\n\n" + tail, "verdict": "answered",
                "tier": "T2", "citations": [{"chunk_id": 41, "snippet": RULE}],
                "calc_runs": []}
        return scorer.score_turn(expect, {"done": done}, tone=scorer.Tone(),
                                 similarity=scorer.Similarity(enabled=False), question=ASKED)

    DERIVED = {"verdict": "answered", "key_facts": ["13 ngày"],
               "derivation": "12 + 1 × ⌊7 ÷ 5⌋ = 13"}

    def test_a_computed_turn_must_say_the_gap_and_show_no_total(self):
        """While showing is off the intended behaviour is CHECKED, not skipped: the
        gap line is there and the total is not — one expected fact, met."""
        row = self._row(self.DERIVED)
        assert (row["calc_gap_said"], row["computed_total_shown"]) == (True, False)
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 1)
        assert row["key_facts_missing"] == []

    def test_a_total_that_is_shown_fails_the_turn(self):
        row = self._row(self.DERIVED, tail="Vậy anh chị được 13 ngày phép.\n\n" + GAP)
        assert row["computed_total_shown"] is True
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 0)
        assert row["key_facts_missing"] == [computed.TOTAL_SHOWN]

    def test_a_missing_gap_line_fails_the_turn(self):
        row = self._row(self.DERIVED, tail="")
        assert row["calc_gap_said"] is False
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 0)
        assert row["key_facts_missing"] == [computed.MISSING_GAP]

    def test_the_generic_partial_gap_line_is_a_gap_line_too(self):
        """#2885: when the composer's own partial-answer phrase fails its fact-free check
        the product writes the GENERIC gap line (``PARTIAL_GAP_REPLY``) — measured on ci
        for ``mt_calc_prior_01`` t1. RED WHEN REVERTED to matching ``CALC_GAP_ABOUT`` only."""
        row = self._row(self.DERIVED, tail=kb_persona.PARTIAL_GAP_REPLY)
        assert (row["calc_gap_said"], row["computed_total_shown"]) == (True, False)
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 1)

    def test_the_gap_lines_are_the_ones_the_product_writes(self):
        """One source: every line a calculation turn can carry comes from the product's
        own writers, so a reworded copy moves the scorer with it."""
        from services.runtime.ai import kb_answer_partial as partial

        assert calc_mod.CalcPart(gap=True).gap_line() in computed.GAP_LINES
        assert partial.Partial(body="", gap="").gap_line() in computed.GAP_LINES
        assert len(set(computed.GAP_LINES)) == len(computed.GAP_LINES) == 2

    def test_a_gap_line_does_not_excuse_a_shown_total(self):
        row = self._row(self.DERIVED, tail="Vậy anh chị được 13 ngày phép.\n\n"
                                           + kb_persona.PARTIAL_GAP_REPLY)
        assert (row["calc_gap_said"], row["computed_total_shown"]) == (True, True)
        assert row["key_facts_missing"] == [computed.TOTAL_SHOWN]

    @pytest.mark.parametrize("tail", [
        "",
        "Riêng phần kết quả tính cụ thể",  # a fragment of the line is not the line
        kb_persona.partial_gap_line("mức cho khối văn phòng"),  # another missing part
    ])
    def test_nothing_that_is_not_a_gap_line_counts_as_one(self, tail):
        row = self._row(self.DERIVED, tail=tail)
        assert row["calc_gap_said"] is False
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 0)
        assert row["key_facts_missing"] == [computed.MISSING_GAP]

    def test_the_chain_scorer_sees_it_as_a_wrong_turn(self):
        from services.runtime.ai.eval import kb_golden_chain as chain

        expect = {**self.DERIVED, "outcome": "answer"}
        assert chain.check_turn(expect, self._row(self.DERIVED), [])["strict"]
        assert not chain.check_turn(expect, self._row(self.DERIVED, tail=""), [])["strict"]
        shown = self._row(self.DERIVED, tail="Vậy anh chị được 13 ngày phép.\n\n" + GAP)
        assert not chain.check_turn(expect, shown, [])["strict"]

    def test_nothing_else_about_scoring_changes(self, monkeypatch):
        """A plain lookup turn is scored as before; with the switch ON a computed
        turn is too (its total is required again — the fixtures did not change)."""
        looked_up = self._row({"verdict": "answered", "key_facts": ["15 ngày"]})
        assert looked_up["calc_gap_said"] is None
        assert (looked_up["key_facts_total"], looked_up["key_facts_hit"]) == (1, 0)
        monkeypatch.setenv("AGENTOS_KB_CALC_DISPLAY", "true")
        row = self._row(self.DERIVED)
        assert row["calc_gap_said"] is None
        assert (row["key_facts_total"], row["key_facts_hit"]) == (1, 0)

    def test_the_tool_calc_lane_still_measures_the_judge(self):
        """``eval.kb_tool_calc`` grades whether the JUDGE proves a ``kb_calc`` total —
        its 30/30 bar is not what an employee is shown, so it must not move."""
        cases = [c for c in yaml.safe_load(lane.CASES_PATH.read_text(encoding="utf-8"))["cases"]
                 if c.get("op") == "calc"]
        assert cases, "the lane carries kb_calc cases"
        rows = [lane.run_case(None, case) for case in cases]
        assert [r["fabricated_numbers"] for r in rows] == [[] for _ in rows]
