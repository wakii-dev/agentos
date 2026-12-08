"""T-15 / R-7 — claim-graph prune, fail-closed, behind a kill-switch.

Pure logic (no DB, no model): the verifier is fed a composed answer plus the
turn's retrieved hits, and the salvage is asked whether the answer may be pruned
to its provable remainder.

The spec names **five groups that must go red when the change is reverted**
(§Verification R-7), and they are the five classes below:

1. ``TestGroup1DropsAnIndependentUncitedSentence`` — the gain;
2. ``TestGroup2RefusesWhenTheDroppedSentenceIsACondition`` — rule (b)/(c);
3. ``TestGroup3RefusesWhenTheRemainderLosesTheQuestion`` — rule (e);
4. ``TestGroup4AListItemStillVetoes`` — rule (a);
5. ``TestGroup5KillSwitchOffIsTodaysBehaviourByteForByte`` — the switch.

    bash tmp/pgtest.sh services/tests/test_kb_claim_prune.py -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_verify_salvage as salvage_mod
from services.runtime.ai.kb_answer_verify import (
    REASON_LEFTOVER_SENTINEL,
    REASON_NO_MARKER,
    REASON_UNCITED_SENTENCE,
    REASON_UNGROUNDED_CLAIM,
    REASON_UNKNOWN_CITATION,
    UNLOCATED,
    verify_answer,
)

_SOURCE = ("Nhân viên được nghỉ 12 ngày phép mỗi năm, khoán 1.500.000 đồng. "
           "Trường hợp nhân viên thử việc thì không áp dụng mức này.")
_QUESTION = "Nghỉ phép năm được mấy ngày?"


def _hits(text: str = _SOURCE):
    return [{"chunk_id": 1, "text": text}]


@pytest.fixture
def prune_on(monkeypatch):
    """The R-7 prune DECIDES (the switch an operator flips after the measurement)."""
    monkeypatch.setenv("AGENTOS_KB_CLAIM_PRUNE", "true")
    assert salvage_mod.enabled() is True
    return True


@pytest.fixture
def prune_off(monkeypatch):
    """Today's behaviour: the switch unset ⇒ shadow only."""
    monkeypatch.delenv("AGENTOS_KB_CLAIM_PRUNE", raising=False)
    assert salvage_mod.enabled() is False
    return False


def _salvage(answer, *, question=_QUESTION, hits=None, tool_numbers=()):
    hits = _hits() if hits is None else hits
    failure = verify_answer(answer, hits, tool_numbers=tool_numbers)
    return failure, salvage_mod.salvage(answer, hits, failure, question=question,
                                        tool_numbers=tool_numbers)


# ══════════════════════════════════════════════════════════════════════════════
# R-7 (1) — VerifyResult.offending: every offence, located
# ══════════════════════════════════════════════════════════════════════════════


