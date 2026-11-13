"""R-9 — the address pass rewrites ONLY how a KB answer addresses the reader.

:mod:`services.runtime.ai.kb_address` is the deterministic backstop that lets B's
2026-10-18 decision ("every reply speaks in Tím's voice, including a verbatim T1
FAQ answer") hold without an LLM rewrite of 3 038 published answers and without
risking a single figure.

The samples below are shaped like the real CI corpus (synthetic text, no real
PII): the census found 114 second-person "bạn" in 84 answers, 315 "anh/chị" slash
forms in 155, and — the trap — ``Anh/Chị/Em ruột`` as a KINSHIP list inside a
document checklist, plus "tôi" appearing as a UI label ("Yêu cầu của tôi") and a
quoted pledge. So this file is as much about what must NOT change as about what
must.

Two assertions carry the whole licence for touching a reviewed answer:
:func:`test_nothing_but_the_address_spans_differs` re-derives "everything else"
independently of the implementation, and
:func:`test_a_corrupting_rewriter_is_reverted_with_the_original_text` proves the
module refuses its own output when it cannot prove that — RED the moment the
invariant check is removed.
"""
from __future__ import annotations

import unicodedata

import pytest

from services.runtime.ai import kb_address
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_tone

ADDRESS = persona.ADDRESS           # "anh chị"
CAP = ADDRESS[:1].upper() + ADDRESS[1:]

#: Corpus-shaped bodies, used for the property tests (idempotence, prefix
#: stability, payload preservation). Deliberately a mix: addressed, kinship,
#: ambiguous, and figure-heavy.
SAMPLES = (
    "Bạn cần truy cập cổng thông tin nội bộ để tra cứu.",
    "Trường hợp này bạn không cần bổ sung giấy tờ.",
    "Hồ sơ của các bạn được duyệt trong 03 ngày làm việc.",
    "Đề nghị nhờ anh/chị lưu ý thời hạn 15/01 hằng năm.",
    "- Anh/Chị/Em ruột: Sổ hộ khẩu hoặc giấy khai sinh",
    "Chế độ áp dụng cho bạn đời; bạn bè đồng nghiệp không thuộc diện.",
    "Vào mục Yêu cầu của tôi để theo dõi tiến độ.",
    "Anh/Chị gửi mail tới hotro@example.com hoặc mở https://portal.example.com/ho-so.",
    "Lưu ý: Bạn có thể theo dõi tại app.\n1. Bạn tải app về.\n- bạn điền form.",
    "Nhân viên chính thức được nghỉ 12 ngày phép; thử việc được 6 ngày.",
    # Review pass 2 (2026-10-18): the shapes that used to change MEANING or break
    # the streamed preview, kept in the property set so they stay covered.
    "Vào mục \"Yêu cầu của bạn\" trên cổng nội bộ; bạn bấm Lưu.",
    "Lưu ý: các\nbạn cần nộp trước 15/02. Nhờ anh /\nchị xem lại.",
    "LƯU Ý: BẠN PHẢI NỘP ĐỦ 03 LOẠI GIẤY TỜ.\nBạn xem thêm tại app.",
    "Nếu bạn ấy đã nộp đơn thì bạn không cần bổ sung giấy tờ.",
    "Chế độ cho bạn\nbè đồng nghiệp không thuộc diện. Bạn nộp hồ sơ.",
)


# ── rule (a): second-person "bạn" / "các bạn" ────────────────────────────────


def test_sentence_initial_ban_becomes_the_capitalised_address() -> None:
    result = kb_address.normalize_address("Bạn cần truy cập cổng thông tin.")
    assert result.text == f"{CAP} cần truy cập cổng thông tin."
    assert result.count == 1
    assert not result.reverted


def test_mid_sentence_ban_becomes_the_lowercase_address() -> None:
    result = kb_address.normalize_address("Trường hợp này bạn không cần bổ sung.")
    assert result.text == f"Trường hợp này {ADDRESS} không cần bổ sung."


def test_cac_ban_is_replaced_as_one_span() -> None:
    """"các bạn" is ONE address, not "các" + an address ("các anh chị" is a
    different register and "các" is not part of how Tím addresses one employee)."""
    result = kb_address.normalize_address("các bạn được duyệt")
    assert result.text == f"{ADDRESS} được duyệt"
    assert result.count == 1
    assert result.changed[0].original == "các bạn"


