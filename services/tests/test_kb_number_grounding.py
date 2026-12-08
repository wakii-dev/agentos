"""T-15 / R-8 — every number in an answer traces to a citation or to a tool result.

Pure logic (no DB, no model). Three things are pinned here:

* the **widening** is narrow: a tool value grounds a figure only when it comes from
  a quotable row, or when every numeric ARGUMENT of its call is itself grounded;
* the **R-15 class** stays blocked: a policy rate the model re-presented as the
  asker's own total is refused, because ``tbl_rate_total`` cannot look a rate up;
* the claim layer and :meth:`kb_table_planner.TablePlan.numbers` do not drift
  (``test_from_plan_matches_tableplan_numbers``).

    bash tmp/pgtest.sh services/tests/test_kb_number_grounding.py -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai.kb_answer_verify import (
    REASON_UNGROUNDED_CLAIM,
    verify_answer,
)

from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

pytestmark = pytest.mark.usefixtures("calc_display_on")

_PASSAGE = ("Mức khoán công tác là 150.000 đồng mỗi ngày cho nhóm 1. "
            "Nhân viên được nghỉ 12 ngày phép mỗi năm.")


def _hits(text: str = _PASSAGE):
    return [{"chunk_id": 1, "text": text}]


def _row_citation(**over):
    """A quotable row citation, exactly the shape ``kb_table_tools._citation`` emits."""
    return {"table_key": "tbl-326-p5-2", "title": "Phụ lục 02", "section_id": 11,
            "row_id": 4821, "row_ord": 7, "keys": {"nhom": "Nhóm 1"},
            "evidence_span": "150.000", **over}


_KEEP = object()   # distinct from ``None``, which is itself a case under test


def _lookup(value=150000.0, text="150.000", citation=_KEEP):
    return grounding.ToolNumber(
        tool="tbl_lookup", field_name="value_num", value=value, text=text,
        citation=_row_citation() if citation is _KEEP else citation,
        arguments={"table_key": "tbl-326-p5-2", "keys": {"nhom": "Nhóm 1"}})


def _total(value=450000.0, *, rate=150000, quantity=3):
    return grounding.ToolNumber(
        tool="tbl_rate_total", field_name="total", value=value, text="",
        citation=None, arguments={"rate": rate, "quantity": quantity})


def _days(value=3, **args):
    return grounding.ToolNumber(
        tool="tbl_date_span", field_name="days", value=value, text="",
        citation=None, arguments={"from_date": "2026-02-01",
                                  "to_date": "2026-02-03", **args})


# ══════════════════════════════════════════════════════════════════════════════
# The claim vocabulary moved, and nothing about it changed
# ══════════════════════════════════════════════════════════════════════════════


class TestTheClaimVocabularyIsUnchanged:

    def test_the_grouped_and_dotless_forms_are_one_token(self):
        assert grounding.normalize_claim("1.500.000") == "1500000"
        assert grounding.claim_set("Mức 1.500.000 đồng") == {"1500000"}

    def test_a_percent_and_a_rank_lose_their_decoration(self):
        assert grounding.normalize_claim("15%") == "15"
        assert grounding.normalize_claim("top-3") == "3"

    def test_a_list_ordinal_is_layout_not_a_figure(self):
        assert grounding.strip_list_ordinals("1. Nhân viên") == " Nhân viên"
        assert "12" in grounding.claim_set(
            grounding.strip_list_ordinals("Được nghỉ 12. ngày"))

    def test_the_verifier_still_imports_the_private_names_two_tests_use(self):
        from services.runtime.ai import kb_answer_verify as verify

        assert verify._claim_set is grounding.claim_set
        assert verify._strip_list_ordinals is grounding.strip_list_ordinals

    def test_an_integral_float_compares_with_the_written_form(self):
        """7000000.0 must equal the "7.000.000" an answer writes, or every grounded
        total would read as fabricated."""
        assert grounding.number_token(7000000.0) == "7000000"
        assert grounding.number_token(7000000) == "7000000"
        assert grounding.number_token(0.5) == "0.5"
        assert grounding.number_token(True) == ""        # a bool is not a figure
        assert grounding.number_token(None) == ""


# ══════════════════════════════════════════════════════════════════════════════
# R-8 — the citation rule is unchanged, the tool rule is narrow
# ══════════════════════════════════════════════════════════════════════════════


class TestEveryNumberNeedsASource:

    def test_a_figure_in_a_cited_passage_passes(self):
        assert verify_answer("Mức khoán là 150.000 đồng mỗi ngày [c:1].", _hits()).ok

    def test_a_figure_in_no_source_fails(self):
        """RED when the check is reverted: with no grounding call this ships."""
        result = verify_answer("Mức khoán là 999.000 đồng mỗi ngày [c:1].", _hits())
        assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM
        assert result.detail == ("999000",)

    def test_without_tool_numbers_the_verdict_is_exactly_the_old_one(self):
        """R-8 is additive: every turn that ran no plan reads ``()``."""
        answer = "Tổng cộng là 450.000 đồng [c:1]."
        assert verify_answer(answer, _hits()).reason == REASON_UNGROUNDED_CLAIM
        assert verify_answer(answer, _hits(), tool_numbers=()).reason \
            == REASON_UNGROUNDED_CLAIM

    def test_a_row_lookup_grounds_a_figure_no_passage_holds(self):
        answer = "Đơn giá áp dụng là 150.000 đồng [c:1]."
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        assert verify_answer(answer, hits).reason == REASON_UNGROUNDED_CLAIM
        assert verify_answer(answer, hits, tool_numbers=[_lookup()]).ok

    def test_the_value_text_form_grounds_the_written_form(self):
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        assert verify_answer("Đơn giá là 150.000 đồng [c:1].", hits,
                            tool_numbers=[_lookup(value=None, text="150.000")]).ok

    @pytest.mark.parametrize("citation", [
        None,
        {},
        _row_citation(table_key=""),
        _row_citation(row_id=None),
        _row_citation(evidence_span=""),
    ])
    def test_a_value_without_a_quotable_row_grounds_nothing(self, citation):
        """Fail-closed: a row the grid could not point at is not a source a reader
        could check, so the turn refuses rather than showing an unquotable figure."""
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        result = verify_answer("Đơn giá là 150.000 đồng [c:1].", hits,
                               tool_numbers=[_lookup(citation=citation)])
        assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM

    def test_a_calculator_total_grounds_when_its_arguments_do(self):
        """``rate`` came from the lookup and ``quantity`` from the day span, so the
        total is the product of two grounded figures."""
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        answer = "Anh chị được 450.000 đồng cho đợt này [c:1]."
        assert verify_answer(answer, hits,
                            tool_numbers=[_lookup(), _days(3), _total()]).ok

    def test_a_day_span_grounds_itself_because_it_launders_no_figure(self):
        hits = _hits("Số ngày công tác tính theo ngày đi và ngày về.")
        assert verify_answer("Đợt này là 3 ngày [c:1].", hits,
                            tool_numbers=[_days(3)]).ok

    def test_order_matters_a_total_cannot_be_grounded_by_a_later_lookup(self):
        """Plan order IS execution order, so a total may only use a rate that was
        already looked up — never one that arrives afterwards."""
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        answer = "Anh chị được 450.000 đồng [c:1]."
        assert not verify_answer(
            answer, hits, tool_numbers=[_total(), _days(3), _lookup()]).ok
        assert verify_answer(
            answer, hits, tool_numbers=[_lookup(), _days(3), _total()]).ok


# ══════════════════════════════════════════════════════════════════════════════
# The R-15 class: a policy rate re-presented as the asker's own number
# ══════════════════════════════════════════════════════════════════════════════


class TestThePolicyFigurePresentedAsTheAskersOwnIsBlocked:

    def test_a_total_built_from_an_invented_rate_is_refused(self):
        """``tbl_rate_total`` takes ``rate`` as INPUT and cannot look one up
        (``DB_FREE_TOOLS``), so a model that supplies a rate of its own gets a total
        that LOOKS tool-produced. Requiring the arguments to be grounded is what
        makes "no path to fabricate" a property the code checks instead of a
        sentence in the planner's prompt."""
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        result = verify_answer(
            "Anh chị được 600.000 đồng cho đợt này [c:1].", hits,
            tool_numbers=[_total(600000.0, rate=200000, quantity=3)])
        assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM
        assert result.detail == ("600000",)

    def test_the_same_total_passes_once_the_rate_is_actually_looked_up(self):
        """Red-when-reverted, the other way round: drop the argument rule and the
        case above ships. The ONLY difference here is a real row lookup."""
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        lookup = grounding.ToolNumber(
            tool="tbl_lookup", field_name="value_num", value=200000.0,
            text="200.000", citation=_row_citation(evidence_span="200.000"),
            arguments={"table_key": "tbl-326-p5-2"})
        assert verify_answer(
            "Anh chị được 600.000 đồng cho đợt này [c:1].", hits,
            tool_numbers=[lookup, _days(3),
                          _total(600000.0, rate=200000, quantity=3)]).ok

    def test_a_rate_quoted_from_the_cited_passage_also_grounds_the_total(self):
        """The second legal source is a citation, so a total over a rate the passage
        itself states needs no tool at all."""
        assert verify_answer(
            "Mỗi ngày 150.000 đồng [c:1], ba ngày là 450.000 đồng [c:1].", _hits(),
            tool_numbers=[_days(3), _total(450000.0, rate=150000, quantity=3)]).ok

    def test_tool_claims_admits_nothing_when_an_argument_is_ungrounded(self):
        assert grounding.tool_claims([_total(450000.0, rate=150000, quantity=3)],
                                     passage_claims=set()) == set()
        assert grounding.tool_claims([_total(450000.0, rate=150000, quantity=3)],
                                     passage_claims={"150000", "3"}) == {"450000"}

    def test_the_calculator_set_matches_the_tool_modules_own(self):
        """§6.4: mirrored as a literal to keep the verifier import-light, pinned
        here so the two cannot drift."""
        from services.runtime.tools import kb_table_tools

        assert set(grounding.CALCULATOR_TOOLS) == set(kb_table_tools.DB_FREE_TOOLS)

    def test_an_unknown_tool_grounds_nothing(self):
        unknown = grounding.ToolNumber(tool="tbl_future", field_name="total",
                                       value=42, arguments={})
        assert grounding.tool_claims([unknown], passage_claims=set()) == set()

    def test_numeric_arguments_ignore_booleans_and_nested_objects(self):
        number = grounding.ToolNumber(
            tool="tbl_date_span", field_name="days", value=3,
            arguments={"from_date": "2026-02-01", "capped": True,
                       "thresholds": [{"label": "x", "min_days": 31}]})
        assert number.numeric_arguments() == ()
        assert grounding.tool_claims([number], passage_claims=set()) == {"3"}


