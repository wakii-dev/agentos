"""#3051 — a PDF keeps the page's line breaks, so one sentence spans several lines.

The proposer copies ONE line as its span; :func:`faq_gen.expand_to_sentence` must widen it
across a SOFT break (a line wrapped mid-sentence) and stop at a HARD one (end of sentence,
list item, table row, blank line). The served answer joins soft breaks with a space, and the
widened span still passes gate condition 1 (``faq_gate.verify_spans``).

Cases are the live #414 "Quy định về việc chấm công dành cho khối BO" sections (10/12),
where 8/24 generated answers were served cut mid-sentence.
"""
from __future__ import annotations

import pytest

ART3 = ("Điều 3: Nguyên tắc chấm công\n"
        "- Dữ liệu chấm công trên hệ thống nội bộ – App EHO (EHO) của Công ty là căn cứ duy nhất để\n"
        "ghi nhận ngày công.\n"
        "- Cán bộ nhân viên có trách nhiệm tự chấm công đúng thời gian, đúng danh tính.\n"
        "- Trưởng bộ phận chịu trách nhiệm giám sát tính tuân thủ của CBNV trực thuộc.")
ART4 = ("1. Thời gian chấm công và ghi nhận ngày công\n"
        "- EHO chỉ mặc định ghi nhận và tự động duyệt đủ giờ công khi CBNV chấm công muộn nhất\n"
        "là 30 phút so với giờ bắt đầu làm việc theo quy định.\n"
        "- Công ty không yêu cầu chấm công ra về, trừ trường hợp đặc thù được Trưởng bộ phận yêu\n"
        "cầu.")
ART5 = ("- Các Phòng/ Ban/ Trung tâm/ Đơn vị và tất cả các Cán bộ nhân viên thuộc Khối BO có trách\n"
        "nhiệm cài đặt App EHO của Công ty để chấm công và tuân thủ đúng theo Quy định này.")
TABLE = "|Cột 3: 1.500.000|\nCột 4: Trưởng ca\n- Mục A\n- Mục B"


@pytest.mark.parametrize("text,span,expected", [
    (ART3, "- Dữ liệu chấm công trên hệ thống nội bộ – App EHO (EHO) của Công ty là căn cứ duy nhất để",
     "- Dữ liệu chấm công trên hệ thống nội bộ – App EHO (EHO) của Công ty là căn cứ duy nhất để "
     "ghi nhận ngày công."),
    (ART4, "là 30 phút so với giờ bắt đầu làm việc theo quy định.",
     "- EHO chỉ mặc định ghi nhận và tự động duyệt đủ giờ công khi CBNV chấm công muộn nhất "
     "là 30 phút so với giờ bắt đầu làm việc theo quy định."),
    (ART5, "nhiệm cài đặt App EHO của Công ty để chấm công và tuân thủ đúng theo Quy định này.",
     "- Các Phòng/ Ban/ Trung tâm/ Đơn vị và tất cả các Cán bộ nhân viên thuộc Khối BO có trách "
     "nhiệm cài đặt App EHO của Công ty để chấm công và tuân thủ đúng theo Quy định này."),
])
def test_span_widens_across_a_soft_line_break(text, span, expected):
    from services.runtime.knowledge.faq_gen import expand_to_sentence
    from services.runtime.knowledge.soft_wrap import unwrap

    assert unwrap(expand_to_sentence(span, text)) == expected


def test_widening_stops_at_hard_breaks():
    """A finished sentence, the next list item and a table row stay their own lines."""
    from services.runtime.knowledge.faq_gen import expand_to_sentence

    assert expand_to_sentence("- Cán bộ nhân viên có trách nhiệm tự chấm công đúng thời gian, "
                              "đúng danh tính.", ART3) == (
        "- Cán bộ nhân viên có trách nhiệm tự chấm công đúng thời gian, đúng danh tính.")
    assert expand_to_sentence("Cột 4: Trưởng ca", TABLE) == "Cột 4: Trưởng ca"
    assert expand_to_sentence("- Mục A", TABLE) == "- Mục A"


def test_unwrap_joins_only_soft_breaks():
    from services.runtime.knowledge.soft_wrap import unwrap

    assert unwrap("Trưởng bộ\nphận duyệt công.\n- Mục A\n- Mục B") == \
        "Trưởng bộ phận duyệt công.\n- Mục A\n- Mục B"
    assert unwrap(TABLE) == TABLE                       # table rows / fields untouched
    assert unwrap("Ban điều hành\nCông ty") == "Ban điều hành\nCông ty"   # not lower→lower


def test_widened_span_still_passes_the_verbatim_gate():
    """Gate condition 1 compares whitespace-normalised text, so the joined answer is still
    the source's own words."""
    from services.runtime.knowledge import faq_gate as gate
    from services.runtime.knowledge.faq_gen import expand_to_sentence

    wide = expand_to_sentence("là 30 phút so với giờ bắt đầu làm việc theo quy định.", ART4)
    assert gate.verify_spans(ART4, [wide]).ok