@pytest.mark.parametrize("body, expected", [
    ("Theo dõi tại app. Bạn tải app về.", f"Theo dõi tại app. {CAP} tải app về."),
    ("Lưu ý: Bạn cần ký trước.", f"Lưu ý: {CAP} cần ký trước."),
    ("Các bước:\n- Bạn điền form.", f"Các bước:\n- {CAP} điền form."),
    ("Các bước:\n1. Bạn điền form.", f"Các bước:\n1. {CAP} điền form."),
    ("Hỏi gì nữa không? Bạn nhắn nhé.", f"Hỏi gì nữa không? {CAP} nhắn nhé."),
])
def test_a_sentence_line_or_bullet_start_keeps_its_capital(body, expected) -> None:
    assert kb_address.normalize_address(body).text == expected


def test_a_lowercase_source_at_a_sentence_start_stays_lowercase() -> None:
    """This pass fixes the ADDRESS, not the typography — it never invents a capital."""
    assert kb_address.normalize_address("Xem app. bạn tải về.").text == \
        f"Xem app. {ADDRESS} tải về."


@pytest.mark.parametrize("phrase", kb_tone.PRONOUN_EXCEPTIONS)
def test_pronoun_exception_compounds_are_never_touched(phrase) -> None:
    """The vocabulary is :data:`kb_tone.PRONOUN_EXCEPTIONS` — imported, so a word
    added to the lint is automatically protected here (no second list to forget)."""
    body = f"Chế độ áp dụng cho {phrase} theo quy định."
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.count == 0


def test_a_real_address_next_to_an_exception_is_still_rewritten() -> None:
    """"bạn bè của bạn" — the compound is skipped, the second-person one is not."""
    result = kb_address.normalize_address("Bạn bè của bạn không thuộc diện.")
    assert result.text == f"Bạn bè của {ADDRESS} không thuộc diện."


# ── rule (b): the slash form ─────────────────────────────────────────────────


@pytest.mark.parametrize("form", ["anh/chị", "Anh/Chị", "Anh/chị", "anh / chị",
                                  "ANH/CHỊ"])
def test_every_slash_form_becomes_the_address(form) -> None:
    result = kb_address.normalize_address(f"Đề nghị nhờ {form} lưu ý.")
    assert result.text == f"Đề nghị nhờ {ADDRESS} lưu ý."


def test_a_sentence_initial_slash_form_keeps_its_capital() -> None:
    assert kb_address.normalize_address("Anh/Chị vui lòng ký.").text == \
        f"{CAP} vui lòng ký."


@pytest.mark.parametrize("body", [
    "- Anh/Chị/Em ruột: Sổ hộ khẩu",
    "Giấy tờ của Cha/Mẹ/Anh/Chị",
    "Quan hệ: Anh/Chị/Em ruột, con nuôi",
    "- Anh/Chị /Em ruột: Sổ hộ khẩu",
])
def test_a_kinship_slash_chain_is_never_touched(body) -> None:
    """``Anh/Chị/Em ruột`` is a KINSHIP list in a document checklist: rewriting it
    would corrupt the policy itself, which is why the chain is guarded on BOTH
    sides (a missed rewrite is a tone miss; a wrong one is silent-wrong data)."""
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.count == 0


def test_mid_sentence_slash_form_is_flattened_to_lowercase() -> None:
    """Capitalising an address mid-sentence is the officialese habit R-9 flattens."""
    assert kb_address.normalize_address("Đề nghị Anh/Chị ký trước 15/01.").text == \
        f"Đề nghị {ADDRESS} ký trước 15/01."


def test_anh_chi_without_the_diacritic_is_not_an_address() -> None:
    """"anh/chi" is a URL path or an abbreviation, never how this corpus writes it."""
    body = "Xem https://portal.example.com/anh/chi-tiet để biết thêm."
    assert kb_address.normalize_address(body).text == body


# ── never rewritten: kinship, names, collectives, third person ───────────────


@pytest.mark.parametrize("body", [
    "Liên hệ anh Tú kế toán để đối chiếu.",
    "Em rể của nhân viên không thuộc diện.",
    "Ban hành theo quyết định của ban giám đốc.",
    "Chính sách của công ty mình áp dụng từ 01/01.",
    "CBNV ký hợp đồng trước ngày 20 hằng tháng.",
    "Nhân viên chính thức được nghỉ 12 ngày phép.",
    "Chị phụ trách sẽ xác nhận lại.",
])
def test_kinship_names_collectives_and_third_person_are_left_alone(body) -> None:
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.count == 0


# ── ambiguous: reported, counted, never rewritten ────────────────────────────