# ══════════════════════════════════════════════════════════════════════════════
# The boundary to T-14: one definition of "which tool fields carry a number"
# ══════════════════════════════════════════════════════════════════════════════


class TestTheTablePlanBoundary:

    def _plan(self):
        from services.runtime.ai.kb_table_planner import TablePlan, ToolRun

        return TablePlan(reason="done", results=(
            ToolRun(tool="tbl_describe", arguments={"table_key": "tbl-1"},
                    result={"row_count": 135, "truncated": False}),
            ToolRun(tool="tbl_lookup",
                    arguments={"table_key": "tbl-1", "keys": {"nhom": "Nhóm 1"}},
                    result={"found": True, "value_text": "150.000",
                            "value_num": 150000.0, "citation": _row_citation()}),
            ToolRun(tool="tbl_date_span",
                    arguments={"from_date": "2026-02-01", "to_date": "2026-02-03"},
                    result={"days": 3, "bucket": None}),
            ToolRun(tool="tbl_rate_total", arguments={"rate": 150000, "quantity": 3},
                    result={"total": 450000.0, "formula": "150.000 × 3 = 450.000",
                            "capped": False}),
        ))

    def test_from_plan_matches_tableplan_numbers(self):
        """§6.4: two readings of "which field carries a number" would drift. This
        module needs the ARGUMENTS as well, which ``numbers()`` drops (TD-0552), so
        the overlap is pinned instead of shared."""
        plan = self._plan()
        assert [(n["tool"], n["field"], n["value"]) for n in plan.numbers()] \
            == [(t.tool, t.field_name, t.value) for t in grounding.from_plan(plan)]
        assert grounding.TOOL_VALUE_FIELDS == ("value_num", "total", "days")

    def test_from_plan_keeps_execution_order_and_the_arguments(self):
        tools = grounding.from_plan(self._plan())
        assert [t.tool for t in tools] == [
            "tbl_lookup", "tbl_date_span", "tbl_rate_total"]
        assert tools[0].from_row is True and tools[2].from_row is False
        assert tools[2].arguments == {"rate": 150000, "quantity": 3}
        assert tools[0].text == "150.000"

    def test_a_plan_from_the_real_module_grounds_a_real_total(self):
        hits = _hits("Mức khoán công tác được quy định tại Phụ lục 02.")
        assert verify_answer("Tổng là 450.000 đồng [c:1].", hits,
                            tool_numbers=grounding.from_plan(self._plan())).ok

    def test_a_turn_with_no_plan_reads_an_empty_tuple(self):
        class _Turn:
            pass

        assert grounding.from_turn(_Turn()) == ()
        assert grounding.from_plan(None) == ()

    def test_the_turn_attribute_is_the_one_door(self):
        class _Turn:
            pass

        turn = _Turn()
        setattr(turn, grounding.TURN_ATTR, self._plan())
        assert len(grounding.from_turn(turn)) == 3

    def test_the_composer_reads_that_door(self):
        """Wiring gate: a grounding source nobody reads is the E-11 defect again."""
        from services.runtime.ai import kb_answer_progressive as progressive

        code = progressive._emit_verified.__code__
        assert progressive.number_grounding is grounding
        assert "from_turn" in code.co_names
        # a CELL variable, not a local: the frame-strip lambda closes over it, which
        # is itself the proof that every re-verify sees the same evidence.
        assert "tool_numbers" in code.co_varnames + code.co_cellvars


