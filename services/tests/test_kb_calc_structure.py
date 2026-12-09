"""#2871 — a ``kb_calc`` formula must have the structure the quoted text states.

Pure (no DB, no model). After #2867 the claim layer proved the operands, the units
of every sum and the total, and ci (dev-6fca793a81e9, 09/12) still built
``7 ÷ 5 = 1.4 lần`` for "làm 7 năm được mấy ngày phép"; ``12 + 1 × (7 ÷ 5) = 13.4``
and ``12 − 1 × ⌊7 ÷ 5⌋ = 11`` are unit-consistent too. These tests pin what the
structure check BLOCKS (certain), what it only DOUBTS, and what it leaves alone.

Red-when-reverted map (drop ``structure_check`` from ``calc_verdict``):

* ``TestTheCiShapes`` — the three wrong totals ground again;
* ``TestWholePeriods`` / ``TestDirection`` / ``TestTheAskedUnit`` — one rule each;
* ``TestNothingCorrectIsBlocked`` — over-blocking: the rule's own formula, per-diem
  totals, a percent uplift and the formulas ci shipped correctly on 09/12;
* ``TestADoubtWithholdsTheTotal`` — admit a doubted formula again and
  ``12 + 1 × 7 = 19`` is shown;
* ``TestThePlannerNudge`` — the repair hints (certain rejects only).

Showing a total is switched off by default (owner 2026-12-09); the ``_calc_display_on``
fixture turns it on here, because these tests pin the judge and the block behind it.

Fixtures are synthetic and PII-free.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_calc as answer_calc
from services.runtime.ai import kb_calc_structure as structure
from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_number_operands as ops
from services.runtime.tools import kb_table_tools as kt

from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

pytestmark = pytest.mark.usefixtures("calc_display_on")

RULE = ("Nhân viên ký hợp đồng chính thức được nghỉ phép hằng năm 12 ngày làm việc "
        "mỗi năm. Số ngày phép được cộng thêm một ngày cho mỗi 5 năm làm việc liên "
        "tục, tính từ ngày vào làm chính thức.")
ASKED = "Nhân viên làm 7 năm liên tục thì được nghỉ phép hằng năm bao nhiêu ngày?"
#: Operand spans verbatim from ``done.calc_runs`` of ci-agentos (08–09/12).
OPERANDS = {
    "p1": {"value": 12, "source": "passage", "chunk_id": 7,
           "span": "chính thức được nghỉ phép hằng năm 12 ngày làm việc mỗi năm."},
    "p2": {"value": 1, "source": "passage", "chunk_id": 7,
           "span": "Số ngày phép được cộng thêm một ngày cho mỗi 5 năm làm việc"},
    "q1": {"value": 7, "source": "question", "chunk_id": None,
           "span": "Nhân viên làm 7 năm liên tục thì được nghỉ"},
    "p3": {"value": 5, "source": "passage", "chunk_id": 7,
           "span": "phép được cộng thêm một ngày cho mỗi 5 năm làm việc liên tục, tính"},
}


def ref(name):
    return {"ref": name}


def node(op, *args):
    return {"op": op, "args": list(args)}


PERIODS = node("/", ref("q1"), ref("p3"))
WHOLE = node("floor", PERIODS)
RIGHT = node("+", ref("p1"), node("*", ref("p2"), WHOLE))
CI_RATIO = PERIODS                                                  # 7 ÷ 5 = 1.4 lần
NO_FLOOR = node("+", ref("p1"), node("*", ref("p2"), PERIODS))      # 13.4
WRONG_SIGN = node("-", ref("p1"), node("*", ref("p2"), WHOLE))      # 11


def _plan(expr, operands=OPERANDS, *, asked=ASKED, evidence=RULE):
    args = {"expr": expr, "operands": operands}
    run = SimpleNamespace(tool="kb_calc", arguments=args, result=kt.kb_calc(**args))
    return SimpleNamespace(results=[run], evidence={7: evidence}, asked=asked)


def _operands(**spans):
    return {name: {"value": value, "source": "passage", "chunk_id": 7, "span": span}
            for name, (value, span) in spans.items()}


def _check(expr, operands, asked=""):
    return structure.structure_check(expr, operands, asked)


class TestTheCiShapes:

    @pytest.mark.parametrize("expr, total, reason", [
        (CI_RATIO, "1.4", ops.REJECT_STEPS),
        (NO_FLOOR, "13.4", ops.REJECT_STEPS),
        (WRONG_SIGN, "11", ops.REJECT_SIGN)])
    def test_a_formula_that_is_not_the_rules_is_refused(self, expr, total, reason):
        plan = _plan(expr)
        assert grounding.number_token(plan.results[0].result["total"]) == total
        assert ops.unit_problem(expr, OPERANDS) == "", "the unit check alone lets it through"
        assert grounding.from_plan(plan)[0].calc_reject == reason
        assert grounding.calculation_block(plan, source=RULE, question=ASKED) is None
        assert grounding.ungrounded_numbers(
            f"Anh chị được {total} ngày phép.", RULE,
            tool_numbers=grounding.from_plan(plan), question=ASKED), \
            "the refused total grounds nothing the composer might write"

    def test_a_whole_count_of_periods_is_not_days_either(self):
        """``⌊7 ÷ 5⌋ = 1 lần`` when days are asked: a count, not the quantity."""
        plan = _plan(WHOLE)
        assert grounding.from_plan(plan)[0].calc_reject == ops.REJECT_ASKED_UNIT
        assert grounding.calculation_block(plan, source=RULE, question=ASKED) is None

    def test_the_rules_own_formula_ships(self):
        plan = _plan(RIGHT)
        assert grounding.from_plan(plan)[0].calc_reject == ""
        assert _check(RIGHT, OPERANDS, ASKED) == ("", ())
        block = grounding.calculation_block(plan, source=RULE, question=ASKED)
        assert block is not None and "12 + (1 × ⌊7 ÷ 5⌋) = 13" in block


class TestWholePeriods:

    @pytest.mark.parametrize("step", [
        "cho mỗi 5 năm làm việc", "cứ đủ 5 năm công tác", "cứ 5 năm", "làm đủ 5 năm",
        "mỗi 05 năm", "trọn 5 năm"])
    def test_a_step_word_before_the_divisor_makes_the_count_whole(self, step):
        operands = _operands(q=(7, "làm 7 năm"), s=(5, step))
        assert _check(node("/", ref("q"), ref("s")), operands)[0] == ops.REJECT_STEPS
        assert _check(node("floor", node("/", ref("q"), ref("s"))), operands) == ("", ())

    def test_a_whole_quotient_needs_no_floor(self):
        operands = _operands(q=(10, "làm 10 năm"), s=(5, "cho mỗi 5 năm"))
        assert _check(node("/", ref("q"), ref("s")), operands) == ("", ())

    def test_the_floor_must_sit_on_the_quotient(self):
        """``⌊12 + 1 × (7 ÷ 5)⌋`` is 13 only because the step is one day (a 3-day
        step gives ⌊16.2⌋ = 16, the rule 15): the floor belongs on the count."""
        late = node("floor", node("+", ref("p1"), node("*", ref("p2"), PERIODS)))
        assert _check(late, OPERANDS)[0] == ops.REJECT_STEPS

    @pytest.mark.parametrize("operands", [
        # no step word: an honest ratio of two same-unit figures ("gấp mấy lần")
        _operands(q=(7, "làm 7 năm"), s=(5, "so với 5 năm trước")),
        # a step word, but the dividend's unit is unreadable
        _operands(q=(7, "thâm niên 7"), s=(5, "cho mỗi 5 năm"))])
    def test_without_both_proofs_a_fraction_is_only_a_doubt(self, operands):
        assert _check(node("/", ref("q"), ref("s")), operands) == ("", (ops.DOUBT_FRACTION,))

    def test_an_amount_over_a_duration_is_a_rate_not_a_count(self):
        """100.000 đồng ÷ "mỗi 3 giờ" is a rate; a fractional rate is no offence."""
        operands = _operands(a=(100000, "100.000 đồng"), s=(3, "cho mỗi 3 giờ"))
        assert _check(node("/", ref("a"), ref("s")), operands) == ("", (ops.DOUBT_FRACTION,))
        even = _operands(a=(90000, "90.000 đồng"), s=(3, "cho mỗi 3 giờ"))
        assert _check(node("/", ref("a"), ref("s")), even) == ("", ())

    def test_two_occurrences_that_disagree_are_not_a_step(self):
        operands = _operands(q=(7, "làm 7 năm"), s=(5, "mỗi 5 năm hoặc sau 5 năm"))
        assert not structure.is_step(ref("s"), operands)
        assert _check(node("/", ref("q"), ref("s")), operands) == ("", (ops.DOUBT_FRACTION,))


class TestDirection:

    def test_an_accrued_increment_is_never_subtracted(self):
        assert _check(WRONG_SIGN, OPERANDS)[0] == ops.REJECT_SIGN

    def test_subtracting_from_another_increment_is_a_difference(self):
        """"tăng 3 ngày mỗi 5 năm" − "tăng 1 ngày mỗi 5 năm": both are increments."""
        operands = _operands(a=(3, "được tăng 3 ngày"), b=(1, "cộng thêm 1 ngày"),
                             q=(10, "làm 10 năm"), s=(5, "cho mỗi 5 năm"))
        count = node("floor", node("/", ref("q"), ref("s")))
        expr = node("-", node("*", ref("a"), count), node("*", ref("b"), count))
        assert _check(expr, operands) == ("", ())

    def test_an_unaccrued_increment_subtracted_is_only_a_doubt(self):
        """"16 − thêm 3" can be an honest inverse question (the level before the
        uplift) — shipped, counted."""
        operands = _operands(a=(16, "được 16 ngày"), b=(3, "được cộng thêm 3 ngày"))
        assert _check(node("-", ref("a"), ref("b")), operands) == ("", (ops.DOUBT_SIGN,))

    def test_a_deduction_added_to_a_plain_figure_is_a_doubt(self):
        operands = _operands(a=(12, "được 12 ngày"), b=(2, "bị trừ 2 ngày"))
        assert _check(node("+", ref("a"), ref("b")), operands) == ("", (ops.DOUBT_SIGN,))
        assert _check(node("-", ref("a"), ref("b")), operands) == ("", ())

    def test_a_sum_of_deductions_is_a_total_of_deductions(self):
        operands = _operands(a=(10, "khấu trừ 10%"), b=(5, "giảm 5%"))
        assert _check(node("+", ref("a"), ref("b")), operands) == ("", ())

    def test_the_word_must_introduce_that_figure(self):
        """p3's span holds "cộng thêm" too, but it introduces "một ngày", not 5."""
        assert structure._direction(ref("p3"), OPERANDS) is None
        assert structure._direction(ref("p2"), OPERANDS) == structure.UP
        other = _operands(x=(2, "ngoại trừ 2 ngày lễ"))
        assert structure._direction(ref("x"), other) is None