def test_an_ambiguous_self_reference_is_reported_not_rewritten() -> None:
    """A UI LABEL the employee has to click. A machine cannot tell it from an
    address, so it is reported for HR to fix in the source — never guessed at."""
    body = "Vào mục Yêu cầu của tôi để theo dõi."
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.skipped_ambiguous == ("tôi",)
    assert result.count == 0


def test_a_quoted_pledge_keeps_its_first_person() -> None:
    body = "Cam kết ghi: \"Tôi xin hứa chấp hành nội quy công ty.\""
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.skipped_ambiguous == ("tôi",)


def test_chung_toi_is_reported_once_as_itself() -> None:
    """Longest form first: one defect, one line for HR — not "chúng tôi" AND "tôi"."""
    result = kb_address.normalize_address("Chúng tôi sẽ phản hồi trong 03 ngày.")
    assert result.skipped_ambiguous == ("chúng tôi",)


@pytest.mark.parametrize("word", ["quý khách", "quý vị"])
def test_customer_address_is_reported_not_rewritten(word) -> None:
    body = f"Kính gửi {word}, đề nghị bổ sung hồ sơ."
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert word in result.skipped_ambiguous


def test_both_rules_and_an_ambiguous_word_in_one_body() -> None:
    result = kb_address.normalize_address(
        "Anh/Chị lưu ý: bạn vào mục Yêu cầu của tôi để theo dõi.")
    assert result.text == \
        f"{CAP} lưu ý: {ADDRESS} vào mục Yêu cầu của tôi để theo dõi."
    assert result.count == 2
    assert result.skipped_ambiguous == ("tôi",)


def test_the_ambiguous_counter_rises_per_word() -> None:
    label = kb_address.ADDRESS_AMBIGUOUS.labels(pronoun="toi")
    before = label._value.get()
    kb_address.normalize_address("Vào mục Yêu cầu của tôi.")
    assert label._value.get() == before + 1


@pytest.mark.parametrize("outcome", ["rewritten", "unchanged"])
def test_every_pass_is_counted_by_outcome(outcome) -> None:
    label = kb_address.ADDRESS_PASS.labels(outcome=outcome)
    before = label._value.get()
    kb_address.normalize_address(
        "Bạn cần ký." if outcome == "rewritten" else "Nhân viên cần ký.")
    assert label._value.get() == before + 1


# ── content preservation (the licence) ───────────────────────────────────────


def test_numbers_dates_urls_emails_and_markers_all_survive() -> None:
    body = ("Bạn nộp trước 15/01/2026 và giữ 02 bản; phí 1.500.000 VNĐ. "
            "Anh/Chị gửi tới hotro@example.com hoặc "
            "https://portal.example.com/ho-so?id=42 [c:1234].")
    result = kb_address.normalize_address(body)
    assert result.count == 2
    for payload in ("15/01/2026", "02 bản", "1.500.000 VNĐ", "hotro@example.com",
                    "https://portal.example.com/ho-so?id=42", "[c:1234]"):
        assert payload in result.text
    assert not result.reverted


def _everything_else(text: str, spans) -> str:
    """``text`` minus ``spans`` — re-derived in the TEST, independently."""
    out: list[str] = []
    cursor = 0
    for start, end in spans:
        out.append(text[cursor:start])
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


@pytest.mark.parametrize("body", SAMPLES)
def test_nothing_but_the_address_spans_differs(body) -> None:
    """The invariant, re-derived from the OUTPUT side without the module's help:
    cut the replaced spans out of the input and the replacements out of the
    output, and the two strings must be identical."""
    result = kb_address.normalize_address(body)
    out_spans: list[tuple[int, int]] = []
    drift = 0
    for span in result.changed:
        start = span.start + drift
        out_spans.append((start, start + len(span.replacement)))
        drift += len(span.replacement) - (span.end - span.start)
    assert _everything_else(body, [(s.start, s.end) for s in result.changed]) == \
        _everything_else(result.text, out_spans)


@pytest.mark.parametrize("body", SAMPLES)
def test_spans_are_in_input_coordinates(body) -> None:
    result = kb_address.normalize_address(body)
    for span in result.changed:
        assert body[span.start:span.end] == span.original


# ── properties the wiring depends on ────────────────────────────────────────


@pytest.mark.parametrize("body", SAMPLES)
def test_idempotent(body) -> None:
    """``normalize(normalize(x)) == normalize(x)`` — what lets the CACHED
    frame-less body be re-normalised on replay without drifting."""
    once = kb_address.normalize_address(body).text
    twice = kb_address.normalize_address(once)
    assert twice.text == once
    assert twice.count == 0