class TestOffendingReportsEveryOffence:

    def test_every_uncited_sentence_is_reported_not_just_the_first(self):
        """``detail`` keeps naming the FIRST (unchanged contract); ``offending``
        carries all of them, which is what lets the prune see the whole picture."""
        answer = ("Câu mở đầu không trích dẫn. "
                  "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Câu bình luận thêm cũng không trích dẫn.")
        result = verify_answer(answer, _hits())
        assert result.reason == REASON_UNCITED_SENTENCE
        assert len(result.detail) == 1                      # unchanged
        assert len(result.offending) == 2
        assert {o.reason for o in result.offending} == {REASON_UNCITED_SENTENCE}
        assert [o.claim for o in result.offending] == [
            "Câu mở đầu không trích dẫn.", "Câu bình luận thêm cũng không trích dẫn."]

    def test_an_offence_addresses_a_sentence_inside_its_line(self):
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].\n"
                  "Dòng hai không trích dẫn. Câu hai của dòng hai cũng không.")
        offences = verify_answer(answer, _hits()).offending
        assert [(o.line_index, o.sentence_index) for o in offences] == [(1, 0), (1, 1)]

    def test_an_ungrounded_figure_is_located_at_the_sentence_that_states_it(self):
        answer = ("Mức khoán là 1.500.000 đồng [c:1]. "
                  "Tổng cộng anh chị nhận 4.500.000 đồng [c:1].")
        result = verify_answer(answer, _hits())
        assert result.reason == REASON_UNGROUNDED_CLAIM
        assert result.detail == ("4500000",)
        assert [(o.sentence_index, o.claim) for o in result.offending] \
            == [(1, "4500000")]

    def test_a_figure_stated_twice_yields_two_offences(self):
        """Which is why the prune refuses it: R-7 may act only when a figure
        localises to exactly ONE sentence."""
        answer = ("Tổng là 4.500.000 đồng [c:1]. "
                  "Nói lại: 4.500.000 đồng cho cả đợt [c:1].")
        result = verify_answer(answer, _hits())
        assert len([o for o in result.offending if o.claim == "4500000"]) == 2
        assert salvage_mod.salvageable_reason(result, strict=True) is False

    @pytest.mark.parametrize("answer,reason", [
        ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:999].", REASON_UNKNOWN_CITATION),
        ("Nhân viên nghỉ cho «NAME_1» 12 ngày [c:1].", REASON_LEFTOVER_SENTINEL),
        ("Nhân viên được nghỉ 12 ngày phép mỗi năm.", REASON_NO_MARKER),
    ])
    def test_an_unsalvageable_reason_is_reported_but_not_located(self, answer, reason):
        result = verify_answer(answer, _hits())
        assert result.reason == reason
        assert result.offending and all(
            o.sentence_index == UNLOCATED and o.line_index == UNLOCATED
            for o in result.offending)

    def test_a_passing_answer_has_no_offences(self):
        result = verify_answer("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].",
                              _hits())
        assert result.ok and result.offending == ()

    def test_offending_defaults_to_empty_for_a_hand_built_result(self):
        """Boundary contract #4: the three pre-R-7 consumers must not break."""
        from services.runtime.ai.kb_answer_verify import VerifyResult

        assert VerifyResult(False).offending == ()


# ══════════════════════════════════════════════════════════════════════════════
# R-7 (2) — the claim graph, and the ONE conjunction set
# ══════════════════════════════════════════════════════════════════════════════