# ══════════════════════════════════════════════════════════════════════════════
# Check 8 in the golden scorer
# ══════════════════════════════════════════════════════════════════════════════


class TestTheEighthGoldenCheck:

    def _row(self, reply, snippet="Mức khoán công tác là 150.000 đồng mỗi ngày."):
        from services.runtime.ai.eval.kb_golden_score import (
            Similarity,
            Tone,
            score_turn,
        )

        citations = [{"chunk_id": 1, "title": "Quy định công tác",
                      "snippet": snippet}]
        return score_turn(
            {"verdict": "answered"},
            {"done": {"verdict": "answered", "reply": reply,
                      "citations": citations}},
            similarity=Similarity(False), tone=Tone())

    def test_a_grounded_figure_passes_check_8(self):
        row = self._row("Mức khoán là 150.000 đồng mỗi ngày.")
        assert row["tool_grounded"] is True and row["fabricated_numbers"] == []

    def test_a_figure_with_no_source_is_a_fabricated_number(self):
        row = self._row("Anh chị nhận 999.000 đồng cho đợt này.")
        assert row["tool_grounded"] is False
        assert row["fabricated_numbers"] == ["999000"]

    def test_a_reply_with_no_figures_is_not_a_free_pass(self):
        row = self._row("Anh chị liên hệ phòng Nhân sự nhé.")
        assert row["tool_grounded"] is None

    def test_the_aggregate_reports_the_rate_and_the_absolute_count(self):
        from services.runtime.ai.eval.kb_golden_score import aggregate

        rows = [self._row("Mức khoán là 150.000 đồng."),
                self._row("Anh chị nhận 999.000 đồng."),
                self._row("Anh chị liên hệ phòng Nhân sự nhé.")]
        agg = aggregate(rows)
        assert agg["tool_grounded_turns"] == 2
        assert agg["tool_grounded_rate"] == 0.5
        assert agg["fabricated_number"] == 1

    def test_the_scorer_uses_the_production_claim_layer(self):
        """A scorer with its own extractor would report a different number from the
        gate that actually blocks answers."""
        from services.runtime.ai.eval import kb_golden_score as scorer

        assert "figure_check" in scorer.score_turn.__code__.co_names
        figures, stated = scorer.figure_check(
            "Tổng 999.000 đồng và 150.000 đồng.",
            [{"snippet": "Mức khoán là 150.000 đồng."}])
        assert figures == ("999000",) and stated == 2

    def test_the_calc_block_is_judged_on_done_calc_runs_not_tool_numbers(self):
        """#2863: the dead ``tool_numbers`` forward contract (nothing on the wire
        filled it) is replaced by ``done.calc_runs``, re-proved by the production
        ``calc_verdict`` (``test_kb_golden_figures.py``). Prose stays snippet-only."""
        from services.runtime.ai.eval import kb_golden_score as scorer

        figures, _stated = scorer.figure_check(
            "Đơn giá là 150.000 đồng.",
            [{"snippet": "Mức khoán công tác được quy định tại Phụ lục 02."}])
        assert figures == ("150000",)


