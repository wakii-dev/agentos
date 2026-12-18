"""#2966 B07 — an ask-back never offers an OFF-TOPIC case (spec ``kb-clarify-on-topic``).

CI 2026-12: "Chính sách nghỉ không lương" was asked back with three policies sharing only
the words "Chính sách" — product returns, a family-care programme and a laptop-purchase
policy. Two generic gaps let them through: folding merged "lương" (salary) with "lượng"
(quantity) and "nghỉ" (leave) with "nghị", and the policy-KIND noun "chính sách" counted
as the topic (it even made the three titles one "family").

Fixtures are SYNTHETIC and PII-clean: they keep only the words of the real sections that
mattered (a "số lượng" clause, a "Chất lượng" department, a "ngày nghỉ việc" refund row).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_branch_family as family
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai.kb_clarify_terms import (
    mark_key, offerable, on_topic, specific_topic, topic_terms,
)

RETURNS = "Chính sách đổi trả sản phẩm tại chuỗi nhà thuốc"
FAMILY = "Chính sách Gia đình là số 1"
LAPTOP = "Chính sách hỗ trợ mua máy tính xách tay 2026"
OFF_TOPIC = {
    RETURNS: "Đổi trả sản phẩm\nÁp dụng với các trường hợp sai thông tin, số lượng, sai hóa "
             "đơn. Khách hàng được đổi trả trong 30 ngày kể từ ngày mua.",
    FAMILY: "Quyền lợi thành viên\nKhi có sự thay đổi số lượng thành viên (thêm/bớt) cần báo "
            "Trung tâm Đảm bảo Chất lượng. Chính sách áp dụng cho nhân viên chính thức.",
    LAPTOP: "Điều 7. Hoàn trả\nThời gian làm việc (tính từ ngày xuất máy đến ngày nghỉ việc) "
            "| Số tiền hoàn trả cho công ty theo chính sách hỗ trợ.",
}
ON_TOPIC = {
    "Quy chế nghỉ phép": "Người lao động được nghỉ không lương tối đa 30 ngày mỗi năm khi có "
                         "lý do chính đáng. Cán bộ quản lý nghỉ phép năm 14 ngày.",
    "Công tác phí theo cấp bậc": "Mức công tác phí mỗi ngày đi công tác theo cấp bậc.",
    "Chính sách luân chuyển": "Nhân viên luân chuyển công tác được hỗ trợ chi phí chuyển đến.",
}
REPRO = ("Chính sách nghỉ không lương", "chính sách công tác phí",
         "chính sách nghỉ phép cho cán bộ quản lí", "chính sách luân chuyển")


def _hit(section_id, document_id, title, path, text, score):
    return {"section_id": section_id, "document_id": document_id, "title": title,
            "section_path": path, "text": text, "score": score, "chunk_id": section_id}


def _off_topic_hits() -> list[dict]:
    return [_hit(10 + n, n, title, "Điều 1", text, 0.03 - n * 0.0001)
            for n, (title, text) in enumerate(OFF_TOPIC.items(), start=1)]


def test_folding_alone_matched_the_incident_sections():
    """The gap itself: the folded topic bar the ask-back used accepts all three."""
    terms = topic_terms(REPRO[0])
    assert {"chinh", "sach", "nghi", "luong"} == set(terms)


def test_marks_tell_merged_words_apart_but_not_tone_placement():
    assert mark_key("lương") != mark_key("lượng")
    assert mark_key("nghỉ") != mark_key("nghị")
    assert mark_key("hoà") == mark_key("HÒA")
    assert mark_key("Đổi") == mark_key("đổi") != mark_key("dội")


def test_generic_policy_nouns_are_not_the_topic():
    assert [t for t, _ in specific_topic("Chính sách nghỉ không lương")] == ["nghi", "luong"]
    assert [t for t, _ in specific_topic("quy định về công tác phí")] == ["cong", "tac", "phi"]
    assert specific_topic("chính sách") == ()
    # a lone syllable of the phrase stays a topic word ("sách" = book)
    assert [t for t, _ in specific_topic("mượn sách thư viện")] == ["muon", "sach", "thu", "vien"]


@pytest.mark.parametrize("question", REPRO)
@pytest.mark.parametrize("title", list(OFF_TOPIC))
def test_incident_sections_are_off_topic(question, title):
    assert not on_topic(f"{title}\n{OFF_TOPIC[title]}", question)


@pytest.mark.parametrize("question,title", [
    (REPRO[0], "Quy chế nghỉ phép"),
    (REPRO[1], "Công tác phí theo cấp bậc"),
    (REPRO[2], "Quy chế nghỉ phép"),
    (REPRO[3], "Chính sách luân chuyển"),
    ("chinh sach nghi khong luong", "Quy chế nghỉ phép"),  # typed without marks: folded
])
def test_real_subjects_stay_on_topic(question, title):
    assert on_topic(f"{title}\n{ON_TOPIC[title]}", question)


def test_family_of_policy_titles_offers_no_off_topic_case():
    """The incident path: "Chính sách" made the three titles a family of cases."""
    decision = family.decide(_off_topic_hits(), question=REPRO[0])
    assert decision is None or not clarify.real_options(decision.options)


@pytest.mark.parametrize("question", REPRO)
def test_no_producer_offers_an_off_topic_case(question):
    hits = _off_topic_hits()
    for options in (clarify.detect(hits, question=question),
                    clarify.topics(hits, question=question),
                    clarify.decide(hits, question=question).options):
        assert not clarify.real_options(options)


def test_on_topic_cases_are_still_offered():
    hits = [_hit(10 + n, n, title, "Điều 1", text, 0.03)
            for n, (title, text) in enumerate(
                [("Chính sách nghỉ không lương - Nhân viên chính thức",
                  "Nhân viên chính thức được nghỉ không lương tối đa 30 ngày."),
                 ("Chính sách nghỉ không lương - Cộng tác viên",
                  "Cộng tác viên được nghỉ không lương tối đa 10 ngày.")], start=1)]
    decision = family.decide(hits, question=REPRO[0])
    assert decision is not None
    assert [o.label for o in clarify.real_options(decision.options)] == [
        "Nhân viên chính thức", "Cộng tác viên"]
    assert len(offerable(
        [type("S", (), {"document_title": h["title"], "path": "", "text": h["text"]})()
         for h in hits], REPRO[0])) == 2