class TestTheClaimGraph:

    def test_nodes_are_the_sentences_the_verifier_itself_walks(self):
        answer = (f"{persona.FAQ_OPENERS[0]}\n\n"
                  "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp này không áp dụng cho thử việc [c:1].")
        graph = salvage_mod.claim_graph(answer, {1: _hits()[0]})
        assert [n.text for n in graph.nodes] == [
            "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].",
            "Trường hợp này không áp dụng cho thử việc [c:1]."]
        assert all(n.cited for n in graph.nodes)

    def test_a_condition_sentence_depends_on_the_sentence_before_it(self):
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Nếu đang thử việc thì chưa áp dụng [c:1].")
        graph = salvage_mod.claim_graph(answer, {1: _hits()[0]})
        condition, main = graph.nodes[1], graph.nodes[0]
        assert condition.condition and graph.antecedents_of(condition.key) == (main.key,)
        assert graph.dependents_of(main.key) == (condition.key,)

    def test_a_deictic_opening_also_draws_the_edge(self):
        answer = ("Mức khoán là 1.500.000 đồng [c:1]. "
                  "Điều này được rà soát hằng năm [c:1].")
        graph = salvage_mod.claim_graph(answer, {1: _hits()[0]})
        assert graph.nodes[1].deictic
        assert graph.antecedents_of(graph.nodes[1].key) == (graph.nodes[0].key,)

    def test_an_answer_opening_with_a_condition_has_no_edge_to_draw(self):
        answer = ("Nếu đang thử việc thì chưa áp dụng [c:1]. "
                  "Nhân viên chính thức được nghỉ 12 ngày [c:1].")
        graph = salvage_mod.claim_graph(answer, {1: _hits()[0]})
        assert graph.nodes[0].condition
        assert graph.antecedents_of(graph.nodes[0].key) == ()

    def test_the_conjunction_set_is_the_measured_wide_one(self):
        """Stage-0 T-1 §c.4: WIDE (P 0.787 / R 0.937) was chosen over the
        precision-tuned set because this is a fail-closed veto."""
        for marker in ("neu", "truong hop", "khi", "tuy", "dieu kien",
                       "khong ap dung", "khong bao gom", "loai tru", "ngoai tru",
                       "ap dung cho", "chi ap dung", "danh cho", "doi voi",
                       "chi duoc", "toi thieu", "toi da", "tro len"):
            assert marker in salvage_mod.CONDITION_MARKERS

    def test_bare_tru_is_banned_because_it_is_91_percent_false_positive(self):
        """Measured: 335 matches, 305 of them "giảm trừ"/"cư trú"/"khấu trừ"/… .
        Adding it back would veto a fifth of all answers for nothing."""
        assert "tru" not in salvage_mod.CONDITION_MARKERS
        for compound in ("Giảm trừ gia cảnh là 11 triệu đồng.",
                         "Nhân viên cư trú tại Hà Nội.",
                         "Khấu trừ thuế theo biểu luỹ tiến.",
                         "Chi phí nội trú được thanh toán."):
            assert salvage_mod.is_condition_clause(compound) is False, compound

    @pytest.mark.parametrize("sentence", [
        "Nếu nhân viên nghỉ quá 12 ngày thì trừ lương.",
        "Trường hợp nhân viên thử việc thì không áp dụng.",
        "Ngoại trừ cán bộ quản lý cấp 4.",
        "Chỉ áp dụng cho nhân sự chính thức.",
        "Mức này không bao gồm phụ cấp đi lại.",
        "Áp dụng cho nhân viên khối Vaccine.",
        "Từ 31 ngày trở lên thì tính theo tháng.",
    ])
    def test_a_real_condition_clause_is_recognised(self, sentence):
        assert salvage_mod.is_condition_clause(sentence) is True

    def test_the_audit_reads_the_same_set_not_a_copy(self):
        """R-7 (2) / §6.4: one definition, two readers."""
        from services.runtime.ai import kb_condition_audit as audit

        assert audit.is_condition_clause is salvage_mod.is_condition_clause
        assert not any(name for name in vars(audit)
                       if "CONDITION_MARKER" in name)

    def test_the_audit_orders_a_condition_quote_first(self):
        """The ordering is CODE's, not the prompt's — and it is a sort, never a
        filter, so the quote with no marker still ships."""
        from services.runtime.ai import kb_condition_audit as audit

        plain = "Mức khoán công tác được thanh toán theo đợt."
        condition = "Trường hợp nhân viên thử việc thì không áp dụng mức này."
        passages = [{"chunk_id": 7, "text": f"{plain} {condition}"}]
        got = audit.accepted_quotes(
            {"missing": [{"source_id": 7, "quote": plain},
                         {"source_id": 7, "quote": condition}]}, passages)
        assert [q for _id, q in got] == [condition, plain]

    def test_a_deictic_inside_a_single_clause_counts_as_opening(self):
        """Documented fail-closed reading: a comma-less sentence is ONE clause, so a
        demonstrative anywhere in it points back — and flagging only ADDS a veto."""
        assert salvage_mod.opens_with_deictic("Trường hợp này áp dụng từ 2026.")
        assert salvage_mod.opens_with_deictic("Với trường hợp này, anh chị cần đăng ký.")
        assert salvage_mod.opens_with_deictic("Nhân viên nhận 12 ngày cho việc này.")
        assert not salvage_mod.opens_with_deictic("Nhân viên được nghỉ 12 ngày phép.")


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 1 — drop an INDEPENDENT uncited sentence (the gain)
# ══════════════════════════════════════════════════════════════════════════════