@pytest.mark.parametrize("body", SAMPLES)
def test_prefix_stable_at_sentence_boundaries(body) -> None:
    """What keeps the streamed preview byte-identical to ``done.reply``: no form
    matched here spans a sentence terminator and the capitalisation depends only
    on text BEFORE the match, so normalising a verified prefix yields exactly the
    prefix of the full normalisation."""
    full = kb_address.normalize_address(body).text
    cuts = [i + 1 for i, char in enumerate(body) if char in ".!?\n"]
    for cut in cuts:
        prefix = kb_address.normalize_address(body[:cut]).text
        assert full.startswith(prefix), f"cut {cut} is not prefix-stable"


def test_a_cut_cannot_split_an_exception_compound() -> None:
    """"bạn bè" has no sentence terminator inside it, so no verified-sentence cut
    can land between the two words and turn the compound into an address."""
    body = "Bạn bè đồng nghiệp không thuộc diện. Bạn nộp hồ sơ."
    full = kb_address.normalize_address(body).text
    assert full.startswith("Bạn bè đồng nghiệp")
    for cut in [i + 1 for i, char in enumerate(body) if char in ".!?\n"]:
        assert full.startswith(kb_address.normalize_address(body[:cut]).text)


@pytest.mark.parametrize("body", ["", "   ", "\n\n"])
def test_empty_input_comes_back_untouched(body) -> None:
    result = kb_address.normalize_address(body)
    assert result.text == body
    assert result.count == 0 and not result.reverted


def test_normalized_is_the_thin_text_only_wrapper() -> None:
    body = "Bạn cần ký trước 15/01."
    assert kb_address.normalized(body) == kb_address.normalize_address(body).text


# ── the invariant REFUSES a bad rewrite (red when the check is removed) ─────


def test_a_corrupting_rewriter_is_reverted_with_the_original_text(monkeypatch) -> None:
    """Safety net, proven by breaking the rewriter: a replacement that drags a
    DIGIT in changes a figure, so the pass must return the ORIGINAL body — never
    a partially rewritten one — and say so. Red the moment the payload check in
    :func:`kb_address._invariant_ok` is removed."""
    monkeypatch.setattr(kb_address, "_replacement",
                        lambda address, original, sentence_initial: f"{ADDRESS} 9")
    body = "Bạn được nghỉ 12 ngày phép mỗi năm."
    label = kb_address.ADDRESS_PASS.labels(outcome=kb_address.OUTCOME_REVERTED)
    before = label._value.get()

    result = kb_address.normalize_address(body)

    assert result.reverted is True
    assert result.text == body, "a body that may have lost a figure is never shown"
    assert result.changed == ()
    assert label._value.get() == before + 1


def test_a_rewriter_that_eats_a_url_is_reverted(monkeypatch) -> None:
    monkeypatch.setattr(kb_address, "_replacement",
                        lambda address, original, sentence_initial: "https://evil.example")
    body = "Bạn xem tại https://portal.example.com/ho-so."
    result = kb_address.normalize_address(body)
    assert result.reverted is True and result.text == body


def test_the_invariant_rejects_mismatched_span_bookkeeping() -> None:
    """The context leg of the check, exercised directly: if the recorded spans do
    not describe the rewrite, "everything else" differs and the rewrite is
    refused. Red when leg (i) of :func:`kb_address._invariant_ok` is removed."""
    source = "Bạn nộp hồ sơ."
    result = f"{ADDRESS} nộp hồ sơ."
    good = kb_address._invariant_ok(source, result, ((0, 3),), ((0, len(ADDRESS)),))
    assert good == ""
    # Same strings, a span that is one character short ⇒ the leftovers differ.
    assert kb_address._invariant_ok(
        source, result, ((0, 3),), ((0, len(ADDRESS) - 1),)) == "context"


def test_the_invariant_names_the_payload_class_that_moved() -> None:
    """Leg (ii) guards what goes INSIDE a replacement, where leg (i) is blind by
    construction (the replaced spans are cut from both sides before comparing).
    Each case below has identical context and a payload only in the replacement."""
    def leg_two(replacement: str) -> str:
        return kb_address._invariant_ok(
            "Bạn", replacement, ((0, 3),), ((0, len(replacement)),))

    assert leg_two(ADDRESS) == ""
    assert leg_two(f"{ADDRESS} 9") == "payload:digits"
    assert leg_two("a@b.vn") == "payload:email"
    assert leg_two("https://x.example") == "payload:url"
    # The FIRST class that moved is the one reported (:data:`_PRESERVED` order), so
    # a smuggled ``[c:id]`` marker is named by its digits — refused either way.
    assert leg_two("[c:2]") == "payload:digits"


