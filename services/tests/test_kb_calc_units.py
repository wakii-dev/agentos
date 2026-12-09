"""#2867 — a ``kb_calc`` formula must not add figures of two different units.

Pure (no DB, no model). The claim layer (:func:`kb_number_operands.calc_verdict`)
proved every operand and re-computed the total, and ci still shipped
``12 + (1 + ⌊7 ÷ 5⌋) = 14`` "with sources": the tree is the model's. The unit check
is the third condition; these tests pin what it BLOCKS (two different known units in
one sum), what it only DOUBTS (an unknown unit, a product of two quantities) and
what it must leave alone.

Red-when-reverted map:

* ``TestTheCiRuns`` — drop ``unit_problem`` from ``calc_verdict`` and both ci totals
  ground again;
* ``TestTheUnitVocabularyIsClosed`` — read ANY word after a figure as a unit and
  "ở bậc 1 khi vào", "20 phần trăm", "thêm 1 lần" block correct formulas;
* ``TestKnownUnitsMustAgree`` — block only count-vs-quantity and ``12 ngày + 7 năm``
  ships;
* ``TestARateTimesItsBase`` — stop reading "đồng mỗi ngày" as a rate and every
  correct per-diem total carries a doubt;
* ``TestADoubtIsRecorded`` — return no doubts and an unchecked sum ships silently.

Fixtures are synthetic and PII-free.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_number_grounding as grounding
from services.runtime.ai import kb_number_operands as ops
from services.runtime.tools import kb_table_tools as kt

from ._kb_calc_display import calc_display_on  # noqa: F401 - fixture, collected by name

pytestmark = pytest.mark.usefixtures("calc_display_on")

#: Expression + operand spans verbatim from ``done.calc_runs`` of ci-agentos
#: (dev-c9b943f527d0, 08/12) for "làm 7 năm liên tục thì được bao nhiêu ngày phép";
#: the rule says 12 + 1 × ⌊7 ÷ 5⌋ = 13.
RULE = ("Nhân viên ký hợp đồng chính thức được nghỉ phép hằng năm 12 ngày làm việc "
        "mỗi năm. Số ngày phép được cộng thêm một ngày cho mỗi 5 năm làm việc liên "
        "tục, tính từ ngày vào làm chính thức.")
ASKED = "Nếu làm 7 năm liên tục thì được bao nhiêu ngày phép?"
OPERANDS = {
    "p1": {"value": 12, "source": "passage", "chunk_id": 7,
           "span": "chính thức được nghỉ phép hằng năm 12 ngày làm việc mỗi năm."},
    "p2": {"value": 1, "source": "passage", "chunk_id": 7,
           "span": "Số ngày phép được cộng thêm một ngày cho mỗi 5 năm làm việc"},
    "q1": {"value": 7, "source": "question", "chunk_id": None,
           "span": "Nếu làm 7 năm liên tục thì được bao"},
    "p3": {"value": 5, "source": "passage", "chunk_id": 7,
           "span": "phép được cộng thêm một ngày cho mỗi 5 năm làm việc liên tục, tính"},
}


def ref(name):
    return {"ref": name}


def node(op, *args):
    return {"op": op, "args": list(args)}


PERIODS = node("/", ref("q1"), ref("p3"))
CI_14 = node("+", ref("p1"), node("+", ref("p2"), node("floor", PERIODS)))
CI_13_4 = node("+", ref("p1"), PERIODS)
RIGHT = node("+", ref("p1"), node("*", ref("p2"), node("floor", PERIODS)))


def _plan(expr):
    args = {"expr": expr, "operands": OPERANDS}
    run = SimpleNamespace(tool="kb_calc", arguments=args, result=kt.kb_calc(**args))
    return SimpleNamespace(results=[run], evidence={7: RULE}, asked=ASKED)


def _operands(**spans):
    return {name: {"value": value, "span": span} for name, (value, span) in spans.items()}


class TestTheCiRuns:

    @pytest.mark.parametrize("expr, total", [(CI_14, "14"), (CI_13_4, "13.4")])
    def test_a_count_added_to_a_quantity_is_refused(self, expr, total):
        plan = _plan(expr)
        assert grounding.number_token(plan.results[0].result["total"]) == total
        assert grounding.from_plan(plan)[0].calc_reject == ops.REJECT_UNITS
        assert grounding.calculation_block(plan, source=RULE, question=ASKED) is None
        assert grounding.ungrounded_numbers(
            f"Anh chị được {total} ngày phép.", RULE,
            tool_numbers=grounding.from_plan(plan), question=ASKED), \
            "the refused total grounds nothing the composer might write"

    def test_the_count_times_the_step_is_still_computed(self):
        plan = _plan(RIGHT)
        assert grounding.from_plan(plan)[0].calc_reject == ""
        assert ops.unit_check(RIGHT, OPERANDS) == ("", ())
        block = grounding.calculation_block(plan, source=RULE, question=ASKED)
        assert block is not None and "= 13" in block

    def test_the_step_left_out_is_refused_even_when_the_number_is_right(self):
        """``12 + ⌊7 ÷ 5⌋`` is 13 only because the step happens to be one day: the
        formula adds a count of periods to days, so it goes back for repair."""
        short = node("+", ref("p1"), node("floor", PERIODS))
        assert ops.unit_problem(short, OPERANDS) == ops.REJECT_UNITS


class TestTheUnitVocabularyIsClosed:

    @pytest.mark.parametrize("span, value, unit", [
        ("nghỉ 12 ngày phép", 12, "ngày"), ("thêm một ngày", 1, "ngày"),
        ("12 Ngày", 12, "ngày"), ("01 ngày", 1, "ngày"), ("12 (mười hai) ngày", 12, "ngày"),
        ("mỗi 2 tuần", 2, "tuần"), ("sau 6 tháng", 6, "tháng"), ("làm 7 năm", 7, "năm"),
        ("8 giờ", 8, "giờ"),
        ("30.000 đồng", 30000, "đ"), ("30.000đ, mỗi ngày", 30000, "đ"),
        ("30.000 VNĐ", 30000, "đ"), ("30.000VND", 30000, "đ"), ("30.000 vnd", 30000, "đ"),
        ("cộng thêm 20%", 20, ""), ("thêm 20 phần trăm", 20, ""), ("thêm 1 lần", 1, ""),
        # a rate: "<unit> mỗi/một/trên <unit>" and "<unit>/<unit>"
        ("170.000 đồng mỗi ngày", 170000, "đ/ngày"), ("30.000đ mỗi ngày", 30000, "đ/ngày"),
        ("50.000 đồng một giờ", 50000, "đ/giờ"), ("2.000.000 VNĐ trên tháng", 2000000, "đ/tháng"),
        ("30.000 đồng/ngày", 30000, "đ/ngày"), ("8 giờ/ngày", 8, "giờ/ngày"),
        ("12 ngày mỗi năm", 12, "ngày/năm"),
        # … but only two LISTED units make a rate
        ("12 ngày làm việc mỗi năm", 12, "ngày"), ("một ngày cho mỗi 5 năm", 1, "ngày"),
        ("500.000 đồng mỗi lần", 500000, "đ"), ("3 ngày một cách", 3, "ngày"),
        # a word that is not a unit is no unit
        ("ở bậc 1 khi vào", 1, None), ("nghỉ 4 rồi", 4, None), ("50 phần", 50, None),
        ("nghỉ 30 được", 30, None), ("là 12, cộng", 12, None), ("năm thứ 7", 7, None), ("mười hai ngày", 12, None),
        # one value, two units in the span ⇒ no single answer
        ("5 năm và 5 ngày", 5, None)])
    def test_a_unit_is_a_listed_word_right_after_the_figure(self, span, value, unit):
        assert ops.operand_unit({"value": value, "span": span}) == unit

    def test_every_spelling_of_the_currency_is_one_unit(self):
        """đồng ÷ VNĐ is a pure count (a number of times), so it scales, not adds."""
        expr = node("+", node("*", node("/", ref("a"), ref("b")), ref("c")), ref("d"))
        operands = _operands(a=(600000, "600.000 đồng"), b=(30000, "30.000 VNĐ"),
                             c=(1, "một ngày"), d=(2, "2 ngày"))
        assert ops.unit_check(expr, operands) == ("", ())

    @pytest.mark.parametrize("expr, operands", [
        # a level is not measured in "khi": 1 + ⌊7 ÷ 3⌋ is a doubt, not a block
        (node("+", ref("a"), node("floor", node("/", ref("q"), ref("c")))),
         _operands(a=(1, "ở bậc 1 khi vào"), q=(7, "làm 7 năm"), c=(3, "mỗi 3 năm"))),
        # "phần trăm" is the percent sign written out
        (node("%", ref("b"), node("+", ref("p"), ref("t"))),
         _operands(b=(200000, "200.000 đồng"), p=(100, "100%"), t=(20, "thêm 20 phần trăm"))),
        # a count of times adds to a count
        (node("+", node("floor", node("/", ref("q"), ref("c"))), ref("o")),
         _operands(q=(7, "làm 7 năm"), c=(2, "mỗi 2 năm"), o=(1, "thêm 1 lần"))),
    ])
    def test_a_word_outside_the_vocabulary_never_blocks(self, expr, operands):
        assert ops.unit_problem(expr, operands) == ""


class TestKnownUnitsMustAgree:

    @pytest.mark.parametrize("expr, operands", [
        (node("+", ref("a"), ref("q")),
         _operands(a=(12, "12 ngày làm việc"), q=(7, "làm 7 năm liên"))),
        (node("-", ref("a"), ref("b")),
         _operands(a=(500000, "500.000 đồng"), b=(2, "2 ngày"))),
        (node("+", ref("a"), ref("p")),
         _operands(a=(12, "12 ngày"), p=(20, "thêm 20%"))),
        (node("+", ref("a"), node("floor", node("/", ref("q"), ref("c"))), ref("c")),
         _operands(a=(12, "12 ngày"), q=(7, "làm 7 năm"), c=(5, "mỗi 5 năm"))),
    ])
    def test_two_different_known_units_in_one_sum_are_refused(self, expr, operands):
        assert ops.unit_check(expr, operands) == (ops.REJECT_UNITS, ())

    @pytest.mark.parametrize("expr, operands", [
        (node("-", ref("a"), ref("b")),
         _operands(a=(16, "được nghỉ 16 ngày"), b=(11, "được nghỉ 11 ngày"))),
        (node("+", ref("a"), node("%", ref("a"), ref("b"))),
         _operands(a=(200000, "200.000 đồng"), b=(20, "thêm 20%"))),
        (node("+", ref("a"), ref("b")), _operands(a=(8, "8%"), b=(1, "đóng 1% BHTN"))),
        (node("+", node("*", node("/", ref("d"), ref("s")), ref("w")), ref("x")),
         _operands(d=(20, "làm 20 ngày"), s=(26, "26 ngày công"),
                   w=(10000000, "10.000.000 đồng"), x=(500000, "500.000 đồng"))),
    ])
    def test_a_sum_of_one_unit_passes_without_a_doubt(self, expr, operands):
        assert ops.unit_check(expr, operands) == ("", ())


class TestARateTimesItsBase:
    """A per-day amount × days is an amount — KNOWN, so a correct per-diem total
    records no doubt (RED when ``claim_unit`` stops reading the rate: every such
    turn would carry ``unit_product``)."""

    PER_DIEM = _operands(r=(170000, "170.000 đồng mỗi ngày"), d=(3, "đi 3 ngày"),
                         f=(50000, "50.000 đồng"), y=(2, "2 năm"),
                         b=(600000, "600.000 đồng"))

    @pytest.mark.parametrize("expr", [
        node("*", ref("r"), ref("d")),
        node("+", node("*", ref("r"), ref("d")), ref("f")),
        node("+", ref("f"), node("*", ref("d"), ref("r"))),
        # budget ÷ rate = days, minus days already used
        node("-", node("/", ref("b"), ref("r")), ref("d")),
        node("+", ref("r"), node("%", ref("r"), node("/", ref("d"), ref("d")))),
    ])
    def test_it_is_checked_without_a_doubt(self, expr):
        assert ops.unit_check(expr, self.PER_DIEM) == ("", ())

    def test_the_rate_times_its_base_added_to_another_unit_is_refused(self):
        expr = node("+", node("*", ref("r"), ref("d")), ref("d"))
        assert ops.unit_check(expr, self.PER_DIEM) == (ops.REJECT_UNITS, ())

    def test_the_rate_times_a_wrong_unit_is_a_doubt_once_it_is_added(self):
        wrong = node("*", ref("r"), ref("y"))
        assert ops.unit_check(wrong, self.PER_DIEM) == ("", ()), "no sum, nothing to judge"
        assert ops.unit_check(node("+", wrong, ref("f")), self.PER_DIEM) == (
            "", (ops.DOUBT_PRODUCT,))

    def test_a_rate_beside_its_own_amount_is_a_doubt_not_a_block(self):
        """ "170.000 đồng mỗi ngày + 50.000 đồng": the second may be per day too."""
        assert ops.unit_check(node("+", ref("r"), ref("f")), self.PER_DIEM) == (
            "", (ops.DOUBT_RATE,))
        assert ops.unit_check(node("+", ref("r"), ref("d")), self.PER_DIEM) == (
            ops.REJECT_UNITS, ())

    def test_a_base_written_as_a_yearly_rate_still_refuses_the_ci_formula(self):
        operands = _operands(a=(12, "12 ngày mỗi năm"), b=(1, "một ngày cho"),
                             q=(7, "làm 7 năm"), c=(5, "mỗi 5 năm"))
        periods = node("/", ref("q"), ref("c"))
        assert ops.unit_problem(node("+", ref("a"), periods), operands) == ops.REJECT_UNITS
        assert ops.unit_check(
            node("+", ref("a"), node("*", ref("b"), node("floor", periods))), operands) == (
            "", (ops.DOUBT_RATE,))


class TestADoubtIsRecorded:

    @pytest.mark.parametrize("expr, operands, doubts", [
        (node("+", ref("a"), node("/", ref("q"), ref("c"))),
         _operands(a=(12, "là 12, mỗi"), q=(7, "làm 7 năm"), c=(5, "mỗi 5 năm")),
         (ops.DOUBT_UNREADABLE,)),
        (node("-", ref("a"), ref("b")),
         _operands(a=(15, "15 ngày"), b=(4, "nghỉ 4 rồi")), (ops.DOUBT_UNREADABLE,)),
        # a product the algebra cannot name is a doubt only once it is an addend
        (node("*", ref("a"), ref("b")),
         _operands(a=(170000, "170.000 đồng"), b=(3, "đi 3 ngày")), ()),
        (node("+", ref("a"), node("*", ref("b"), ref("q"))),
         _operands(a=(12, "12 ngày"), b=(1, "một ngày cho"), q=(7, "làm 7 năm")),
         (ops.DOUBT_PRODUCT,)),
    ])
    def test_what_cannot_be_judged_is_named_not_blocked(self, expr, operands, doubts):
        assert ops.unit_check(expr, operands) == ("", tuple(sorted(doubts)))

    def test_a_refused_formula_reports_no_doubt(self):
        assert ops.unit_check(CI_14, OPERANDS) == (ops.REJECT_UNITS, ())