class TestGroup1DropsAnIndependentUncitedSentence:

    def test_one_uncited_sentence_does_not_kill_the_answer(self, prune_on):
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Thật là tuyệt vời cho mọi người. "
                  "Mức khoán là 1.500.000 đồng [c:1].")
        failure, rescue = _salvage(answer)
        assert failure.reason == REASON_UNCITED_SENTENCE      # red when reverted
        assert rescue.ok and rescue.outcome == salvage_mod.OUTCOME_PRUNED
        assert "tuyệt vời" not in rescue.text
        assert "12 ngày phép" in rescue.text and "1.500.000" in rescue.text
        assert rescue.dropped == ("Thật là tuyệt vời cho mọi người.",)

    def test_the_remainder_passes_the_UNCHANGED_verifier(self, prune_on):
        answer = "Nghỉ 12 ngày phép mỗi năm [c:1]. Câu thêm không trích dẫn."
        _failure, rescue = _salvage(answer)
        assert rescue.ok and verify_answer(rescue.text, _hits()).ok
        assert rescue.result.ok and rescue.result.cited_ids == (1,)

    def test_an_ungrounded_figure_localised_to_one_sentence_is_prunable(self, prune_on):
        """R-7: ``claim_not_in_cited_chunk`` opens up — but ONLY here."""
        answer = ("Mức khoán là 1.500.000 đồng [c:1]. "
                  "Tổng cộng anh chị nhận 4.500.000 đồng [c:1].")
        failure, rescue = _salvage(answer, question="Mức khoán công tác bao nhiêu?")
        assert failure.reason == REASON_UNGROUNDED_CLAIM
        assert rescue.ok and rescue.text == "Mức khoán là 1.500.000 đồng [c:1]."
        assert verify_answer(rescue.text, _hits()).ok

    def test_the_persona_frame_lines_survive(self, prune_on):
        opener = persona.FAQ_OPENERS[0]
        answer = (f"{opener}\n\nNhân viên được nghỉ 12 ngày phép mỗi năm [c:1].\n\n"
                  "Câu bình luận không trích dẫn.")
        _failure, rescue = _salvage(answer)
        assert rescue.ok and opener in rescue.text

    def test_the_loop_is_bounded(self, prune_on):
        answer = " ".join(f"Câu số {i} không có trích dẫn nào." for i in range(40))
        _failure, rescue = _salvage(answer + " Nghỉ 12 ngày phép mỗi năm [c:1].")
        assert isinstance(rescue.ok, bool)
        assert len(rescue.dropped) <= salvage_mod.MAX_DROPS

    @pytest.mark.parametrize("answer,reason", [
        ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:999].", REASON_UNKNOWN_CITATION),
        ("Nhân viên nghỉ cho «NAME_1» 12 ngày [c:1].", REASON_LEFTOVER_SENTINEL),
        ("Nhân viên được nghỉ 12 ngày phép mỗi năm.", REASON_NO_MARKER),
    ])
    def test_a_substance_defect_is_never_pruned(self, prune_on, answer, reason):
        """R-7: ``no_citation_marker`` and ``redaction_sentinel_leftover`` never
        salvage; a fabricated id is a defect dropping a sentence would hide."""
        failure, rescue = _salvage(answer)
        assert failure.reason == reason
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_UNSALVAGEABLE

    def test_an_answer_whose_every_sentence_is_uncited_still_refuses(self, prune_on):
        answer = "[c:1]\nCâu một không trích dẫn. Câu hai cũng không có."
        failure, rescue = _salvage(answer)
        assert failure.reason == REASON_UNCITED_SENTENCE
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_UNSALVAGEABLE


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 2 — REFUSE when the sentence to drop is a condition / has a dependent
# ══════════════════════════════════════════════════════════════════════════════


