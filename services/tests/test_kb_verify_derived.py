"""#2884 — a computed figure in a composed answer is dropped (+ gap line), not held.

Pure logic (no DB, no model). The drafts below are the ci turns measured 09/12 on
image dev-c37553317b0f (golden ``kb_multiturn_context``): the verified prefix is
the ``stream_text`` the runner recorded, the last sentence is rebuilt from the
verifier's own log line (``detail`` = the ungrounded figures, the salvage's
80-char quote of the refused sentence) — the full draft is not persisted (R-7:
no answer text in ``kb_message``).

Groups that must go RED when the fix is reverted:

1. ``TestDerivedFigures`` — the classifier (module removed ⇒ ImportError);
2. ``TestComputedTailIsCut`` — the three measured turns (+ the persona-address
   shape "anh chị được 18 ngày") ship the proven prefix, no computed figure;
3. ``TestGapLineIsSaid`` — ``calc_part(derived=True)`` says "chưa tính được";
4. ``TestMustRefuse`` — the independent review's counterexamples (!1261, Fable):
   each stays held; red when the tail-cut rules or the chị/chỉ fix are reverted.

    .venv/bin/python -m pytest --noconftest -q services/tests/test_kb_verify_derived.py
"""
from __future__ import annotations

import unicodedata

import pytest

from services.runtime.ai import kb_answer_calc as calc_mod
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_verify_salvage as salvage_mod
from services.runtime.ai.kb_answer_verify import REASON_UNGROUNDED_CLAIM, verify_answer

# The [GOLDEN MT] passages (services/tests/fixtures/kb_multiturn_context/documents).
_LEAVE_TABLE = (
    "Điều 1. Số ngày phép năm theo thâm niên. | Thâm niên | Số ngày phép năm | "
    "| Dưới 5 năm | 13 ngày | | Từ đủ 5 năm đến dưới 10 năm | 15 ngày | "
    "| Từ đủ 10 năm đến dưới 15 năm | 17 ngày | | Từ đủ 15 năm trở lên | 19 ngày |")
_LEAVE_SPECIAL = (
    "Điều 2. Trường hợp riêng. 1. Nhân viên Khối Draco (kho vận) được cộng thêm 3 "
    "ngày phép mỗi năm so với bảng tại Điều 1. 2. Nhân viên đang thử việc không có "
    "phép năm.")
_COMMUTE = (
    "Điều 1. Mức phụ cấp đi lại. | Khối Orion (cửa hàng) | 780.000 đồng/tháng | "
    "30.000 đồng/ngày công | Điều 2. Cách tính. 1. Nhân viên có đủ 26 ngày công "
    "trong tháng được hưởng mức tháng. 2. Nhân viên có dưới 26 ngày công trong "
    "tháng được hưởng mức theo ngày công nhân với số ngày công thực tế.")

_LEAVE_HITS = [{"chunk_id": 5040, "text": _LEAVE_TABLE},
               {"chunk_id": 5041, "text": _LEAVE_SPECIAL}]
_COMMUTE_HITS = [{"chunk_id": 5045, "text": _COMMUTE}]

# mt_switch_unit_03 t1 — log: detail=('18', '7'), 5/5 verify_failed.
_Q_SWITCH = "Nhân viên Khối Draco làm 7 năm được bao nhiêu ngày phép năm?"
_D_SWITCH = (
    "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép "
    "năm [c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi "
    "năm so với bảng tại Điều 1 [c:5041].\n"
    "Vì vậy, nhân viên Khối Draco làm 7 năm được 18 ngày phép năm [c:5040][c:5041].")

# mt_calc_prior_05 t1 — log: detail=('4',), refused_dependency on
# "- Như vậy, nhân viên có thâm niên từ đủ 10 năm được thêm 4 ngày phép so với nhân…"
_Q_DIFF = ("Khi nhân viên có thâm niên làm đủ 10 năm thì được thêm bao nhiêu ngày "
           "phép so với nhân viên có thâm niên 4 năm?")
