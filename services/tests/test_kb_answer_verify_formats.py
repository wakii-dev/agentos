"""Verifier FORMAT normalisation — the two false-reject groups reproduced from the
golden set on 2026-10-12 (stage-1-E of ``kb-dialog-quality``).

Both groups were answers the composer had grounded correctly but the verifier
rejected on a SPELLING of the citation contract, so the employee saw the refusal
copy instead of a proven answer. Fixtures are the real composed answers from the
reproduction run (api pod, tenant ``fptshop``):

``G-a`` multi-id marker  — the model groups a multi-source sentence's ids into one
    bracket (``[c:1481, 1480]``). ``CITATION_RE`` required ``]`` straight after the
    digits, so the marker was neither parsed NOR stripped: its chunk ids reached the
    claim extractor as policy figures ⇒ ``claim_not_in_cited_chunk`` on digits the
    model never claimed.
``G-b`` list lead-in figure — the lead-in could state ONLY the item count, so the
    Vietnamese "one of N" idiom ("lựa chọn 1 trong 2 hình thức sau:") and a numeral
    inside a benefit name ("trợ cấp 1 lần") denied the exemption ⇒
    ``uncited_content_sentence``.

Each group has a test that is RED when its fix is reverted, plus a test proving the
core rule did NOT move: a figure that is not provable in the chunks the sentence's
own block cites still fails, and an unretrieved id inside a multi-id marker still
fails (the marker fix makes id checking STRICTER, not looser).

    bash tmp/pgtest.sh services/tests/test_kb_answer_verify_formats.py -q -p no:cacheprovider
"""
from __future__ import annotations

from services.runtime.ai.kb_answer_verify import (
    REASON_UNCITED_SENTENCE,
    REASON_UNGROUNDED_CLAIM,
    REASON_UNKNOWN_CITATION,
    _first_uncited_sentence,
    parse_markers,
    stable_boundary,
    strip_markers,
    to_display_text,
    verify_answer,
)

# ── G-a: a multi-id marker is one citation of several chunks ─────────────────

#: Real chunk text behind the reproduced failure (Q&A sheet row 71).
_C1481 = ("- CÂU HỎI: Làm sao biết cá nhân đang có FPT Care không?\n"
          "- TRẢ LỜI: Có 02 cách kiểm tra: - Kiểm tra mail thông báo từ Bannhansu "
          "về việc tham gia FPT Care - Kiểm tra tại màn hình thông tin cá nhân "
          "trên Inside (mục FPTCare: Có/Không)")
_C1480 = "- TRẢ LỜI: Thông tin FPT Care hiển thị tại mục FPTCare trên Inside."

_MULTI_ID_HITS = [{"chunk_id": 1481, "text": _C1481}, {"chunk_id": 1480, "text": _C1480}]

#: The answer the composer actually produced for "lam sao bit ca nhan dang co FPT Care ko".
_MULTI_ID_ANSWER = (
    "Anh chị có 02 cách để kiểm tra xem mình có đang có FPT Care không nè:\n"
    "- Kiểm tra mail thông báo từ Bannhansu về việc tham gia FPT Care [c:1481]\n"
    "- Kiểm tra tại màn hình thông tin cá nhân trên Inside, tại mục FPTCare xem "
    "là Có hoặc Không [c:1481, 1480]"
)


def test_multi_id_marker_parses_every_id_it_names():
    """RED before the fix: ``findall`` required ``]`` after the digits, so a
    comma-separated bracket yielded NO ids at all."""
    assert parse_markers("Một ý [c:1481, 1480] và ý khác [c:9].") == [1481, 1480, 9]


def test_multi_id_marker_tolerates_drifting_whitespace():
    assert parse_markers("[c: 1481 ,1480 ]") == [1481, 1480]


def test_multi_id_marker_digits_are_not_read_as_policy_figures():
    """RED before the fix: the unrecognised bracket survived ``strip_markers``, so
    ``1481``/``1480`` were extracted as numeric claims and the proven answer was
    refused with ``claim_not_in_cited_chunk``."""
    result = verify_answer(_MULTI_ID_ANSWER, _MULTI_ID_HITS)
    assert result.ok, f"{result.reason} detail={result.detail}"
    assert result.cited_ids == (1481, 1480)


def test_multi_id_marker_is_removed_from_the_text_shown_to_the_user():
    assert "[c:" not in strip_markers(_MULTI_ID_ANSWER)
    assert "1480" not in to_display_text(_MULTI_ID_ANSWER)


def test_an_unretrieved_id_inside_a_multi_id_marker_still_fails():
    """The fix makes id checking STRICTER: an id that was invisible before is now
    validated against this turn's retrieved set."""
    answer = _MULTI_ID_ANSWER.replace("[c:1481, 1480]", "[c:1481, 9999]")
    result = verify_answer(answer, _MULTI_ID_HITS)
    assert not result.ok
    assert result.reason == REASON_UNKNOWN_CITATION
    assert result.detail == ("9999",)