class TestGroup2RefusesWhenTheDroppedSentenceIsACondition:

    def test_an_uncited_condition_sentence_is_not_dropped(self, prune_on):
        """The whole reason R-7 is a graph and not a filter: the remainder WOULD
        verify, and it would state the policy without its exception."""
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp nhân viên thử việc thì không áp dụng.")
        failure, rescue = _salvage(answer)
        assert failure.reason == REASON_UNCITED_SENTENCE
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_CONDITION
        # and the remainder really would have passed — which is the danger:
        assert verify_answer("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].",
                            _hits()).ok

    def test_a_sentence_a_survivor_depends_on_is_not_dropped(self, prune_on):
        """Rule (c): the condition survives and would dangle without its clause."""
        answer = ("Mức khoán công tác được duyệt theo từng đợt đi. "
                  "Nếu nghỉ quá 12 ngày thì trừ vào phép năm [c:1].")
        failure, rescue = _salvage(answer)
        assert failure.reason == REASON_UNCITED_SENTENCE
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_DEPENDENCY

    def test_a_deictic_dependent_also_blocks_the_drop(self, prune_on):
        answer = ("Mức khoán công tác được duyệt theo đợt chứ không theo tháng. "
                  "Điều này áp dụng cho 12 ngày phép [c:1].")
        _failure, rescue = _salvage(answer)
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_DEPENDENCY

    def test_an_ungrounded_figure_inside_a_condition_is_not_pruned(self, prune_on):
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp thử việc thì chỉ 4.500.000 đồng [c:1].")
        failure, rescue = _salvage(answer)
        assert failure.reason == REASON_UNGROUNDED_CLAIM
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_CONDITION


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 3 — REFUSE when the remainder no longer answers the question
# ══════════════════════════════════════════════════════════════════════════════


class TestGroup3RefusesWhenTheRemainderLosesTheQuestion:

    def test_a_remainder_that_drops_every_question_term_refuses(self, prune_on):
        """Rule (e): the surviving text verifies, but it is no longer an ANSWER."""
        hits = _hits("Phòng Nhân sự trực từ 8h đến 17h. "
                     "Nhân viên được nghỉ 12 ngày phép mỗi năm.")
        answer = ("Phòng Nhân sự trực từ 8h đến 17h [c:1]. "
                  "Nhân viên được nghỉ 12 ngày phép mỗi năm, theo quy định.")
        failure, rescue = _salvage(answer, question="Nghỉ phép năm được mấy ngày?",
                                   hits=hits)
        assert failure.reason == REASON_UNCITED_SENTENCE
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_REMAINDER

    def test_an_empty_question_cannot_be_checked_so_it_refuses(self, prune_on):
        """Fail-closed: rule (e) is unverifiable without a question."""
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Thật là tuyệt vời cho mọi người.")
        _failure, rescue = _salvage(answer, question="")
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_REMAINDER

    def test_still_answers_needs_both_a_sentence_and_a_term(self):
        assert salvage_mod.still_answers(
            "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].", _QUESTION) is True
        assert salvage_mod.still_answers("[c:1]", _QUESTION) is False
        assert salvage_mod.still_answers(
            "Phòng Nhân sự trực từ 8h [c:1].", _QUESTION) is False
        assert salvage_mod.still_answers(
            "Nhân viên được nghỉ 12 ngày phép [c:1].", "") is False

    def test_a_remainder_that_fails_the_verifier_refuses(self, prune_on):
        """Rule (d): the lead-in\'s own figure stops being grounded once its block
        loses a line, so the remainder cannot pass the unchanged verifier."""
        hits = _hits("Có 3 cách: qua app, qua email và tại quầy.")
        answer = ("Anh chị có 3 cách nhé:\n"
                  "- Qua app [c:1]\n"
                  "- Qua email [c:1]\n"
                  "- Tại quầy, câu này thiếu trích dẫn\n")
        _failure, rescue = _salvage(answer, question="Đăng ký bằng cách nào?",
                                    hits=hits)
        assert not rescue.ok
        assert rescue.outcome in (salvage_mod.OUTCOME_REFUSED_REMAINDER,
                                  salvage_mod.OUTCOME_REFUSED_DEPENDENCY)


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 4 — a LIST ITEM still vetoes (rule (a))
# ══════════════════════════════════════════════════════════════════════════════