# ══════════════════════════════════════════════════════════════════════════════
# TD-0551 / OQ-24 — a calculator input the USER stated grounds its total
# ══════════════════════════════════════════════════════════════════════════════


class TestAUserStatedInputGroundsItsTotal:
    """"12 ca đêm tổng bao nhiêu": the quantity is the asker's, no passage holds it.
    B 2026-10-20 (OQ-24): that input is legitimate, so a total over it grounds — but
    ONLY as a calculator argument, and ONLY when the QUESTION is passed in. The
    capability lives on :func:`ungrounded_numbers`/:func:`tool_claims`; threading
    ``question`` through ``kb_answer_verify.verify_answer`` (outside this file-set)
    is the remaining TD-0551 step, so these exercise the grounding module directly."""

    def test_a_quantity_from_the_question_grounds_the_total(self):
        source = "Phụ cấp ca đêm là 50.000 đồng mỗi ca."
        lookup = grounding.ToolNumber(
            tool="tbl_lookup", field_name="value_num", value=50000.0, text="50.000",
            citation=_row_citation(evidence_span="50.000"),
            arguments={"table_key": "tbl-326-p5-2"})
        total = grounding.ToolNumber(
            tool="tbl_rate_total", field_name="total", value=600000.0, text="",
            citation=None, arguments={"rate": 50000, "quantity": 12})
        answer = "Tổng là 600.000 đồng."
        # Without the question, 12 is ungrounded ⇒ 600000 is fabricated.
        assert grounding.ungrounded_numbers(
            answer, source, tool_numbers=[lookup, total]) == ("600000",)
        # With the question stating "12 ca", the quantity grounds ⇒ total grounds.
        assert grounding.ungrounded_numbers(
            answer, source, tool_numbers=[lookup, total],
            question="12 ca đêm thì tổng phụ cấp là bao nhiêu") == ()

    def test_the_question_grounds_only_a_calculator_argument_not_answer_prose(self):
        """A bare figure in the ANSWER that merely echoes a number in the question
        is still fabricated — the question grounds inputs to a calculator, never a
        free-standing figure in the reply."""
        assert grounding.ungrounded_numbers(
            "Mức áp dụng là 999.000 đồng.", "Chính sách không nêu con số này.",
            question="có phải 999000 không") == ("999000",)

    def test_an_invented_rate_is_still_refused_even_with_the_question(self):
        """R-15 unchanged: the question grounds the user's quantity, but a rate the
        model invented (in no passage, no lookup, not asked) still fails."""
        total = grounding.ToolNumber(
            tool="tbl_rate_total", field_name="total", value=840000.0, text="",
            citation=None, arguments={"rate": 70000, "quantity": 12})
        assert grounding.ungrounded_numbers(
            "Tổng là 840.000 đồng.", "Phụ cấp ca đêm được quy định tại Phụ lục.",
            tool_numbers=[total], question="12 ca đêm tổng bao nhiêu") == ("840000",)

    def test_tool_claims_takes_question_claims(self):
        total = grounding.ToolNumber(
            tool="tbl_rate_total", field_name="total", value=600000.0,
            arguments={"rate": 50000, "quantity": 12})
        assert grounding.tool_claims([total], passage_claims={"50000"}) == set()
        assert grounding.tool_claims([total], passage_claims={"50000"},
                                     question_claims={"12"}) == {"600000"}