def test_a_forming_multi_id_marker_is_held_mid_stream():
    """A half-arrived id list must not be released as a cut: the sentence would
    look uncited to the prefix verifier."""
    assert stable_boundary("Anh chị kiểm tra trên Inside [c:1481,", final=False) == 0
    assert stable_boundary("Anh chị kiểm tra trên Inside [c:1481, 14", final=False) == 0


# ── G-a2 (#2982): the prefix is repeated inside one bracket ─────────────────
#: Reproduced on dev EKS 2026-12-10 (tenant long_chau, gemma-4-26B): the composer
#: wrote ``[c:2455, c:2396]`` / ``[c:3955, c:4514]``. The bracket was neither parsed
#: nor stripped, so its chunk ids reached the claim extractor as figures ⇒
#: ``claim_not_in_cited_chunk`` with detail ``('2396', '2455')`` on a proven answer.
_REPEATED_PREFIX_ANSWER = _MULTI_ID_ANSWER.replace("[c:1481, 1480]", "[c:1481, c:1480]")


def test_repeated_prefix_marker_parses_every_id_it_names():
    assert parse_markers("Một ý [c:1481, c:1480] và [c: 9 ,c:7].") == [1481, 1480, 9, 7]


def test_repeated_prefix_marker_digits_are_not_read_as_policy_figures():
    result = verify_answer(_REPEATED_PREFIX_ANSWER, _MULTI_ID_HITS)
    assert result.ok, f"{result.reason} detail={result.detail}"
    assert result.cited_ids == (1481, 1480)


def test_repeated_prefix_marker_is_removed_from_the_text_shown_to_the_user():
    assert "[c:" not in strip_markers(_REPEATED_PREFIX_ANSWER)
    assert "1480" not in to_display_text(_REPEATED_PREFIX_ANSWER)


def test_an_unretrieved_id_inside_a_repeated_prefix_marker_still_fails():
    answer = _MULTI_ID_ANSWER.replace("[c:1481, 1480]", "[c:1481, c:9999]")
    result = verify_answer(answer, _MULTI_ID_HITS)
    assert not result.ok
    assert result.reason == REASON_UNKNOWN_CITATION
    assert result.detail == ("9999",)


def test_a_forming_repeated_prefix_marker_is_held_mid_stream():
    """A closed sentence before the forming marker: the cut must NOT land between the
    sentence and its marker (red when ``_FORMING_MARKER_RE`` lacks the prefix)."""
    assert stable_boundary("Câu một. [c:1481, c:", final=False) == 0
    assert stable_boundary("Câu một. [c:1481, c:14", final=False) == 0


# ── G-b: a lead-in may state a figure proven in its own block's chunks ───────

_FPTCARE_FORMS = (
    "- TRẢ LỜI: Có 2 hình thức bồi thường: yêu cầu bồi thường sau (thanh toán "
    "trước, xuất hóa đơn VAT rồi gửi yêu cầu trên myFPT) và bảo lãnh viện phí "
    "(thăm khám tại cơ sở liên kết Insmart, xuất trình thẻ kèm CCCD). Anh chị "
    "chọn 1 trong các hình thức này."
)
_FORMS_HITS = [{"chunk_id": 1479, "text": _FPTCARE_FORMS}]

#: Real answer for "cho em hỏi với FPT Care có nhg hình thức bồi thường nào nha?".
_FORMS_ANSWER = (
    "Anh chị có thể lựa chọn 1 trong 2 hình thức sau cho FPT Care ạ:\n"
    "- Yêu cầu bồi thường sau: Anh chị thanh toán trước, xuất hóa đơn VAT rồi gửi "
    "yêu cầu bồi thường trên ứng dụng myFPT [c:1479].\n"
    "- Bảo lãnh viện phí: Anh chị thăm khám tại cơ sở y tế nằm trong danh sách "
    "liên kết của Insmart, xuất trình thẻ kèm CCCD [c:1479]."
)


def test_lead_in_may_state_the_one_of_n_idiom_when_both_figures_are_grounded():
    """RED before the fix: items=2 allowed only {"2","02"}, so the "1" of "1 trong
    2" denied the exemption and the lead-in was reported uncited — even though both
    figures appear verbatim in the cited chunk."""
    result = verify_answer(_FORMS_ANSWER, _FORMS_HITS)
    assert result.ok, f"{result.reason} detail={result.detail}"