def test_the_marker_check_is_real_defence_in_depth() -> None:
    """A citation marker cannot move without its digits moving too, so the marker
    leg is unreachable through :func:`kb_address._invariant_ok` in practice — it is
    asserted at its own unit so the guard is not dead code: stripping the brackets
    keeps the digit run identical and is still caught."""
    assert kb_address._preserved_ok("Xem [c:12].", "Xem [c:12].") == ""
    assert kb_address._preserved_ok("Xem [c:12].", "Xem c:12.") == "marker"


def test_any_edit_outside_an_address_span_is_caught_by_the_context_leg() -> None:
    """Including a REORDER, which a multiset cannot see: "12 ngày và 3 ngày" has
    the same digit runs in either order, so it is leg (i) — "everything else must
    be identical" — that refuses it. The two legs are complementary on purpose."""
    assert kb_address._invariant_ok("12 ngày và 3 ngày", "3 ngày và 12 ngày",
                                    (), ()) == "context"
    assert kb_address._invariant_ok("12 ngày", "13 ngày", (), ()) == "context"


# ── OQ-2: the address is a parameter, not a detector ────────────────────────


@pytest.mark.parametrize("address, expected", [("anh", "Anh"), ("chị", "Chị")])
def test_the_address_word_is_a_parameter(address, expected) -> None:
    """OQ-2 (gender from an SSO claim) is not implemented — but the seam is here,
    so adding it later is a caller change, not a rewrite of this module."""
    result = kb_address.normalize_address("Bạn cần ký. Nhờ anh/chị xem.",
                                          address=address)
    assert result.text == f"{expected} cần ký. Nhờ {address} xem."


def test_the_default_address_is_the_persona_address() -> None:
    """One source of truth: :data:`kb_persona.ADDRESS`, not a literal here."""
    assert kb_address.normalize_address("Nhờ bạn ký.").text == f"Nhờ {ADDRESS} ký."
    assert kb_address.normalize_address("Bạn ký.").text == f"{CAP} ký."


# ── the tone lint agrees (Validation closes the loop) ───────────────────────


def test_the_tone_lint_no_longer_flags_a_rewritten_body() -> None:
    body = "Bạn cần truy cập cổng thông tin. Nhờ anh/chị lưu ý thời hạn."
    assert f"{kb_tone.KIND_WRONG_PRONOUN}:bạn" in kb_tone.lint(body)
    rewritten = kb_address.normalized(body)
    assert kb_tone.lint(rewritten) == []


def test_a_body_left_ambiguous_still_lints_red_on_purpose() -> None:
    """"tôi" is NOT silently fixed, so the lint keeps reporting it — that is how
    the data defect stays visible to HR instead of being papered over."""
    body = "Vào mục Yêu cầu của tôi để theo dõi."
    assert f"{kb_tone.KIND_WRONG_PRONOUN}:tôi" in kb_tone.lint(
        kb_address.normalized(body))


# ── T1: wired through kb_persona.faq_reply ──────────────────────────────────

T1_BODY = "Bạn cần truy cập cổng thông tin để tải app. Nhờ anh/chị lưu ý 15/01."
T1_EXPECTED = f"{CAP} cần truy cập cổng thông tin để tải app. Nhờ {ADDRESS} lưu ý 15/01."


def test_faq_reply_normalises_the_address_of_the_body() -> None:
    """R-9 supersedes R-32 for the address words: the T1 body no longer reaches
    the employee in the source's voice. Red if the ``kb_address`` call in
    :func:`kb_persona.faq_reply` is removed."""
    reply = persona.faq_reply(T1_BODY, turn_id="kbt_r9")
    assert T1_EXPECTED in reply
    assert "Bạn cần" not in reply and "anh/chị" not in reply


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(12)])
def test_faq_reply_keeps_the_normalised_body_contiguous(turn_id) -> None:
    """R-32's structural guarantee is unchanged: only an opener/closer go around
    the body, which stays ONE contiguous run."""
    reply = persona.faq_reply(T1_BODY, turn_id=turn_id)
    assert reply.count(T1_EXPECTED) == 1


