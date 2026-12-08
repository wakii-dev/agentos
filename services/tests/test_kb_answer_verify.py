"""T-5 / R-6 — the deterministic answer verifier: every content SENTENCE must
carry a ``[c:id]`` marker, except closed-list persona opener/closer lines.

Pure-logic (no DB, no model): ``verify_answer`` is fed a composed answer plus the
turn's retrieved hits. The existing four checks are pinned so the new per-sentence
rule is additive, not a regression.

    bash tmp/pgtest.sh services/tests/test_kb_answer_verify.py -q -p no:cacheprovider
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_persona as persona
from services.runtime.ai.kb_answer_verify import (
    REASON_LEFTOVER_SENTINEL,
    REASON_NO_MARKER,
    REASON_UNCITED_SENTENCE,
    REASON_UNGROUNDED_CLAIM,
    REASON_UNKNOWN_CITATION,
    split_sentences,
    verify_answer,
)

_HIT = {"chunk_id": 1, "text": "Nhân viên được nghỉ 12 ngày phép mỗi năm, khoán 1.500.000 đồng."}


def _hits(text="Nhân viên được nghỉ 12 ngày phép mỗi năm, khoán 1.500.000 đồng."):
    return [{"chunk_id": 1, "text": text}]


# -- the new per-sentence rule (R-6 / T-5) ------------------------------------


def test_every_sentence_cited_passes():
    answer = "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. Mức khoán là 1.500.000 đồng [c:1]."
    assert verify_answer(answer, _hits()).ok


def test_added_uncited_commentary_sentence_fails():
    """R-6 acceptance: an extra, un-cited commentary sentence (no number, so the
    grounded-claim check misses it) must flip the verdict to verify_failed."""
    answer = "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. Thật là tuyệt vời cho mọi người."
    result = verify_answer(answer, _hits())
    assert not result.ok
    assert result.reason == REASON_UNCITED_SENTENCE
    assert result.detail and "tuyệt vời" in result.detail[0]


def test_grouped_number_is_not_split_into_an_uncited_sentence():
    """1.500.000 must stay one token — the inner dots are not sentence boundaries,
    so the single cited sentence passes."""
    answer = "Mức khoán công tác là 1.500.000 đồng mỗi ngày [c:1]."
    assert verify_answer(answer, _hits()).ok


def test_persona_opener_line_is_exempt_from_the_marker_rule():
    opener = persona.FAQ_OPENERS[0]
    answer = f"{opener}\n\nNhân viên được nghỉ 12 ngày phép mỗi năm [c:1]."
    result = verify_answer(answer, _hits())
    assert result.ok, result.reason


def test_persona_closer_line_is_exempt_from_the_marker_rule():
    closer = next(c for c in persona.FAQ_CLOSERS if c)   # the non-empty closer
    answer = f"Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1].\n\n{closer}"
    assert verify_answer(answer, _hits()).ok


def test_multi_sentence_sensitive_opener_line_is_exempt_as_a_whole():
    """A closed-list opener that itself contains a '.' (so it would split into two
    sentences) is exempt as a WHOLE line, not torn apart."""
    opener = "Anh chị giữ sức nhé. Phần quy định thì Tím tra được đây:"
    assert opener in persona.PERSONA_FRAME_LINES   # precondition: it is closed-list
    answer = f"{opener}\n\nNhân viên được nghỉ 12 ngày phép mỗi năm [c:1]."
    assert verify_answer(answer, _hits()).ok


def test_a_model_invented_opener_is_not_exempt():
    """Only the CLOSED list is exempt — an invented opener still needs a marker."""
    answer = "Chào bạn, câu hỏi hay lắm.\n\nNhân viên được nghỉ 12 ngày phép mỗi năm [c:1]."
    result = verify_answer(answer, _hits())
    assert not result.ok and result.reason == REASON_UNCITED_SENTENCE


# -- the existing four checks still hold (no regression) ----------------------


def test_no_marker_at_all_is_no_marker_reason():
    result = verify_answer("Nhân viên được nghỉ 12 ngày phép mỗi năm.", _hits())
    assert not result.ok and result.reason == REASON_NO_MARKER


def test_unknown_citation_still_fails():
    result = verify_answer("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:999].", _hits())
    assert not result.ok and result.reason == REASON_UNKNOWN_CITATION


def test_ungrounded_number_still_fails():
    result = verify_answer("Nhân viên được nghỉ 30 ngày phép mỗi năm [c:1].", _hits())
    assert not result.ok and result.reason == REASON_UNGROUNDED_CLAIM


def test_leftover_sentinel_still_fails():
    result = verify_answer("Nhân viên nghỉ cho «NAME_1» 12 ngày [c:1].", _hits())
    assert not result.ok and result.reason == REASON_LEFTOVER_SENTINEL


# -- the shared sentence splitter ---------------------------------------------


def test_split_sentences_keeps_grouped_numbers_whole():
    assert split_sentences("Mức là 1.500.000 đồng.") == ["Mức là 1.500.000 đồng."]


def test_split_sentences_breaks_on_terminal_punctuation():
    assert split_sentences("Câu một. Câu hai! Câu ba?") == ["Câu một.", "Câu hai!", "Câu ba?"]


@pytest.mark.parametrize("text", ["", "   "])
def test_split_sentences_empty(text):
    assert split_sentences(text) == []


def test_list_lead_in_line_needs_no_marker_when_the_list_is_cited():
    from services.runtime.ai.kb_answer_verify import _first_uncited_sentence

    ok = "Anh chị thực hiện theo các bước sau nè: ✨\n- Bước 1: mở app [c:1]\n- Bước 2: chọn mục [c:1]"
    assert _first_uncited_sentence(ok) is None
    # Not exempt: the next line is uncited, or the lead-in itself states a figure.
    assert _first_uncited_sentence("Các bước sau:\n- mở app") is not None
    assert _first_uncited_sentence("Được nghỉ 12 ngày như sau:\n- phép năm [c:1]") is not None


def test_lead_in_may_state_the_item_count_only():
    from services.runtime.ai.kb_answer_verify import _first_uncited_sentence

    two = "Anh chị có 2 cách để cập nhật nhé:\n- Qua app [c:1]\n- Qua email [c:1]"
    assert _first_uncited_sentence(two) is None
    wrong_count = "Anh chị có 3 cách để cập nhật nhé:\n- Qua app [c:1]\n- Qua email [c:1]"
    assert _first_uncited_sentence(wrong_count) is not None
    assert _first_uncited_sentence("Cụ thể:\n- Thưởng theo quý [c:2]") is None


def test_lead_in_before_bold_rows_is_exempt_when_rows_are_cited():
    from services.runtime.ai.kb_answer_verify import _first_uncited_sentence

    text = "Cụ thể mức thưởng như sau:\n**Tết Âm lịch:** theo kết quả kinh doanh [c:3]"
    assert _first_uncited_sentence(text) is None


def test_lead_in_as_last_sentence_of_a_cited_line():
    from services.runtime.ai.kb_answer_verify import _first_uncited_sentence

    text = ("Thưởng lên đến 2.500.000 đồng [c:9]. Cụ thể mức thưởng như sau:\n"
            "- Từ 12 - 24 tháng: 500.000 VNĐ [c:9].")
    assert _first_uncited_sentence(text) is None


def test_single_letter_abbreviation_does_not_split_a_sentence():
    from services.runtime.ai.kb_answer_verify import split_sentences

    assert split_sentences("Anh chị liên hệ P. Nhân sự để hỗ trợ [c:1].") == [
        "Anh chị liên hệ P. Nhân sự để hỗ trợ [c:1]."]


# ── T-14: progressive-streaming segmentation (stable_boundary) ───────────────

from services.runtime.ai.kb_answer_verify import (  # noqa: E402
    count_content_sentences,
    stable_boundary,
)


def test_stable_boundary_releases_a_finished_cited_sentence_with_a_successor():
    """A sentence is stable once a successor char proves it closed — and the cut
    includes its TRAILING marker (so the prefix verifier sees it as cited)."""
    text = "Nhân viên được nghỉ 12 ngày [c:1]. Thử việc được 6 ngày [c:1]."
    cut = stable_boundary(text, final=False)
    prefix = text[:cut]
    # The first sentence + its marker are released; the second (at EOF) is held.
    assert "12 ngày [c:1]." in prefix
    assert "6 ngày" not in prefix
    assert verify_answer(prefix, _hits("Nhân viên được nghỉ 12 ngày, thử việc 6 ngày.")).ok


def test_stable_boundary_holds_a_sentence_whose_trailing_marker_has_not_arrived():
    """The classic failure: a terminator at the buffer end BEFORE its ``[c:id]``
    streams. Releasing it would show an uncited sentence — so it is held until
    final, where the whole (now-cited) answer verifies."""
    partial = "Quyết định về chế độ nghỉ phép năm. "  # marker not here yet
    assert stable_boundary(partial, final=False) == 0  # held
    whole = "Quyết định về chế độ nghỉ phép năm [c:1]."
    assert stable_boundary(whole, final=True) == len(whole)


def test_stable_boundary_holds_an_open_list_until_its_block_closes():
    """A list lead-in + items are verifiable only as a whole (count + item
    citations), so a still-growing list is held mid-stream and released at final."""
    streaming = "Có 2 cách sau:\n- Cách A [c:1]\n"  # only one item so far
    assert stable_boundary(streaming, final=False) == 0
    full = "Có 2 cách sau:\n- Cách A [c:1]\n- Cách B [c:1]"
    assert stable_boundary(full, final=True) == len(full)


def test_stable_boundary_does_not_hold_a_literal_bracket_as_a_marker():
    """A literal ``[`` in prose (not a forming ``[c:``) must not stall the stream."""
    text = "Xem phụ lục [A] để biết thêm [c:1]. Phần sau nói rõ hơn [c:1]."
    cut = stable_boundary(text, final=False)
    assert "phụ lục [A]" in text[:cut] and "[c:1]." in text[:cut]


def test_count_content_sentences_ignores_markers_and_bullets():
    assert count_content_sentences("Nghỉ 12 ngày [c:1]. Báo trước 3 ngày [c:1].") == 2
    assert count_content_sentences("[c:1]") == 0
    assert count_content_sentences("- 12\n- 6") == 0


def test_list_ordinals_are_not_numeric_claims():
    from services.runtime.ai.kb_answer_verify import _strip_list_ordinals

    assert _strip_list_ordinals("**1. Nhân viên** được nghỉ 12 ngày") == "** Nhân viên** được nghỉ 12 ngày"
    assert _strip_list_ordinals("2) Bước hai\n10. Bước mười") == " Bước hai\n Bước mười"
    assert "12" in _strip_list_ordinals("Được nghỉ 12. ngày")  # mid-line number untouched


# ══════════════════════════════════════════════════════════════════════════════
# R-10 (spec ``kb-quality-wave-2``) — drop the uncited sentence, keep the rest
# ══════════════════════════════════════════════════════════════════════════════
#
# E-17 / N8: ``uncited_content_sentence`` was the reason for 10 of 17
# ``verify_failed`` turns on the real CI log. The verifier was right each time;
# throwing away the proven sentences with it was not. The salvage drops the
# offending sentence and re-runs THIS SAME verifier — nothing is relaxed, which is
# what ``test_the_verifier_itself_is_unchanged`` pins.

from services.runtime.ai import kb_verify_salvage as salvage_mod  # noqa: E402


def _salvage(answer, hits=None):
    hits = hits if hits is not None else _hits()
    return salvage_mod.salvage(answer, hits, verify_answer(answer, hits))


def test_one_uncited_sentence_does_not_kill_the_answer():
    """The red-when-removed gate named in the spec: revert the salvage and the
    whole turn goes back to ``verify_failed``."""
    answer = ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
              "Thật là tuyệt vời cho mọi người. "
              "Mức khoán là 1.500.000 đồng [c:1].")
    assert verify_answer(answer, _hits()).reason == REASON_UNCITED_SENTENCE
    rescued = _salvage(answer)
    assert rescued.ok
    assert rescued.result.ok and rescued.result.cited_ids == (1,)
    assert "12 ngày phép" in rescued.text and "1.500.000" in rescued.text
    assert "tuyệt vời" not in rescued.text
    assert rescued.dropped == ("Thật là tuyệt vời cho mọi người.",)


def test_the_salvaged_remainder_passes_the_unchanged_verifier():
    """Nothing is ever shown that the verifier has not certified in full."""
    answer = "Nghỉ 12 ngày phép mỗi năm [c:1]. Câu thêm không trích dẫn."
    rescued = _salvage(answer)
    assert rescued.ok
    assert verify_answer(rescued.text, _hits()).ok


def test_several_uncited_sentences_are_all_dropped():
    answer = ("Câu mở đầu không trích dẫn. "
              "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]. "
              "Câu bình luận thêm cũng không trích dẫn.")
    rescued = _salvage(answer)
    assert rescued.ok and len(rescued.dropped) == 2
    assert rescued.text.strip() == "Nhân viên được nghỉ 12 ngày phép mỗi năm [c:1]."


def test_an_answer_where_every_sentence_is_uncited_still_refuses():
    """Spec R-10: "mọi câu đều thiếu trích dẫn ⇒ giữ nguyên hành vi từ chối".

    The marker is on a line of its own, so the answer gets past the "no marker at
    all" check and the per-sentence rule is what rejects it. Dropping both content
    sentences would leave a bare marker, which VERIFIES (no claim, nothing
    uncited) and would ship as an ``answered`` turn with an empty reply — the
    content-sentence guard is what stops that.
    """
    answer = "[c:1]\nCâu một không trích dẫn. Câu hai cũng không có."
    assert verify_answer(answer, _hits()).reason == REASON_UNCITED_SENTENCE
    rescued = _salvage(answer)
    assert not rescued.ok
    assert not verify_answer("Nhân viên được nghỉ 12 ngày.", _hits()).ok


@pytest.mark.parametrize("answer,reason", [
    ("Nhân viên được nghỉ 12 ngày phép mỗi năm [c:999].", REASON_UNKNOWN_CITATION),
    ("Nhân viên được nghỉ 30 ngày phép mỗi năm [c:1].", REASON_UNGROUNDED_CLAIM),
    ("Nhân viên nghỉ cho «NAME_1» 12 ngày [c:1].", REASON_LEFTOVER_SENTINEL),
    ("Nhân viên được nghỉ 12 ngày phép mỗi năm.", REASON_NO_MARKER),
])
def test_only_an_uncited_sentence_is_salvageable(answer, reason):
    """A fabricated id, an ungrounded figure or a leaked sentinel are defects of
    the answer's SUBSTANCE — dropping a sentence would hide them."""
    result = verify_answer(answer, _hits())
    assert result.reason == reason
    assert not salvage_mod.salvage(answer, _hits(), result).ok


def test_a_list_that_loses_its_counted_item_is_not_salvaged():
    """Removing a line can invalidate the lead-in that counts it; the re-verify
    catches that as an ungrounded claim, so the turn refuses. No special case."""
    hits = _hits("Có 2 cách: qua app và qua email.")
    answer = ("Anh chị có 2 cách nhé:\n"
              "- Qua app [c:1]\n"
              "- Qua email, nhưng câu này không có trích dẫn\n")
    rescued = salvage_mod.salvage(answer, hits, verify_answer(answer, hits))
    assert not rescued.ok


def test_the_persona_frame_lines_survive_a_salvage():
    opener = persona.FAQ_OPENERS[0]
    answer = (f"{opener}\n\nNhân viên được nghỉ 12 ngày phép mỗi năm [c:1].\n\n"
              "Câu bình luận không trích dẫn.")
    rescued = _salvage(answer)
    assert rescued.ok and opener in rescued.text


def test_the_verifier_itself_is_unchanged_by_the_salvage():
    """R-25 / §13.3: the salvage must not have loosened a single assertion — the
    original text still fails, with the same reason."""
    answer = "Nghỉ 12 ngày phép mỗi năm [c:1]. Câu thêm không trích dẫn."
    result = verify_answer(answer, _hits())
    assert not result.ok and result.reason == REASON_UNCITED_SENTENCE
    assert not verify_answer("Nghỉ 30 ngày [c:1].", _hits()).ok
    assert not verify_answer("Nghỉ 12 ngày.", _hits()).ok


def test_salvage_terminates_on_a_wall_of_uncited_prose():
    answer = " ".join(f"Câu số {i} không có trích dẫn nào." for i in range(40))
    rescued = _salvage(answer + " Nghỉ 12 ngày phép mỗi năm [c:1].")
    # Bounded work: either it clears within MAX_DROPS or it refuses — never loops.
    assert isinstance(rescued.ok, bool) and len(rescued.dropped) <= salvage_mod.MAX_DROPS


def test_the_composer_actually_calls_the_salvage():
    """Wiring gate: a salvage nobody calls is the E-11 defect in a new costume
    (a backstop that existed and was never reached).

    Asserted on the code object rather than through the streaming harness,
    because the full composer path (LLM stream double + PG + hits) is exercised
    by ``test_kb_progressive`` / ``test_kb_answer_cascade``, which belong to
    other slices; what this file can own is that the one verify-failure branch
    still routes through the salvage before refusing.
    """
    from services.runtime.ai import kb_answer_progressive as progressive

    assert "salvage" in progressive._emit_verified.__code__.co_names
    assert progressive.salvage is salvage_mod


# ══════════════════════════════════════════════════════════════════════════════
# R-15 — "ngoài phạm vi" / "sổ của chính mình" are NOT documentation gaps
# ══════════════════════════════════════════════════════════════════════════════
#
# Measured on the retrieval bench 2026-10-16: every ``out_of_scope`` turn (6/6
# main, 2/2 held-out) and 7 of 9 ``transactional`` turns wrote a ``kb_unanswered``
# row, invisibly — the per-kind pass-rate was already 1.0. The recognisers are
# read only on the already-failed path, so a false positive costs a refusal's
# wording, never an answer; these tests pin BOTH directions.

from services.runtime.ai import kb_intent_guards as guards  # noqa: E402


@pytest.mark.parametrize("question,kind", [
    ("giá vàng hôm nay bao nhiêu", "market"),
    ("giá cổ phiếu hôm nay là bao nhiêu", "market"),
    ("thời tiết cuối tuần này thế nào", "weather"),
    ("mai trời mưa không ta", "weather"),
    ("gợi ý quán cà phê gần đây", "consumer"),
    ("tối nay có phim gì hay", "consumer"),
    ("dịch giúp tôi câu này sang tiếng Anh với", "text_service"),
    ("dịch giúp em đoạn này sang tiếng anh với ạ cảm ơn", "text_service"),
])
def test_out_of_scope_is_not_a_documentation_gap(question, kind):
    assert guards.off_corpus_class(question) == kind


@pytest.mark.parametrize("question", [
    # Real content gaps from the spec's "thiếu NỘI DUNG" list — these MUST stay
    # filed, which is the whole point of the backlog.
    "long châu có quy định nghỉ phép năm không",
    "vũng tàu cũ thuộc hcm 1 hay hcm 2",
    "chế độ ngày 1/6 cho con cbnv thế nào",
    "công thức lương khối shop tính ra sao",
    "hướng dẫn wifi công ty ở đâu",
    # Ordinary policy questions.
    "phép năm được mấy ngày",
    "công tác phí đi tỉnh tính thế nào",
    "mức hỗ trợ xăng xe luân chuyển là bao nhiêu",
])
def test_a_real_content_gap_is_never_reclassified(question):
    assert guards.off_corpus_class(question) == ""
    assert not guards.asks_about_own_record(question)


@pytest.mark.parametrize("question", [
    "tôi còn bao nhiêu ngày phép",
    "em còn mấy ngày phép",
    "kiểm tra giúp em số ngày phép còn lại của em với",
    "anh chị check giúp em xem tới thời điểm này em còn bao nhiêu ngày phép chưa dùng với ạ",
    "cho em xem bảng lương tháng này của em với ạ",
    "tạo đơn xin nghỉ phép giúp tôi",
    "đăng ký nghỉ phép giúp em",
    # The R-29 rewrite makes a follow-up standalone before this is read, so the
    # resolved form is what the recogniser sees.
    "của em thì còn mấy ngày phép",
])
def test_an_own_record_question_routes_to_the_leave_tools(question):
    """Spec D-4: a balance is a TOOL answer, never a policy entitlement quoted as
    the asker's own figure, and never a missing document."""
    assert guards.asks_about_own_record(question)


@pytest.mark.parametrize("question", [
    "log đơn nghỉ phép thì làm ở đâu",
    "mình muốn log đơn nghỉ phép cho ngày mai thì làm ở đâu",
    "xem ngày phép còn lại ở đâu",
    "quy trình xin nghỉ phép thế nào",
])
def test_asking_where_a_procedure_lives_stays_a_policy_question(question):
    """``asks_for_information`` wins: a document can and should answer "where do
    I do this", so the turn keeps filing a gap when nothing covers it. One
    definition of that predicate, reused — not a second, drifting copy."""
    assert not guards.asks_about_own_record(question)
    assert guards.asks_for_information(question)


# ── R-15, the BEHAVIOUR: what reaches ``kb_unanswered`` and which tier ────────
#
# The recogniser tests above prove the classification; these prove the
# CONSEQUENCE, which is what R-15's acceptance is written in ("mọi câu nhãn đó
# cho verdict/tier ngoài-phạm-vi, không ghi ``kb_unanswered``. Câu thiếu NỘI DUNG
# thật vẫn ghi"). Both doors are covered: the generic backstop in
# ``kb_answer_store.log_unanswered`` and the classifying door
# ``kb_answer_frames.refuse``.
#
# No DB: the backlog write is observed through a recording connection, so the
# assertion is "was an INSERT even attempted", not "is a row there" — stronger,
# because ``log_unanswered`` swallows write failures by design (a lost
# improvement signal must never retract a correct refusal).
#
# The spec names ``test_kb_answer_cascade.py`` for this gate; that file belongs to
# slice 2-B and is at its 800-LOC budget, so the gate lives here, next to the
# recognisers it exercises — one home for R-15.

from types import SimpleNamespace  # noqa: E402

from services.runtime.ai import kb_answer_frames as frames  # noqa: E402
from services.runtime.ai import kb_answer_store as kbstore  # noqa: E402
from services.runtime.knowledge import conflict_gate  # noqa: E402

CONTENT_GAP_QUESTION = "long châu có quy định nghỉ phép năm không"


class _RecordingCursor:
    def __init__(self, sink):
        self._sink = sink

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self._sink.append((sql, params))

    def fetchone(self):
        return {"id": 1}


class _RecordingConn:
    """Records every statement so a test can assert nothing was even attempted."""

    def __init__(self):
        self.statements: list[tuple[str, object]] = []

    def cursor(self):
        return _RecordingCursor(self.statements)

    def commit(self):
        self.statements.append(("COMMIT", None))

    def rollback(self):  # pragma: no cover — only on a write failure
        self.statements.append(("ROLLBACK", None))


def _file_backlog(question, *, reason="kb_no_evidence", tier="T2_gate"):
    conn = _RecordingConn()
    kbstore.log_unanswered(
        conn, "long_chau", question_redacted=question, reason=reason,
        stopped_at_tier=tier, intent="policy_question", top_score=0.4,
    )
    return conn.statements


@pytest.mark.parametrize("question", [
    "giá cổ phiếu FRT hôm nay bao nhiêu",
    "thời tiết cuối tuần này thế nào",
    "dịch giúp em đoạn này sang tiếng anh với",
    "em còn bao nhiêu ngày phép",
    "tạo đơn xin nghỉ phép giúp tôi",
])
def test_the_backlog_door_refuses_a_non_gap(question):
    """R-15: these never become a documentation hole, even though the router
    labels them ``policy_question`` (the kNN bar is deliberately high)."""
    assert _file_backlog(question) == []


def test_the_backlog_door_still_files_a_real_content_gap():
    """The control. Remove the R-15 check and this stays green; remove the
    BACKLOG_INTENTS check or over-reach the recognisers and it goes red."""
    statements = _file_backlog(CONTENT_GAP_QUESTION)
    assert any("INSERT INTO kb_unanswered" in sql for sql, _ in statements)
    assert ("COMMIT", None) in statements


def _turn(question, conn=None):
    """Smallest turn ``refuse`` reads — identity fields only, no DB round-trip."""
    return SimpleNamespace(
        conn=conn if conn is not None else _RecordingConn(),
        tenant_id="long_chau", user_sub="nv.r15", turn_id="t-r15",
        conversation_id="c-r15",
        intent="policy_question", standalone_question="", search_question=question,
        clean_question=question, redacted_question=question, redacted_search_question=question,
        elapsed=lambda: 0.01,
    )


@pytest.fixture()
def _no_transcript_write(monkeypatch):
    """``emit_done`` persistence is not what these assert — stub the one call."""
    monkeypatch.setattr(kbstore, "insert_message", lambda *a, **k: 1)
    monkeypatch.setattr(frames.store, "insert_message", lambda *a, **k: 1)


@pytest.mark.parametrize("question,tier,said", [
    ("giá cổ phiếu FRT hôm nay bao nhiêu", frames.TIER_OUT_OF_SCOPE,
     persona.OUT_OF_SCOPE_REPLY),
    ("em còn bao nhiêu ngày phép", frames.TIER_ACTION,
     persona.ACTION_NOT_SUPPORTED_REPLY),
])
def test_refuse_reclassifies_and_files_nothing(question, tier, said,
                                               _no_transcript_write):
    """The classifying door: the TIER carries the outcome (out-of-scope vs the
    leave tools' transactional path), the employee is told WHICH of the two it
    was, the verdict stays ``abstained``, and the backlog is not touched at all.
    """
    conn = _RecordingConn()
    frame = frames.refuse(
        _turn(question, conn), tier="T2_gate", verdict=frames.VERDICT_ABSTAINED,
        body=persona.REFUSAL_NO_EVIDENCE, reason="kb_no_evidence", top_score=0.4,
    )
    assert frame["data"]["tier"] == tier
    assert frame["data"]["verdict"] == frames.VERDICT_ABSTAINED
    assert said[:40] in frame["data"]["reply"]
    assert persona.REFUSAL_NO_EVIDENCE[:40] not in frame["data"]["reply"]
    assert conn.statements == []


def test_the_transactional_turn_is_routed_to_the_intent_gateway(_no_transcript_write):
    """kb-v2-port T-11: v2 ended this turn with ``hr_leave_tools``' "đi đâu tiếp".

    v3 does not port that tool (the leave card is out of scope): a leave REQUEST is
    an effectful ``workflow:``/``action:`` label of the Intent Gateway (ADR-0064),
    routed before the ``kb:*`` branch is ever entered. So the KB refusal keeps v2's
    tier and copy but carries NO next step — a KB-side HR path would be a second path.
    Red when a next step reappears on the KB turn, or when the gateway stops owning
    the effectful label families.
    """
    from services.runtime.intent import labels

    frame = frames.refuse(
        _turn("em còn bao nhiêu ngày phép", _RecordingConn()), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body=persona.REFUSAL_NO_EVIDENCE,
        reason="kb_no_evidence",
    )
    assert frame["data"]["tier"] == frames.TIER_ACTION
    assert frame["data"]["next_step"] is None
    assert "chưa kết nối" not in frame["data"]["reply"]
    assert labels.is_effectful_prefix("workflow:wf_leave_request")
    assert labels.kind_of("workflow:wf_leave_request") == "run_workflow"
    assert not labels.is_effectful_prefix(labels.FALLBACK_LABEL)


def test_a_non_transactional_turn_has_no_next_step(_no_transcript_write):
    """Only the action tier gets one — otherwise the HR seam is touched per turn."""
    frame = frames.refuse(
        _turn("giá cổ phiếu FRT hôm nay bao nhiêu", _RecordingConn()), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body=persona.OUT_OF_SCOPE_REPLY,
        reason="kb_no_evidence",
    )
    assert frame["data"]["tier"] == frames.TIER_OUT_OF_SCOPE
    assert frame["data"]["next_step"] is None


def test_the_kb_turn_never_reaches_an_hr_source(_no_transcript_write):
    """v2 guarded a broken HR adapter here; v3 has no KB-side HR adapter to break.

    The KB answer path must not import an HR tool at all — the action path is the
    Intent Gateway's. Red when ``kb_answer_frames`` or ``kb_intent_guards`` grows one.
    """
    import inspect

    from services.runtime.ai import kb_intent_guards

    for module in (frames, kb_intent_guards):
        source = inspect.getsource(module)
        assert "hr_leave_tools" not in source.split('"""')[-1]
        assert "import hr_" not in source and "tools.hr_" not in source


def test_refuse_still_files_a_real_content_gap(_no_transcript_write):
    conn = _RecordingConn()
    frames.refuse(
        _turn(CONTENT_GAP_QUESTION, conn), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body="unused", reason="kb_no_evidence",
    )
    assert any("INSERT INTO kb_unanswered" in sql for sql, _ in conn.statements)


@pytest.mark.parametrize("reason", [
    frames.REASON_ASK_BACK_LIMIT, conflict_gate.REASON_OPEN_CONFLICT,
])
def test_a_reason_that_proves_the_question_is_in_domain_keeps_its_tier(
        reason, _no_transcript_write):
    """An open conflict means two documents DO answer and disagree; the ask-back
    budget means we asked five times. Both are in-domain by construction, so the
    off-corpus recogniser must not get a vote on the TIER — the employee keeps the
    explanation that fits (conflict / "we asked enough"), never "outside my
    corpus", even on a question whose wording the recogniser would match.

    The two layers divide cleanly and on purpose: the TIER (what the employee is
    told) is decided here by reason-and-class, while whether a BACKLOG row exists
    is decided in one place only — by the question class in
    ``log_unanswered``. So this turn keeps its tier and still writes nothing; the
    positive write case is the control below.
    """
    conn = _RecordingConn()
    frame = frames.refuse(
        _turn("giá cổ phiếu FRT hôm nay bao nhiêu", conn), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body=persona.REFUSAL_CONFLICT,
        reason=reason,
    )
    assert frame["data"]["tier"] == "T2_gate"
    assert persona.REFUSAL_CONFLICT[:40] in frame["data"]["reply"]
    assert conn.statements == []


@pytest.mark.parametrize("reason", [
    frames.REASON_ASK_BACK_LIMIT, conflict_gate.REASON_OPEN_CONFLICT,
])
def test_an_in_domain_reason_on_a_real_question_still_files(reason,
                                                           _no_transcript_write):
    """The control for the test above: same reasons, ordinary question ⇒ the row
    is written, so the exemption above costs nothing on the real traffic."""
    conn = _RecordingConn()
    frames.refuse(
        _turn(CONTENT_GAP_QUESTION, conn), tier="T2_gate",
        verdict=frames.VERDICT_ABSTAINED, body=persona.REFUSAL_CONFLICT,
        reason=reason,
    )
    assert any("INSERT INTO kb_unanswered" in sql for sql, _ in conn.statements)


def test_an_answered_turn_is_never_reclassified(_no_transcript_write):
    """``_not_a_gap`` is read on the already-failed path only — the cost argument
    the recognisers rest on. A non-``abstained`` verdict keeps its tier."""
    frame = frames.refuse(
        _turn("em còn bao nhiêu ngày phép"), tier="T1_faq",
        verdict=frames.VERDICT_NEEDS_CLARIFY, body="unused", reason="kb_no_evidence",
    )
    assert frame["data"]["tier"] == "T1_faq"