class TestTheAskedUnit:

    @pytest.mark.parametrize("question, units", [
        ("làm 7 năm được mấy ngày phép năm", ["ngày"]),
        ("được bao nhiêu ngày phép?", ["ngày"]),
        ("tổng cộng được bao nhiêu?", [None]),
        ("được bao nhiêu tiền", [None]),
        ("gấp mấy lần mức cũ", [ops.UNIT_COUNT]),
        ("phụ cấp bao nhiêu đồng một tháng", ["đ/tháng"]),
        ("làm mấy năm thì được mấy ngày", ["năm", "ngày"]),
        ("làm 7 năm", [])])
    def test_the_unit_after_each_interrogative(self, question, units):
        assert structure.asked_units(question) == units

    def test_a_ratio_answers_a_how_many_times_question(self):
        operands = _operands(a=(600000, "600.000 đồng"), b=(200000, "200.000 đồng"))
        expr = node("/", ref("a"), ref("b"))
        assert _check(expr, operands, "mức mới gấp mấy lần mức cũ") == ("", ())
        assert _check(expr, operands, "được thêm bao nhiêu ngày")[0] == ops.REJECT_ASKED_UNIT

    @pytest.mark.parametrize("asked", [
        "được bao nhiêu?",                       # no unit asked
        "mấy ngày nay ốm thì được bao nhiêu",    # one interrogative without a unit
        "phụ cấp bao nhiêu đồng một tháng",      # a rate asked, an amount computed
        "làm mấy năm thì được bao nhiêu đồng"])  # one of the asked units matches
    def test_only_a_certain_mismatch_blocks(self, asked):
        operands = _operands(a=(170000, "170.000 đồng mỗi ngày"), b=(3, "3 ngày"))
        assert _check(node("*", ref("a"), ref("b")), operands, asked) == ("", ())