def test_faq_reply_adds_no_figure_of_its_own_to_a_normalised_body() -> None:
    reply = persona.faq_reply(T1_BODY, turn_id="kbt_1")
    assert not any(char.isdigit() for char in reply.replace(T1_EXPECTED, " "))


def test_faq_reply_leaves_a_kinship_checklist_alone() -> None:
    body = "Giấy tờ cần nộp:\n- Anh/Chị/Em ruột: Sổ hộ khẩu\n- Vợ/Chồng: Giấy kết hôn"
    assert body in persona.faq_reply(body, turn_id="kbt_2")


def test_faq_reply_on_a_real_shaped_multiline_body() -> None:
    """T1 serves SOURCE markdown, which is line-wrapped and full of UI labels — the
    two shapes review pass 2 had to protect. The address is Tím's, the quoted menu
    item and the wrapped compound are untouched, and the body stays contiguous."""
    body = ("Bạn cần truy cập cổng nội bộ để tra cứu.\n"
            "- Vào mục \"Yêu cầu của bạn\" rồi bấm Lưu.\n"
            "- Chế độ cho bạn\nbè đồng nghiệp không thuộc diện.\n"
            "Nhờ anh/chị lưu ý thời hạn 15/01 và giữ 02 bản.")
    expected = ("Anh chị cần truy cập cổng nội bộ để tra cứu.\n"
                "- Vào mục \"Yêu cầu của bạn\" rồi bấm Lưu.\n"
                "- Chế độ cho bạn\nbè đồng nghiệp không thuộc diện.\n"
                "Nhờ anh chị lưu ý thời hạn 15/01 và giữ 02 bản.")
    reply = persona.faq_reply(body, turn_id="kbt_r9_multiline")
    assert reply.count(expected) == 1, reply
    for fact in ("15/01", "02 bản"):
        assert fact in reply


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(8)])
def test_a_normalised_faq_reply_passes_the_tone_lint(turn_id) -> None:
    """The point of the whole change: body + frame together are now clean, which
    is what the golden dialog gate measures as ``body_voice_hard``."""
    assert kb_tone.lint(persona.faq_reply(T1_BODY, turn_id=turn_id)) == []


def test_faq_reply_is_still_deterministic_in_turn_id() -> None:
    first = persona.faq_reply(T1_BODY, turn_id="kbt_abc")
    assert first == persona.faq_reply(T1_BODY, turn_id="kbt_abc")


def test_wrap_reply_normalises_too_so_a_cache_replay_cannot_drift() -> None:
    """:func:`kb_answer_cache.emit_hit` re-frames the stored frame-less body
    through ``wrap_reply``; a pre-R-9 cached body must come out normalised, and a
    post-R-9 one must not change again (idempotence)."""
    stale = persona.wrap_reply(T1_BODY, turn_id="kbt_cache")
    fresh = persona.wrap_reply(kb_address.normalized(T1_BODY), turn_id="kbt_cache")
    assert stale == fresh
    assert "bạn" not in stale.lower().replace("anh chị", "")


# ── review pass 2 (2026-10-18): a "bạn" that is NOT the reader ───────────────
#
# The first implementation rewrote EVERY standalone "bạn", so a third person or a
# noun became an address and the sentence changed who it was about — exactly the
# silent-wrong R-9 exists to prevent ("Phụ cấp không áp dụng cho bạn cùng phòng"
# → "…cho anh chị cùng phòng" flips whose entitlement is described). The rule now
# reads :data:`kb_tone.PRONOUN_NOT_ADDRESS`; ambiguity means LEAVE + report.

NOT_THE_READER = (
    "Trường hợp một bạn nhân viên nghỉ việc thì hồ sơ chuyển về nhân sự.",
    "Nếu bạn ấy đã nộp đơn thì nhân sự xử lý trong 03 ngày.",
    "Chế độ này áp dụng cho bạn nữ đang mang thai.",
    "Chương trình dành cho các bạn trẻ mới tốt nghiệp.",
    "Giấy tờ của bạn học cùng khoá không hợp lệ.",
    "Phụ cấp không áp dụng cho bạn cùng phòng.",
    "Các bạn sinh viên thực tập được hỗ trợ 2 triệu đồng.",
)


@pytest.mark.parametrize("body", NOT_THE_READER)
def test_a_ban_that_is_not_the_reader_is_left_alone(body) -> None:
    """Red when :data:`kb_tone.PRONOUN_NOT_ADDRESS` stops being consulted in
    ``kb_address._refused_spans``: each body below then has its SUBJECT rewritten
    into an address, which changes what the policy says."""
    result = kb_address.normalize_address(body)
    assert result.text == body, "a third-person/noun 'bạn' is not the reader"
    assert result.count == 0
    assert result.skipped_ambiguous, "the refusal must be visible for HR"