_D_DIFF = (
    "Nhân viên có thâm niên dưới 5 năm được 13 ngày phép [c:5040].\n"
    "Nhân viên có thâm niên từ đủ 10 năm đến dưới 15 năm được 17 ngày phép [c:5040].\n"
    "- Như vậy, nhân viên có thâm niên từ đủ 10 năm được thêm 4 ngày phép so với "
    "nhân viên có thâm niên dưới 5 năm [c:5040].")

# mt_calc_prior_02 t1 — log: detail=('20', …, '600000'): the product + the
# employee's own "20 ngày công", in two sentences.
_Q_RATE = ("Nếu tháng này tôi chỉ có 20 ngày công thì mức phụ cấp đi lại theo ngày "
           "công của Khối Orion là bao nhiêu?")
_D_RATE = (
    "Mức phụ cấp đi lại theo ngày công của Khối Orion (cửa hàng) là 30.000 đồng/ngày "
    "công [c:5045].\n"
    "Anh chị có 20 ngày công, dưới 26 ngày công nên hưởng theo ngày công [c:5045].\n"
    "Tổng phụ cấp đi lại tháng này là 600.000 đồng [c:5045].")


@pytest.fixture(autouse=True)
def _prune_off(monkeypatch):
    """Today's production setting: the R-7 prune is OFF (shadow only)."""
    monkeypatch.delenv("AGENTOS_KB_CLAIM_PRUNE", raising=False)
    assert salvage_mod.enabled() is False


def _salvage(answer, hits, question):
    failure = verify_answer(answer, hits, question=question)
    return failure, salvage_mod.salvage(answer, hits, failure, question=question)


class TestDerivedFigures:

    def test_question_figure_and_one_step_results_are_derived(self):
        from services.runtime.ai.kb_verify_derived import derived_figures

        kept = _D_SWITCH.split("\n")[0]
        assert derived_figures(("18", "7"), kept=kept, question=_Q_SWITCH) == ("18", "7")
        kept = "\n".join(_D_DIFF.split("\n")[:2])
        assert derived_figures(("4",), kept=kept, question=_Q_DIFF) == ("4",)
        kept = _D_RATE.split("\n")[0]
        assert derived_figures(("600000", "20"), kept=kept,
                               question=_Q_RATE) == ("600000", "20")

    def test_invented_identity_and_article_operands_are_not_derived(self):
        from services.runtime.ai.kb_verify_derived import derived_figures

        kept = _D_RATE.split("\n")[0]
        assert derived_figures(("987654",), kept=kept, question=_Q_RATE) == ()
        assert derived_figures(("5046",), kept=kept, question=_Q_RATE) == ()
        # a−a, a÷a, a×1: identities are not derivations
        assert derived_figures(("0", "1"), kept="Mức 30.000 đồng [c:1].",
                               question="Bao nhiêu?") == ()
        # "Điều 1" is a place, not an operand: 3 + 1 = 4 must not count
        assert derived_figures(("4",), kept="Cộng thêm 3 ngày theo Điều 1 [c:1].",
                               question="Được thêm mấy ngày?") == ()


class TestComputedTailIsCut:

    @pytest.mark.parametrize("draft,hits,question,computed", [
        (_D_SWITCH, _LEAVE_HITS, _Q_SWITCH, "18"),
        (_D_SWITCH.replace("nhân viên Khối Draco làm 7 năm được 18",
                           "anh chị được 18"), _LEAVE_HITS, _Q_SWITCH, "18"),
        (_D_DIFF, _LEAVE_HITS, _Q_DIFF, "4 ngày"),
    ], ids=["switch_unit_03", "persona_address", "calc_prior_05"])
    def test_measured_turn_ships_the_proven_prefix_only(
            self, draft, hits, question, computed):
        failure, rescue = _salvage(draft, hits, question)
        assert failure.reason == REASON_UNGROUNDED_CLAIM          # held before the fix
        assert rescue.ok and rescue.derived, rescue.outcome
        assert rescue.outcome == salvage_mod.OUTCOME_PRUNED_DERIVED
        assert computed not in rescue.text                        # never shown
        assert draft.startswith(rescue.text)                      # a TAIL cut only
        assert verify_answer(rescue.text, hits, question=question).ok