# ══════════════════════════════════════════════════════════════════════════════
# OQ-24 — the two-part answer: a CODE-built, labelled calculation block
# ══════════════════════════════════════════════════════════════════════════════


class TestTheCalculationBlockIsCodeBuilt:

    def _plan(self, *, quantity=3, rate_from_row=True):
        from services.runtime.ai.kb_table_planner import TablePlan, ToolRun

        lookup = ToolRun(
            tool="tbl_lookup", arguments={"table_key": "tbl-1", "keys": {"n": "1"}},
            result={"found": True, "value_text": "150.000", "value_num": 150000.0,
                    "citation": (_row_citation() if rate_from_row else None)})
        total = ToolRun(
            tool="tbl_rate_total", arguments={"rate": 150000, "quantity": quantity},
            result={"total": 150000.0 * quantity,
                    "formula": f"150.000 × {quantity} = {int(150000 * quantity):,}"
                              .replace(",", "."), "capped": False})
        return TablePlan(reason="done", results=(lookup, total))

    def test_the_header_is_a_fixed_code_string_not_model_prose(self):
        block = grounding.calculation_block(self._plan(), question="3 ngày")
        assert block is not None
        assert block.startswith(grounding.CALC_BLOCK_HEADER)

    def test_each_input_is_labelled_with_its_source(self):
        block = grounding.calculation_block(self._plan(quantity=12),
                                            question="12 ca thì tổng bao nhiêu")
        assert grounding.SOURCE_LOOKUP in block      # the rate came from a row
        assert grounding.SOURCE_ASKED in block       # the quantity from the user
        assert "1800000" in block or "1.800.000" in block

    def test_the_formula_shown_is_the_tool_formula(self):
        block = grounding.calculation_block(self._plan(quantity=3), question="3 ngày")
        assert "150.000 × 3 = 450.000" in block

    def test_a_plan_with_no_calculator_builds_no_block(self):
        from services.runtime.ai.kb_table_planner import TablePlan, ToolRun

        plan = TablePlan(reason="done", results=(ToolRun(
            tool="tbl_lookup", arguments={"table_key": "tbl-1"},
            result={"found": True, "value_num": 150000.0,
                    "citation": _row_citation()}),))
        assert grounding.calculation_block(plan) is None

    def test_an_unlabelled_input_degrades_to_part_one_rather_than_mixing(self):
        """B-5: a calculator input with NO source (rate not from a row, not in the
        question) ⇒ return None so only part (1) ships; never a block with an
        unaccounted figure."""
        block = grounding.calculation_block(
            self._plan(quantity=3, rate_from_row=False), question="3 ngày")
        assert block is None

    def test_no_plan_builds_no_block(self):
        assert grounding.calculation_block(None) is None