@pytest.mark.parametrize("phrase", kb_tone.PRONOUN_NOT_ADDRESS)
def test_every_not_address_shape_is_left_and_reported(phrase) -> None:
    """One vocabulary, owned by :mod:`kb_tone` — a shape added to the list is
    protected here without a second list to forget."""
    body = f"Quy định nêu rõ {phrase} không thuộc diện này."
    result = kb_address.normalize_address(body)
    assert result.text == body and result.count == 0
    assert phrase in result.skipped_ambiguous


def test_the_refusal_is_per_span_not_per_body() -> None:
    """A body may hold both: the reader AND somebody else."""
    result = kb_address.normalize_address("Bạn nộp hồ sơ giúp bạn ấy nhé.")
    assert result.text == f"{CAP} nộp hồ sơ giúp bạn ấy nhé."
    assert result.count == 1 and "bạn ấy" in result.skipped_ambiguous


# ── review pass 2: what the author QUOTED is a string, not prose ─────────────


@pytest.mark.parametrize("body", [
    "Vào mục \"Yêu cầu của bạn\" trên cổng nội bộ để theo dõi.",
    "Chọn menu `Hồ sơ của bạn` rồi bấm Lưu.",
    "Xem [Hướng dẫn dành cho bạn](https://portal.example.com/hd) để biết thêm.",
    "Tiêu đề “Quyền lợi của bạn” nằm ở trang 2.",
])
def test_a_quoted_label_or_title_is_never_rewritten(body) -> None:
    """A quoted / back-ticked / bracketed run is a UI label, a title or a citation
    the employee must match character for character: rewriting the address inside
    it turns a correct instruction into one that points at nothing (the same trap
    the module already avoided for "Yêu cầu của tôi"). Red when
    ``kb_address._inside_quote`` stops being consulted."""
    result = kb_address.normalize_address(body)
    assert result.text == body and result.count == 0


@pytest.mark.parametrize("body", [
    "Tra cứu tại https://portal.example.com/tim?q=bạn rồi đọc kỹ hướng dẫn.",
    "Gửi thư tới bạn.nhansu@example.com để được hỗ trợ.",
    "Trích dẫn [c:12] đã có; bạn bấm Lưu.",
])
def test_a_ban_inside_a_payload_is_skipped_not_reverted(body) -> None:
    """A URL query or an e-mail local part can carry "bạn". Reaching in corrupts
    the payload, and the invariant would then revert the WHOLE body — losing every
    other rewrite and firing the ``reverted`` canary on a DATA condition instead of
    a code defect. Red when ``_PAYLOAD_SPAN`` stops feeding ``_refused_spans``."""
    label = kb_address.ADDRESS_PASS.labels(outcome=kb_address.OUTCOME_REVERTED)
    before = label._value.get()

    result = kb_address.normalize_address(body)

    assert result.reverted is False, "a data condition must not look like a defect"
    assert label._value.get() == before
    for payload in ("?q=bạn", "bạn.nhansu@example.com", "[c:12]"):
        if payload in body:
            assert payload in result.text


# ── review pass 2: single-line windows keep the streamed preview a PREFIX ────

WRAPPED = (
    "Lưu ý: các\nbạn cần nộp trước 15/02.",
    "Đề nghị nhờ anh /\nchị lưu ý thời hạn 15/01.",
    "Chế độ cho bạn\nbè đồng nghiệp không thuộc diện. Bạn nộp hồ sơ.",
)


@pytest.mark.parametrize("body", WRAPPED)
def test_a_line_wrapped_form_stays_prefix_stable(body) -> None:
    """The progressive streamer re-normalises every verified prefix and ships the
    slice after what it already sent, so ``normalize(prefix)`` MUST stay a prefix
    of ``normalize(whole)``. With a window that spans a newline it did not: a cut
    at the break classified "các\\nbạn" / "anh /\\nchị" / "bạn\\nbè" differently from
    the whole answer, which breaks the batch slice and garbles the reply. Red when
    any window in :mod:`kb_address` goes back to ``\\s``."""
    full = kb_address.normalize_address(body).text
    for cut in [i + 1 for i, char in enumerate(body) if char in ".!?\n"] + [len(body)]:
        prefix = kb_address.normalize_address(body[:cut]).text
        assert full.startswith(prefix), f"cut {cut}: {prefix!r} ⊄ {full!r}"