class TestGroup4AListItemStillVetoes:

    def test_a_list_item_is_never_dropped(self, prune_on):
        """An enumeration is a UNIT: its lead-in counts it, so removing one item
        leaves "2 cách" above a single option — verified, and silently wrong."""
        hits = _hits("Có 2 cách: qua app và qua email.")
        answer = ("Anh chị có 2 cách nhé:\n"
                  "- Qua app [c:1]\n"
                  "- Qua email, nhưng câu này không có trích dẫn\n")
        failure, rescue = _salvage(answer, question="Đăng ký bằng cách nào?",
                                   hits=hits)
        assert not failure.ok
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_DEPENDENCY

    def test_the_veto_holds_with_the_switch_off_too(self, prune_off):
        """Rule (a) is the pre-R-7 veto; it is not part of what the switch gates."""
        hits = _hits("Có 2 cách: qua app và qua email.")
        answer = ("Anh chị có 2 cách nhé:\n"
                  "- Qua app [c:1]\n"
                  "- Qua email, nhưng câu này không có trích dẫn\n")
        _failure, rescue = _salvage(answer, question="Đăng ký bằng cách nào?",
                                    hits=hits)
        assert not rescue.ok

    def test_a_numbered_item_counts_as_a_list_item(self, prune_on):
        hits = _hits("Có 2 bước: nộp đơn và chờ duyệt.")
        answer = ("Có 2 bước nhé:\n"
                  "1. Nộp đơn [c:1]\n"
                  "2. Chờ duyệt, câu này thiếu trích dẫn\n")
        _failure, rescue = _salvage(answer, question="Thủ tục gồm mấy bước?",
                                    hits=hits)
        assert not rescue.ok


# ══════════════════════════════════════════════════════════════════════════════
# GROUP 5 — kill-switch OFF ⇒ today's behaviour, byte-for-byte
# ══════════════════════════════════════════════════════════════════════════════


class TestGroup5KillSwitchOffIsTodaysBehaviourByteForByte:

    def test_the_default_is_off(self, monkeypatch):
        monkeypatch.delenv("AGENTOS_KB_CLAIM_PRUNE", raising=False)
        assert salvage_mod.enabled() is False

    def test_an_uncited_drop_is_byte_identical_with_the_switch_off(self, prune_off):
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Thật là tuyệt vời cho mọi người. "
                  "Mức khoán là 1.500.000 đồng [c:1].")
        _failure, rescue = _salvage(answer)
        assert rescue.ok
        # The double space the removal leaves is PRE-R-7 behaviour (``_without``
        # rewrites the line, the display gate normalises spacing downstream); it is
        # asserted verbatim precisely because this test is the byte-for-byte pin.
        assert rescue.text == ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].  "
                               "Mức khoán là 1.500.000 đồng [c:1].")
        assert rescue.dropped == ("Thật là tuyệt vời cho mọi người.",)

    def test_a_condition_sentence_is_still_dropped_with_the_switch_off(self, prune_off):
        """The exact defect R-7 closes — pinned here so "byte-for-byte" means what
        it says, and so flipping the switch is a visible behaviour change."""
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp nhân viên thử việc thì không áp dụng.")
        _failure, rescue = _salvage(answer)
        assert rescue.ok                                  # today: the clause is lost
        assert "thử việc" not in rescue.text

    def test_an_ungrounded_figure_is_not_salvaged_with_the_switch_off(self, prune_off):
        answer = ("Mức khoán là 1.500.000 đồng [c:1]. "
                  "Tổng cộng anh chị nhận 4.500.000 đồng [c:1].")
        failure, rescue = _salvage(answer, question="Mức khoán công tác bao nhiêu?")
        assert failure.reason == REASON_UNGROUNDED_CLAIM
        assert not rescue.ok                              # today: refuse the answer

    def test_a_question_is_not_required_with_the_switch_off(self, prune_off):
        """Rule (e) is gated too, so the pre-R-7 call shape keeps working."""
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Thật là tuyệt vời cho mọi người.")
        hits = _hits()
        rescue = salvage_mod.salvage(answer, hits, verify_answer(answer, hits))
        assert rescue.ok

    def test_the_shadow_decision_is_recorded_while_the_switch_is_off(self, prune_off):
        """R-7's acceptance ("measure before enabling") is what this series IS."""
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp nhân viên thử việc thì không áp dụng.")
        _failure, rescue = _salvage(answer)
        assert rescue.ok                                  # shipped today's answer
        assert rescue.shadow_outcome == salvage_mod.OUTCOME_REFUSED_CONDITION

    def test_the_metric_label_space_is_closed(self):
        assert salvage_mod.OUTCOMES == (
            "pruned", "pruned_derived", "refused_dependency", "refused_condition",
            "refused_remainder", "refused_unsalvageable")
        salvage_mod.record("not_a_real_outcome", "not_a_real_mode")   # folds to other

    def test_the_verifier_itself_is_unchanged_by_the_prune(self, prune_on):
        """R-25 / §13.3: not one assertion was loosened to make this pass."""
        assert not verify_answer("Nghỉ 30 ngày [c:1].", _hits()).ok
        assert not verify_answer("Nghỉ 12 ngày.", _hits()).ok
        assert not verify_answer("Nghỉ 12 ngày [c:999].", _hits()).ok
        assert verify_answer("Nghỉ 12 ngày phép mỗi năm [c:1].", _hits()).ok