def test_served_answer_joins_soft_breaks():
    """What T1 serves (``answer_from_spans`` / ``kb_answer_router._answer_text``) reads as one
    sentence, while ``answer_spans`` stay the verbatim extract."""
    from services.runtime.ai.kb_answer_router import _answer_text
    from services.runtime.knowledge.faq_store import answer_from_spans

    span = ("- Dữ liệu chấm công trên hệ thống nội bộ – App EHO (EHO) của Công ty là căn cứ duy "
            "nhất để\nghi nhận ngày công.")
    joined = ("- Dữ liệu chấm công trên hệ thống nội bộ – App EHO (EHO) của Công ty là căn cứ duy "
              "nhất để ghi nhận ngày công.")
    assert answer_from_spans([span]) == joined
    assert _answer_text({"answer_spans": [span], "answer": ""}) == joined


@pytest.mark.parametrize("prev,nxt,soft", [
    ("đúng thời gian,", "đúng danh tính.", True),        # comma-ended line wraps
    ("- EHO chỉ mặc định ghi nhận", "là 30 phút", True),  # a wrapped list item still wraps
    ("ghi nhận ngày công.", "tiếp theo", False),          # sentence ended
    ("các trường hợp sau", "a) nghỉ phép năm", False),    # next line is a numbered item
    ("các trường hợp sau", "1. nghỉ phép", False),
    ("i) nghỉ ốm", "ii) nghỉ phép năm", False),          # roman numbering (review pass 1)
    ("## Chế độ nghỉ phép năm", "nhân viên được nghỉ 12 ngày", False),  # heading ≠ body
    ("cột một | cột hai", "tiếp", False),                 # table row
    ("trước", "", False),                                 # blank line
    ("Ban điều hành", "Công ty", False),                  # upper-case start
])
def test_is_soft_break(prev, nxt, soft):
    from services.runtime.knowledge.soft_wrap import is_soft_break

    assert is_soft_break(prev, nxt) is soft


def test_numbered_items_stay_separate():
    from services.runtime.knowledge.faq_gen import expand_to_sentence
    from services.runtime.knowledge.soft_wrap import unwrap

    text = "Gồm các trường hợp sau\na) nghỉ phép năm\nb) nghỉ ốm"
    assert expand_to_sentence("a) nghỉ phép năm", text) == "a) nghỉ phép năm"
    assert unwrap(text) == text


def test_widening_across_a_comma_ended_line():
    from services.runtime.knowledge.faq_gen import expand_to_sentence

    text = "Nhân viên chấm công đúng giờ,\nđúng danh tính.\n- Mục khác"
    assert expand_to_sentence("đúng danh tính.", text) == \
        "Nhân viên chấm công đúng giờ,\nđúng danh tính."


@pytest.mark.parametrize("span,expected", [
    # the model rejoined the PDF-wrapped line with a space and dropped the full stop
    ("Cán bộ Nhân viên thông báo ngay trong ngày cho Trưởng bộ phận hoặc muộn nhất là ngày "
     "cuối cùng của tháng có phát sinh quên chấm công",
     "- Cán bộ Nhân viên thông báo ngay trong ngày cho Trưởng bộ phận hoặc muộn nhất là ngày "
     "cuối cùng của tháng có phát sinh quên chấm công."),
    # it started mid-sentence on the continuation line
    ("xem xét xử lý kỷ luật lao động theo Nội quy lao động và Bộ luật Lao động.",
     "- Các hành vi gian lận chấm công: nhờ chấm công hộ, chấm công hộ, dùng thiết bị giả lập, "
     "thay đổi dữ liệu, duyệt công/kéo công sai quy định … xem xét xử lý kỷ luật lao động theo "
     "Nội quy lao động và Bộ luật Lao động."),
])
def test_span_rejoined_by_the_model_is_still_widened(span, expected):
    """Live #416 (10/12): 3/26 answers stayed cut because the model's span replaced the
    source newline with a space, so the exact ``find`` missed and nothing was widened."""
    from services.runtime.knowledge import faq_gate as gate
    from services.runtime.knowledge.faq_gen import expand_to_sentence
    from services.runtime.knowledge.soft_wrap import unwrap

    text = ("2. Trường hợp quên chấm công\n"
            "- Cán bộ Nhân viên thông báo ngay trong ngày cho Trưởng bộ phận hoặc muộn nhất là ngày\n"
            "cuối cùng của tháng có phát sinh quên chấm công.\n"
            "- Các hành vi gian lận chấm công: nhờ chấm công hộ, chấm công hộ, dùng thiết bị giả lập, thay\n"
            "đổi dữ liệu, duyệt công/kéo công sai quy định … xem xét xử lý kỷ luật lao động theo Nội quy\n"
            "lao động và Bộ luật Lao động.")
    wide = expand_to_sentence(span, text)
    assert wide in text                      # verbatim slice of the source
    assert unwrap(wide) == expected
    assert gate.verify_spans(text, [wide]).ok


def test_span_absent_from_the_text_is_returned_unchanged():
    from services.runtime.knowledge.faq_gen import expand_to_sentence

    assert expand_to_sentence("không có trong văn bản", "Một câu khác.") == "không có trong văn bản"