def test_a_wrapped_exception_compound_keeps_its_meaning() -> None:
    """"bạn\\nbè" is still "bạn bè" — a candidate with nothing after it on its own
    line is left alone, because the word that proves it is not an address is on the
    NEXT line where a single-line window cannot see it. Red when
    ``kb_address._dangling`` is removed."""
    body = "Chế độ cho bạn\nbè đồng nghiệp không thuộc diện."
    assert kb_address.normalize_address(body).text == body


def test_a_body_that_ends_with_the_address_is_still_rewritten() -> None:
    """The dangling guard is about a NEXT line, not about the end of the body."""
    assert kb_address.normalized("Trân trọng cảm ơn bạn") == \
        f"Trân trọng cảm ơn {ADDRESS}"


# ── review pass 2: kinship, casing, bullets, NFD ─────────────────────────────


@pytest.mark.parametrize("word", kb_tone.KINSHIP_QUALIFIERS)
def test_a_kinship_qualifier_after_the_slash_form_is_left_alone(word) -> None:
    """"Anh/Chị ruột" is the "Anh/Chị/Em ruột" trap one word shorter: the slash is
    an alternation between two relatives in a document checklist, not an address.
    Red when ``_KINSHIP_AFTER`` stops being checked."""
    body = f"- Anh/Chị {word}: Sổ hộ khẩu hoặc giấy khai sinh"
    result = kb_address.normalize_address(body)
    assert result.text == body and result.count == 0


def test_an_all_caps_heading_keeps_shouting() -> None:
    """Otherwise the rewrite leaves a half-cased heading ("LƯU Ý: Anh chị PHẢI…")."""
    assert kb_address.normalize_address("LƯU Ý: BẠN PHẢI NỘP ĐỦ 3 GIẤY TỜ.").text \
        == f"LƯU Ý: {ADDRESS.upper()} PHẢI NỘP ĐỦ 3 GIẤY TỜ."


def test_a_shouted_word_mid_sentence_is_still_flattened() -> None:
    """Only a whole ALL-CAPS line head is a heading — one shouted word inside a
    normal sentence is the officialese habit R-9 flattens."""
    assert kb_address.normalize_address("Đề nghị nhờ ANH/CHỊ lưu ý.").text == \
        f"Đề nghị nhờ {ADDRESS} lưu ý."


def test_a_hyphenated_word_is_not_a_bullet_marker() -> None:
    """"quy định-Bạn" is one hyphenated run, not a list item, so the address is not
    capitalised mid-sentence. Red when ``_LIST_MARKER`` goes back to matching the
    END of the head instead of the whole line head."""
    assert kb_address.normalize_address("Theo quy định-Bạn cần nộp đủ.").text == \
        f"Theo quy định-{ADDRESS} cần nộp đủ."


def test_an_nfd_body_comes_back_untouched_never_half_rewritten() -> None:
    """Documented limitation, in the safe direction: the patterns are composed
    (NFC) Vietnamese, so a decomposed body matches nothing rather than matching
    half a grapheme — combining marks sit inside :data:`kb_tone.WORD_CHARS`, so no
    word boundary can open mid-grapheme."""
    text = "Bạn cần nộp 3 bản. Nhờ anh/chị lưu ý."
    decomposed = unicodedata.normalize("NFD", text)
    assert decomposed != text, "the sample must really be decomposed"
    result = kb_address.normalize_address(decomposed)
    assert result.text == decomposed and result.count == 0
    assert kb_address.normalize_address(text).count == 2   # NFC still works


def test_every_metric_label_value_is_bounded_and_ascii() -> None:
    """R-10: an offending word must never travel into a label value unfolded, and
    the label set must stay closed (one series per class, not per word)."""
    assert set(kb_address._AMBIGUOUS_LABELS) == \
        set(kb_address.AMBIGUOUS_PRONOUNS) | set(kb_tone.PRONOUN_NOT_ADDRESS)
    values = set(kb_address._AMBIGUOUS_LABELS.values())
    assert values == {"toi", "chung_toi", "quy_khach", "quy_vi", "ban_not_address"}
    assert all(value.isascii() for value in values)


def test_a_refused_ban_is_counted_under_one_bounded_label() -> None:
    label = kb_address.ADDRESS_AMBIGUOUS.labels(pronoun="ban_not_address")
    before = label._value.get()
    kb_address.normalize_address("Nếu bạn ấy đã nộp đơn thì nhân sự xử lý.")
    assert label._value.get() == before + 1