def test_lead_in_may_carry_a_numeral_inside_a_benefit_name():
    """"trợ cấp 1 lần" is the benefit's NAME, not a count of the list below it.

    Two items below, so the count arm allows only {"2","02"} — the "1" is licensed
    purely by appearing in the cited chunk (this is the real reproduced answer for
    "dieu kien de Lao dong nam dc huong tro cap 1 lan khi vo sinh con")."""
    hits = [{"chunk_id": 1415, "text": (
        "Lao động nam được hưởng trợ cấp 1 lần khi vợ sinh con nếu đã đóng BHXH "
        "từ đủ 6 tháng trở lên trong 12 tháng trước khi sinh. Trường hợp cả 2 vợ "
        "chồng cùng tham gia BHXH bắt buộc mà người mẹ không đủ điều kiện thì "
        "người cha phải đóng từ đủ 06 tháng trở lên.")}]
    answer = (
        "Anh chị cần lưu ý các điều kiện sau để lao động nam được hưởng trợ cấp "
        "1 lần khi vợ sinh con nè:\n"
        "- Nếu chỉ có cha tham gia BHXH thì cha phải đóng BHXH từ đủ 6 tháng trở "
        "lên trong vòng 12 tháng trước khi sinh con [c:1415].\n"
        "- Nếu cả 2 vợ chồng cùng tham gia BHXH bắt buộc nhưng người mẹ không đủ "
        "điều kiện thì người cha đã đóng từ đủ 06 tháng trở lên [c:1415]."
    )
    result = verify_answer(answer, hits)
    assert result.ok, f"{result.reason} detail={result.detail}"


def test_lead_in_figure_absent_from_its_own_block_chunks_still_fails():
    """The attribution is per-BLOCK, so a figure grounded only in a chunk cited
    ELSEWHERE in the answer does not license the lead-in. Keeps the carve-out from
    laundering a fact. Both figures are in the union of cited chunks, so the
    grounded-claim check passes and the SENTENCE rule is what rejects it."""
    hits = [
        {"chunk_id": 1, "text": "Quy trình gồm 2 bước: nộp đơn và chờ duyệt."},
        {"chunk_id": 2, "text": "Thời hạn giải quyết là 7 ngày làm việc."},
    ]
    answer = (
        "Thời hạn giải quyết là 7 ngày làm việc [c:2].\n"
        "Anh chị hoàn thành trong 7 ngày theo 2 bước sau:\n"
        "- Nộp đơn [c:1]\n"
        "- Chờ duyệt [c:1]"
    )
    result = verify_answer(answer, hits)
    assert not result.ok
    assert result.reason == REASON_UNCITED_SENTENCE
    assert "7 ngày theo 2 bước" in result.detail[0]


def test_lead_in_figure_not_in_any_cited_chunk_still_fails_as_ungrounded():
    """The core rule is untouched: an invented figure is caught by the
    grounded-claim check before the sentence rule is ever consulted."""
    answer = ("Anh chị có thể lựa chọn 1 trong 9 hình thức sau cho FPT Care ạ:\n"
              "- Yêu cầu bồi thường sau [c:1479].")
    result = verify_answer(answer, _FORMS_HITS)
    assert not result.ok
    assert result.reason == REASON_UNGROUNDED_CLAIM
    assert "9" in result.detail


def test_without_a_retrieved_set_the_lead_in_stays_count_only():
    """Callers that hand over no chunks keep the strict structural rule, so an
    unproven figure can never slip through that path."""
    assert _first_uncited_sentence(
        "Được nghỉ 12 ngày như sau:\n- phép năm [c:1]") is not None
    assert _first_uncited_sentence(
        "Anh chị có 2 cách sau:\n- Qua app [c:1]\n- Qua email [c:1]") is None


# ── the correct rejects must survive both fixes ──────────────────────────────


def test_an_invented_uncited_commentary_sentence_is_still_refused():
    """From the same reproduction run: the composer appended a claim about HR
    notifications that no passage supports. R-6 must keep catching it — this one is
    a composer defect, not a verifier false reject."""
    hits = [{"chunk_id": 1421, "text": (
        "Người tham gia được thay đổi cơ sở đăng ký khám bệnh, chữa bệnh ban đầu "
        "vào đầu mỗi quý, trong 15 ngày đầu của các tháng 1, 4, 7 và 10.")}]
    answer = (
        "Anh chị có thể thay đổi cơ sở đăng ký khám bệnh, chữa bệnh ban đầu vào "
        "đầu mỗi quý [c:1421]. Thời điểm thay đổi là 15 ngày đầu tiên của mỗi quý, "
        "rơi vào các tháng 1, 4, 7 và 10 [c:1421]. "
        "Phòng Nhân sự sẽ gửi thông báo định kỳ khi đến đợt thay đổi này nhé."
    )
    result = verify_answer(answer, hits)
    assert not result.ok
    assert result.reason == REASON_UNCITED_SENTENCE
    assert "Phòng Nhân sự" in result.detail[0]