class TestNothingCorrectIsBlocked:

    def test_a_per_diem_total(self):
        operands = _operands(r=(170000, "170.000 đồng mỗi ngày"), d=(3, "đi 3 ngày"),
                             f=(200000, "phụ cấp 200.000 đồng"))
        expr = node("+", node("*", ref("r"), ref("d")), ref("f"))
        assert ops.unit_check(expr, operands) == ("", ())
        assert _check(expr, operands, "tổng cộng được bao nhiêu đồng?") == ("", ())

    def test_a_percent_uplift(self):
        operands = _operands(b=(310000, "310.000 đồng"), p=(30, "được tăng 30%"))
        expr = node("+", ref("b"), node("%", ref("b"), ref("p")))
        assert _check(expr, operands, "được bao nhiêu đồng") == ("", ())
        assert _check(node("-", ref("b"), node("%", ref("b"), ref("p"))), operands) \
            == ("", (ops.DOUBT_SIGN,))

    @pytest.mark.parametrize("expr, operands, asked", [
        # the kb_calc formulas ci shipped correctly on 09/12 (multiturn-1209)
        (node("+", ref("a"), ref("b")),
         _operands(a=(13, "| Dưới 5 năm | 13 ngày |"),
                   b=(3, "Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm so với")),
         "Nhân viên Khối Draco làm được 2 năm thì có mấy ngày phép năm?"),
        (node("*", ref("a"), ref("b")),
         _operands(a=(2, "Nếu nhân viên nữ sinh con hai lần thì tổng cộng được công"),
                   b=(3200000, "3. Công ty hỗ trợ nhân viên nữ 3.200.000 đồng cho mỗi lần sinh.")),
         "Nếu nhân viên nữ sinh con hai lần thì tổng cộng được công ty hỗ trợ bao nhiêu?"),
        (node("floor", ref("a")),
         _operands(a=(520000, "| Khối Vega (văn phòng) | 520.000 đồng/tháng | 20.000 đồng/ngày")),
         "Phụ cấp đi lại của Khối Vega là bao nhiêu một tháng?")])
    def test_what_ci_shipped_correctly_still_ships(self, expr, operands, asked):
        assert _check(expr, operands, asked) == ("", ())


