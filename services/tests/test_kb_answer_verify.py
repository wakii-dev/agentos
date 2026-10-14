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