# ── #2835: kb_calc is judged on operand PROVENANCE + a re-computed total ─────

_RULE = ("Nhân viên chính thức được nghỉ 12 ngày phép mỗi năm, cộng thêm một ngày "
         "cho mỗi 5 năm làm việc liên tục.")
_ASKED = "Tôi làm 7 năm thì được mấy ngày phép?"
_STEP = {"op": "+", "args": [{"ref": "p1"}, {"op": "*", "args": [
    {"op": "floor", "args": [{"op": "/", "args": [{"ref": "q1"}, {"ref": "p2"}]}]},
    {"ref": "p3"}]}]}


def _calc_plan(*, operands=None, total=13, evidence=None, asked=_ASKED, before=()):
    """A duck-typed plan exactly as ``from_plan`` reads it (results + evidence + asked)."""
    from types import SimpleNamespace

    ops = operands if operands is not None else {
        "p1": {"value": 12, "source": "passage", "chunk_id": 7, "span": "nghỉ 12 ngày phép"},
        "q1": {"value": 7, "source": "question", "chunk_id": None, "span": "làm 7 năm"},
        "p2": {"value": 5, "source": "passage", "chunk_id": 7, "span": "mỗi 5 năm"},
        "p3": {"value": 1, "source": "passage", "chunk_id": 7, "span": "thêm một ngày"},
    }
    run = SimpleNamespace(tool="kb_calc", arguments={"expr": _STEP, "operands": ops},
                          result={"total": total, "formula": f"12 + ⌊7 ÷ 5⌋ × 1 = {total}"})
    return SimpleNamespace(results=[*before, run],
                           evidence={7: _RULE} if evidence is None else evidence, asked=asked)


def _calc_ungrounded(answer: str, plan) -> tuple[str, ...]:
    return grounding.ungrounded_numbers(answer, _RULE, tool_numbers=grounding.from_plan(plan),
                                        question=_ASKED)