class TestGapLineIsSaid:

    def test_the_calc_stage_label_space_is_closed(self):
        """``agentos_kb_calc_not_computed_total{stage}`` stays a bounded label set."""
        stages = {v for k, v in vars(calc_mod).items() if k.startswith("STAGE_")}
        assert stages == {"no_total", "block_guarded", "intent_only", "derived_cut"}

    def test_derived_cut_says_the_calculation_gap(self):
        class _Turn:  # no table plan: the planner computed nothing this turn
            pass

        part = calc_mod.calc_part(_Turn(), _LEAVE_HITS, cited_ids=(5040,),
                                  question=_Q_SWITCH, derived=True)
        assert part.gap and part.block is None
        assert part.gap_line() == persona.partial_gap_line(persona.CALC_GAP_ABOUT)

    def test_no_cut_no_plan_says_nothing(self):
        class _Turn:
            pass

        part = calc_mod.calc_part(_Turn(), _LEAVE_HITS, cited_ids=(5040,),
                                  question=_Q_SWITCH)
        assert not part.gap and part.gap_line() == ""


_REFUSE = [
    ("p1_exception_restating_question_figure",
     "Tôi làm 7 năm ở Khối Draco nhưng đang thử việc, được mấy ngày phép?",
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép "
     "năm [c:5040].\nDù đã làm 7 năm, người đang thử việc không có phép năm [c:5041].",
     _LEAVE_HITS),
    ("p1_negation_with_question_figure",
     "Tôi mới thử việc 4 tháng, có được 13 ngày phép năm không?",
     "Nhân viên có thâm niên dưới 5 năm được 13 ngày phép năm [c:5040].\n"
     "Anh chị mới làm 4 tháng và đang thử việc nên không có phép năm [c:5041].",
     _LEAVE_HITS),
    ("p1_scope_sentence_with_question_figure", _Q_RATE,
     "Mức tháng của Khối Orion (cửa hàng) là 780.000 đồng/tháng [c:5045].\n"
     "Với 20 ngày công, anh chị không hưởng mức tháng mà hưởng mức theo ngày công "
     "[c:5045].", _COMMUTE_HITS),
    ("p1_exception_when_the_kept_text_cites_every_chunk",
     "Tôi làm 7 năm ở Khối Draco nhưng đang thử việc thì sao?",
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép "
     "năm [c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi "
     "năm so với bảng tại Điều 1 [c:5041].\n"
     "Dù đã làm 7 năm, người đang thử việc không có phép năm [c:5041].", _LEAVE_HITS),
    ("cut_sentence_is_the_only_one_citing_its_chunk",
     "Khối Draco cộng thêm 3 ngày, vậy làm 7 năm được bao nhiêu ngày phép?",
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép "
     "năm [c:5040].\nNhân viên Khối Draco được cộng thêm 3 ngày nên làm 7 năm có "
     "18 ngày [c:5041].", _LEAVE_HITS),
    ("p1_sibling_bullet_alternative",
     "Phụ cấp đi lại Khối Orion tính thế nào khi có 20 ngày công?",
     "- Đủ 26 ngày công trong tháng: hưởng mức tháng 780.000 đồng/tháng [c:5045].\n"
     "- Có 20 ngày công: hưởng 30.000 đồng/ngày công theo số ngày thực tế [c:5045].",
     _COMMUTE_HITS),
    ("p1_sibling_bullet_after_persona_lead_in",
     "Phụ cấp đi lại Khối Orion tính thế nào khi có 20 ngày công?",
     "Cái này Tím có sẵn trong văn bản nha:\n"
     "- Đủ 26 ngày công trong tháng: hưởng mức tháng 780.000 đồng/tháng [c:5045].\n"
     "- Có 20 ngày công: hưởng 30.000 đồng/ngày công theo số ngày thực tế [c:5045].",
     _COMMUTE_HITS),
    ("p1_text_after_the_cut_would_survive", _Q_SWITCH,
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép "
     "năm [c:5040].\nNhư thế người làm 7 năm ở Khối Draco có 18 ngày [c:5040][c:5041].\n"
     "Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm so với bảng "
     "tại Điều 1 [c:5041].", _LEAVE_HITS),
    ("p2_fabricated_small_number",
     "Nhân viên Khối Draco được bao nhiêu ngày phép năm?",
     "Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm so với bảng "
     "tại Điều 1 [c:5041].\nQuyền lợi cộng thêm bị thu hồi sau 6 tháng nghỉ không "
     "lương [c:5041].", _LEAVE_HITS),
    # orchestrator decision (delta review of !1261): the cut sentence states "26",
    # a passage figure the kept text does not ⇒ held, the measured calc_prior_02
    # draft keeps today's outcome.
    ("p1c_calc_prior_02_cuts_a_passage_figure", _Q_RATE, _D_RATE, _COMMUTE_HITS),
    ("p1c_passage_figure_only_in_the_cut", _Q_RATE,
     "Mức phụ cấp đi lại theo ngày công của Khối Orion (cửa hàng) là 30.000 đồng/ngày "
     "công [c:5045].\nVới 20 ngày công, dưới 26 ngày công, anh chị được 600.000 đồng "
     "[c:5045].", _COMMUTE_HITS),
    ("p1b_later_cut_sentence_is_a_claim_of_its_own", _Q_SWITCH,
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép năm "
     "[c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm "
     "[c:5041].\nVì vậy làm 7 năm ở Khối Draco có 18 ngày [c:5040][c:5041].\n"
     "Người đang thử việc thì mất quyền lợi này [c:5041].", _LEAVE_HITS),
    ("p1b_cut_sentence_only_repeats_the_question_figure", _Q_RATE,
     "Mức phụ cấp đi lại của Khối Orion (cửa hàng) là 780.000 đồng/tháng [c:5045].\n"
     "Với 20 ngày công, anh chị hưởng mức theo ngày công thay vì mức tháng [c:5045].",
     _COMMUTE_HITS),
    ("p1a_nfd_negation_in_the_tail", "Tôi làm 7 năm ở Khối Draco đang thử việc thì sao?",
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép năm "
     "[c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm "
     "[c:5041].\n" + unicodedata.normalize(
         "NFD", "Làm 7 năm mà đang thử việc thì chưa có phép năm [c:5041]."), _LEAVE_HITS),
    ("question_figure_that_a_step_also_yields", "Tôi làm 7 năm ở Khối Draco, đang thử việc thì sao?",
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép năm "
     "[c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm "
     "[c:5041].\nLàm 7 năm mà đang thử việc thì mất quyền lợi này [c:5041].", _LEAVE_HITS),
    ("p1a_nfd_negation_beside_a_computed_figure", _Q_SWITCH,
     "Nhân viên có thâm niên từ đủ 5 năm đến dưới 10 năm được hưởng 15 ngày phép năm "
     "[c:5040]. Nhân viên Khối Draco (kho vận) được cộng thêm 3 ngày phép mỗi năm "
     "[c:5041].\n" + unicodedata.normalize(
         "NFD", "Vì vậy là 18 ngày, nhưng người thử việc chưa có phép năm "
                "[c:5040][c:5041]."), _LEAVE_HITS),
    ("non_derived_figure", _Q_RATE, _D_RATE.replace("600.000", "987.654"), _COMMUTE_HITS),
    ("leaked_chunk_id", _Q_RATE, _D_RATE.replace("[c:5045].\nTổng", "(xem c:5046).\nTổng"),
     _COMMUTE_HITS),
    ("remainder_loses_the_question", "Thâm niên 7 năm thì được nghỉ bao lâu?",
     "Mức phụ cấp đi lại theo ngày công của Khối Orion là 30.000 đồng/ngày công "
     "[c:5045].\nVì vậy thâm niên 7 năm được nghỉ 18 ngày [c:5040][c:5041].",
     _COMMUTE_HITS + _LEAVE_HITS),
]