class TestADoubtWithholdsTheTotal:
    """Decision on !1258: unsure ⇒ the number is not shown (and the kind is kept)."""

    def test_a_structure_doubt_is_a_verdict_and_reaches_the_turn(self):
        operands = _operands(a=(16, "được 16 ngày"), b=(3, "được cộng thêm 3 ngày"))
        evidence = "được 16 ngày, được cộng thêm 3 ngày"
        asked = "mức trước khi cộng là bao nhiêu ngày"
        plan = _plan(node("-", ref("a"), ref("b")), operands, asked=asked, evidence=evidence)
        turn = SimpleNamespace(**{grounding.TURN_ATTR: plan})
        assert grounding.from_plan(plan)[0].calc_reject == f"{ops.REJECT_DOUBT}:{ops.DOUBT_SIGN}"
        assert grounding.calculation_block(plan, source=evidence, question=asked) is None
        assert answer_calc.unit_doubts(turn) == (ops.DOUBT_SIGN,)

    def test_the_period_division_left_out_is_not_shown(self):
        """``12 + 1 × 7 = 19``: unit-consistent as far as the algebra can tell."""
        expr = node("+", ref("p1"), node("*", ref("p2"), ref("q1")))
        plan = _plan(expr)
        assert plan.results[0].result["total"] == 19
        assert grounding.from_plan(plan)[0].calc_reject == \
            f"{ops.REJECT_DOUBT}:{ops.DOUBT_PRODUCT}"
        assert grounding.calculation_block(plan, source=RULE, question=ASKED) is None

    @pytest.mark.parametrize("text, kinds", [
        (f"{ops.REJECT_DOUBT}:{ops.DOUBT_PRODUCT}", (ops.DOUBT_PRODUCT,)),
        (f"{ops.REJECT_DOUBT}:{ops.DOUBT_UNREADABLE},{ops.DOUBT_PRODUCT}",
         (ops.DOUBT_PRODUCT, ops.DOUBT_UNREADABLE)),
        (f"lỗi khác có chữ {ops.REJECT_DOUBT}:{ops.DOUBT_PRODUCT}", ()),
        (f"{ops.REJECT_DOUBT}:made_up", ()), (ops.REJECT_UNITS, ()), ("", ()), (None, ())])
    def test_the_kinds_are_read_back_from_the_verdict(self, text, kinds):
        assert ops.doubt_kinds(text) == kinds

    @pytest.mark.parametrize("expr, operands, evidence, asked, shown", [
        (node("+", node("*", ref("r"), ref("d")), ref("f")),
         _operands(r=(170000, "170.000 đồng mỗi ngày"), d=(3, "đi 3 ngày"),
                   f=(200000, "phụ cấp 200.000 đồng")),
         "170.000 đồng mỗi ngày, đi 3 ngày, phụ cấp 200.000 đồng",
         "tổng cộng được bao nhiêu đồng?", "= 710000"),
        (node("+", ref("b"), node("%", ref("b"), ref("p"))),
         _operands(b=(310000, "310.000 đồng"), p=(30, "được tăng 30%")),
         "310.000 đồng, được tăng 30%", "được bao nhiêu đồng", "= 403000")])
    def test_a_fully_checked_total_is_still_shown(self, expr, operands, evidence, asked,
                                                  shown):
        plan = _plan(expr, operands, asked=asked, evidence=evidence)
        assert grounding.from_plan(plan)[0].calc_reject == ""
        block = grounding.calculation_block(plan, source=evidence, question=asked)
        assert block is not None and shown in block


class TestThePlannerNudge:

    @pytest.mark.parametrize("reason", [
        ops.REJECT_UNITS, ops.REJECT_STEPS, ops.REJECT_SIGN, ops.REJECT_ASKED_UNIT])
    def test_a_structural_reject_says_what_to_change(self, reason):
        hint = ops.repair_hint(reason)
        assert hint.startswith(reason) and len(hint) > len(reason)

    @pytest.mark.parametrize("kind", ops.DOUBT_KINDS)
    def test_a_doubt_is_never_turned_into_a_hint(self, kind):
        """A hint written from a doubt ("dùng floor") produced ``12 × ⌊7 ÷ 12⌋ = 0``,
        which every check admits (review of !1258) ⇒ no repair turn for a doubt."""
        assert ops.repair_hint(f"{ops.REJECT_DOUBT}:{kind}") == ""
        assert "floor" not in " ".join(
            text for key, text in ops._HINTS.items() if key != ops.REJECT_STEPS)

    def test_other_reasons_and_no_reject_are_untouched(self):
        assert ops.repair_hint("") == ""
        assert ops.repair_hint(ops.REJECT_SPAN) == ops.REJECT_SPAN