class TestKbCalcOperandProvenance:
    """RED when the operand check or the recompute is reverted: a kb_calc total has
    no numeric top-level argument, so without them it would ground vacuously."""

    def test_a_proven_step_rule_grounds_its_total(self):
        numbers = grounding.from_plan(_calc_plan())
        assert numbers[0].calc_reject == ""
        assert _calc_ungrounded("Anh chị được 13 ngày phép.", _calc_plan()) == ()

    def test_a_number_word_reads_as_its_value(self):
        from services.runtime.ai import kb_number_operands as ops

        assert "1" in ops.readable_values("cộng thêm một ngày")
        assert "1" not in ops.readable_values("một số nhân viên"), "a determiner is no count"

    def test_a_fragment_of_a_decimal_is_not_a_value_the_span_states(self):
        """The re-check reads a span with the menu's own occurrence rule, so "5"
        cannot be proven by "hệ số 1,5" even if an operand claimed it."""
        from services.runtime.ai import kb_number_operands as ops

        assert ops.readable_values("hệ số 1,5 trên 40 điểm") == {"40"}
        args = {"expr": {"op": "+", "args": [{"ref": "p1"}, {"ref": "p2"}]}, "operands": {
            "p1": {"value": 5, "source": "passage", "chunk_id": 7, "span": "hệ số 1,5"},
            "p2": {"value": 12, "source": "passage", "chunk_id": 7, "span": "12"}}}
        assert ops.calc_verdict(args, 17, evidence={7: "hệ số 1,5 và 12"}, question="",
                                lookups=()) == ops.REJECT_VALUE

    def test_a_span_absent_from_its_chunk_is_rejected(self):
        plan = _calc_plan(operands={
            "p1": {"value": 15, "source": "passage", "chunk_id": 7, "span": "nghỉ 15 ngày"},
            "q1": {"value": 7, "source": "question", "chunk_id": None, "span": "làm 7 năm"},
            "p2": {"value": 5, "source": "passage", "chunk_id": 7, "span": "mỗi 5 năm"},
            "p3": {"value": 1, "source": "passage", "chunk_id": 7, "span": "thêm một ngày"},
        }, total=16)
        assert grounding.from_plan(plan)[0].calc_reject == "operand_span_not_in_source"
        assert _calc_ungrounded("Anh chị được 16 ngày phép.", plan) == ("16",)

    def test_a_chunk_that_was_not_admitted_proves_nothing(self):
        plan = _calc_plan(evidence={8: _RULE})
        assert grounding.from_plan(plan)[0].calc_reject == "operand_span_not_in_source"

    def test_a_span_that_does_not_state_the_value_is_rejected(self):
        plan = _calc_plan()
        plan.results[-1].arguments["operands"]["p2"]["value"] = 6
        plan.results[-1].result["total"] = 13
        assert grounding.from_plan(plan)[0].calc_reject in (
            "operand_value_not_in_span", "total_does_not_recompute")
        plan.results[-1].arguments["operands"]["p2"]["span"] = "mỗi 5 năm"
        assert grounding.from_plan(plan)[0].calc_reject == "operand_value_not_in_span"

    def test_a_tampered_total_is_rejected(self):
        plan = _calc_plan(total=14)
        assert grounding.from_plan(plan)[0].calc_reject == "total_does_not_recompute"
        assert _calc_ungrounded("Anh chị được 14 ngày phép.", plan) == ("14",)

    def test_a_question_operand_must_be_in_the_question(self):
        plan = _calc_plan(asked="Tôi làm 9 năm thì được mấy ngày phép?")
        assert grounding.from_plan(plan)[0].calc_reject == "operand_span_not_in_source"

    def test_a_lookup_operand_needs_an_earlier_quotable_row(self):
        from types import SimpleNamespace

        expr = {"op": "*", "args": [{"ref": "t1"}, {"ref": "q1"}]}
        ops = {"t1": {"value": 150000, "source": "lookup", "chunk_id": None,
                      "span": "150.000"},
               "q1": {"value": 3, "source": "question", "chunk_id": None, "span": "3 ngày"}}
        calc = SimpleNamespace(tool="kb_calc", arguments={"expr": expr, "operands": ops},
                               result={"total": 450000, "formula": "150000 × 3 = 450000"})
        row = SimpleNamespace(tool="tbl_lookup", arguments={},
                              result={"value_num": 150000.0, "value_text": "150.000",
                                      "citation": _row_citation()})
        alone = SimpleNamespace(results=[calc], evidence={}, asked="đi 3 ngày")
        assert grounding.from_plan(alone)[0].calc_reject == "operand_span_not_in_source"
        after = SimpleNamespace(results=[row, calc], evidence={}, asked="đi 3 ngày")
        assert grounding.from_plan(after)[-1].calc_reject == ""

    def test_a_kb_calc_number_without_a_verdict_grounds_nothing(self):
        bare = grounding.ToolNumber(tool="kb_calc", field_name="total", value=13,
                                    arguments={"expr": _STEP})
        assert grounding.tool_claims([bare], passage_claims=set()) == set()

    def test_the_block_labels_each_input_by_its_proven_source(self):
        block = grounding.calculation_block(_calc_plan(), source=_RULE, question=_ASKED)
        assert block is not None and block.startswith(grounding.CALC_BLOCK_HEADER)
        assert "12 + ⌊7 ÷ 5⌋ × 1 = 13" in block
        assert f"7 ({grounding.SOURCE_ASKED})" in block
        assert f"12 ({grounding.SOURCE_PASSAGE})" in block
        assert "= 13 = 13" not in block, "the total is printed once"

    def test_a_rejected_kb_calc_builds_no_block(self):
        assert grounding.calculation_block(_calc_plan(total=14), source=_RULE,
                                           question=_ASKED) is None


# ══════════════════════════════════════════════════════════════════════════════
# #2835 (V) — list numbering is layout on the SOURCE side too
# ══════════════════════════════════════════════════════════════════════════════