class TestMustRefuse:

    @pytest.mark.parametrize("question,draft,hits", [r[1:] for r in _REFUSE],
                             ids=[r[0] for r in _REFUSE])
    def test_held_exactly_as_before(self, question, draft, hits):
        failure = verify_answer(draft, hits, question=question)
        assert not failure.ok                    # held today: a real salvage case
        rescue = salvage_mod.salvage(draft, hits, failure, question=question)
        assert not rescue.ok, (rescue.outcome, rescue.text)
        assert not rescue.derived

    def test_persona_address_is_not_a_condition(self):
        from services.runtime.ai.kb_verify_conditions import is_condition_clause

        assert not is_condition_clause("Vì vậy anh chị được 18 ngày phép năm.")
        assert is_condition_clause("Người thử việc chỉ được nghỉ không lương.")


# ── the composer seam, without a DB: ``_emit_verified`` driven by doubles ──────


def _drive(monkeypatch, pieces, *, hits, question, guard=lambda text, shown: "allow"):
    """Run the progressive compose core on ``pieces``; return (outcome, guard calls)."""
    from types import SimpleNamespace

    from services.runtime.ai import kb_answer_progressive as prog

    calls: list[tuple[str, str]] = []

    def fake_check(_q, text, **kw):
        calls.append((text, kw.get("shown", "")))
        return SimpleNamespace(action=guard(text, kw.get("shown", "")), category="x")

    monkeypatch.setattr(prog, "check_output", fake_check)
    monkeypatch.setattr(prog.condition_audit, "augment", lambda *a, **k: None)
    monkeypatch.setattr(prog.kb_persona, "frame_for", lambda *a, **k: ("", ""))
    monkeypatch.setattr(prog, "_answered", lambda turn, hits, **kw: kw["body"])
    turn = SimpleNamespace(turn_id="kbt_test", search_question=question, conn=None,
                           tenant_id="t", red=SimpleNamespace(token_map={}))
    stream = iter([{"type": "text", "text": p} for p in pieces])
    gen = prog._emit_verified(turn, hits, stream, mock=False, prior_replies=[])
    try:
        while True:
            next(gen)
    except StopIteration as stop:
        return stop.value, calls, turn