# ══════════════════════════════════════════════════════════════════════════════
# Wiring — a prune nobody calls is the E-11 defect in a new costume
# ══════════════════════════════════════════════════════════════════════════════


class TestWiring:

    def test_the_composer_calls_the_prune_with_the_question(self):
        from services.runtime.ai import kb_answer_progressive as progressive

        names = progressive._emit_verified.__code__.co_names
        assert "salvage" in names and progressive.salvage is salvage_mod
        assert "question" in progressive._emit_verified.__code__.co_varnames

    def test_the_composer_parks_the_failure_structure_for_persistence(self):
        from services.runtime.ai import kb_answer_progressive as progressive
        from services.runtime.ai import kb_turn_outcome as outcome

        assert "park_verification" in progressive._emit_verified.__code__.co_names
        assert progressive.turn_outcome is outcome

    def test_the_parked_note_carries_structure_and_no_answer_text(self):
        from services.runtime.ai import kb_turn_outcome as outcome

        class _Turn:
            pass

        turn = _Turn()
        answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
                  "Trường hợp nhân viên thử việc thì không áp dụng.")
        failure = verify_answer(answer, _hits())
        note = outcome.park_verification(
            turn, reason=failure.reason, offences=failure.offending,
            outcome=salvage_mod.OUTCOME_REFUSED_CONDITION, shadow="")
        assert note == ("verify_failed:uncited_content_sentence;offences=1;"
                        "at=0.1;salvage=refused_condition")
        assert "thử việc" not in note and len(note) <= outcome.VERIFY_NOTE_CHARS
        assert getattr(turn, "_kb_verify_note") == note

    def test_an_unlocated_offence_contributes_no_coordinate(self):
        from services.runtime.ai import kb_turn_outcome as outcome

        class _Turn:
            pass

        failure = verify_answer("Nghỉ 12 ngày.", _hits())
        note = outcome.park_verification(_Turn(), reason=failure.reason,
                                         offences=failure.offending)
        assert note == "verify_failed:no_citation_marker;offences=1"

    def test_a_turn_that_never_failed_persists_no_reason(self):
        """``outcome_reason`` must stay NULL for a normal turn (R-6 contract)."""
        from services.runtime.ai import kb_turn_outcome as outcome

        class _Turn:
            pass

        assert getattr(_Turn(), outcome._VERIFY_ATTR, None) is None