#: The RC s4 shape: three numbered items; the figures are 6, 9 and 11, and the "3."
#: is only the number of the third item.
_NUMBERED = ("Điều 2. Nhân viên nam có vợ sinh con\n"
             "1. Vợ sinh thường: nghỉ 6 ngày làm việc hưởng nguyên lương.\n"
             "2. Vợ sinh phẫu thuật: nghỉ 9 ngày làm việc hưởng nguyên lương.\n"
             "3. Vợ sinh đôi: nghỉ 11 ngày làm việc hưởng nguyên lương.")


class TestSourceListOrdinals:
    def test_a_source_ordinal_does_not_ground_a_derived_figure(self):
        """9 − 6 = 3 was "grounded" by the third item's number, not by any source."""
        assert grounding.ungrounded_numbers(
            "Sinh mổ được nghỉ nhiều hơn sinh thường 3 ngày", _NUMBERED) == ("3",)
        result = verify_answer(
            "Sinh mổ được nghỉ nhiều hơn sinh thường 3 ngày [c:1].", _hits(_NUMBERED))
        assert (result.ok, result.reason) == (False, REASON_UNGROUNDED_CLAIM)
        assert result.detail == ("3",)

    @pytest.mark.parametrize("ordinal", ["3.", "3)", "**3.", "  3."])
    def test_every_ordinal_shape_the_answer_side_strips_is_stripped(self, ordinal):
        source = f"Các bước:\n{ordinal} Nộp đơn cho quản lý trực tiếp."
        assert grounding.ungrounded_numbers("Cần 3 chữ ký", source) == ("3",)

    def test_the_figures_of_a_numbered_item_still_ground(self):
        assert grounding.ungrounded_numbers(
            "Vợ sinh phẫu thuật được nghỉ 9 ngày, sinh đôi 11 ngày", _NUMBERED) == ()
        assert verify_answer(
            "- Vợ sinh đôi: nghỉ 11 ngày làm việc hưởng nguyên lương [c:1].",
            _hits(_NUMBERED)).ok

    @pytest.mark.parametrize("label", ["Điều 3", "mục 3", "khoản 3", "Phụ lục 3"])
    def test_a_copied_reference_number_still_grounds(self, label):
        """A reference the passage WRITES ("Điều 3") is mid-line text, not numbering."""
        source = f"1. Hồ sơ nộp theo quy định tại {label} của quy chế này.\n2. Thời hạn 12 ngày."
        assert grounding.ungrounded_numbers(
            f"Hồ sơ nộp theo {label}, thời hạn 12 ngày", source) == ()

    def test_a_heading_number_at_line_start_after_its_label_still_grounds(self):
        assert grounding.ungrounded_numbers(
            "Theo Điều 3, nghỉ 12 ngày", "Điều 3. Nghỉ phép\n1. Được nghỉ 12 ngày.") == ()

    def test_a_mid_line_number_before_a_full_stop_is_not_an_ordinal(self):
        assert grounding.ungrounded_numbers(
            "Được nghỉ 12 ngày", "Số ngày nghỉ là 12. Áp dụng từ năm sau.") == ()

    def test_a_calculator_argument_is_not_grounded_by_a_source_ordinal(self):
        """The same passage set feeds ``tool_claims``: an ordinal must not make a
        ``tbl_rate_total`` argument look passage-grounded."""
        assert "3" not in grounding.passage_claim_set(_NUMBERED)
        assert {"6", "9", "11", "2"} <= grounding.passage_claim_set(_NUMBERED)

    def test_a_calculation_input_is_not_labelled_by_a_source_ordinal(self):
        """``calculation_block`` reads the same passage set: a quantity 3 that only the
        third item's number "states" leaves the input unlabelled ⇒ no block."""
        plan = TestTheCalculationBlockIsCodeBuilt()._plan(quantity=3)
        assert grounding.calculation_block(plan, source=_NUMBERED) is None
        assert grounding.calculation_block(plan, source="Đi công tác 3 ngày.") is not None

    def test_a_lead_in_figure_is_not_grounded_by_a_source_ordinal(self):
        """``kb_verify_leadin._grounded`` reads the same passage set too."""
        from services.runtime.ai import kb_verify_leadin as leadin

        items = ["- Vợ sinh thường: 6 ngày [c:1]", "- Vợ sinh phẫu thuật: 9 ngày [c:1]"]
        assert not leadin.is_list_lead_in("Có 3 trường hợp:", items,
                                          by_id={1: {"text": _NUMBERED}})
        assert leadin.is_list_lead_in("Có 3 trường hợp:", items,
                                      by_id={1: {"text": "Có 3 trường hợp. " + _NUMBERED}})