class TestComposerSeam:

    def test_cut_tail_ships_with_the_gap_line_and_a_row_note(self, monkeypatch):
        from services.runtime.ai import kb_turn_outcome as outcome_mod

        body, _calls, turn = _drive(monkeypatch, [_D_SWITCH], hits=_LEAVE_HITS,
                                    question=_Q_SWITCH)
        assert isinstance(body, str) and "18" not in body
        assert persona.partial_gap_line(persona.CALC_GAP_ABOUT) in body
        assert getattr(turn, outcome_mod._VERIFY_ATTR) == \
            "calc_not_computed:pruned_derived;cut=1"

    def test_a_pruned_body_is_guarded_before_it_ships(self, monkeypatch):
        """G6 / review P1-3: text kept after a prune that was never streamed (an R-7
        middle drop) faces the output guard; a block holds the whole turn."""
        from services.runtime.ai import kb_answer_cache as cache_mod

        monkeypatch.setenv("AGENTOS_KB_CLAIM_PRUNE", "true")
        draft = ("Nhân viên có thâm niên dưới 5 năm được 13 ngày phép năm [c:5040].\n"
                 "Câu này không có trích dẫn.\n"
                 "Nhân viên đang thử việc không có phép năm [c:5041].")
        out, calls, _turn = _drive(
            monkeypatch, [draft], hits=_LEAVE_HITS, question="Phép năm được mấy ngày?",
            guard=lambda text, shown: "block" if "thử việc" in text else "allow")
        assert any("thử việc" in text for text, _shown in calls)
        assert getattr(out, "kind", None) == cache_mod.GUARD_BLOCKED
