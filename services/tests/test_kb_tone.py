"""R-32 / T-25 — the tone lint is deterministic, and it is the API the eval uses.

:mod:`services.runtime.ai.kb_tone` is a **Validation** component of the harness:
it has to give the same verdict on every machine and every replay, because the
golden-set report (R-33 / T-26) compares runs to each other. The signature is
therefore pinned here on purpose — ``lint(str) -> list[str]`` and
``score(str) -> float`` are imported by the golden runner.

The sharpest risk this file guards is the opposite of a missed violation: a
**false** one. Diacritic folding would make "vai trò" look like the slang "vãi",
"tới hạn" like the pronoun "tôi" and "dẻo" like "đéo" — so pronouns and slang are
matched WITH diacritics, and those collisions are regression-tested below.
"""
from __future__ import annotations

import pytest
from prometheus_client import REGISTRY

from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_tone

CLEAN = "Tím tra được rồi nè 😊 Anh chị xem giúp Tím nhé."


# ── pinned public API (the golden runner depends on these exact shapes) ──────


def test_lint_returns_a_sorted_list_of_strings() -> None:
    issues = kb_tone.lint("Kính gửi quý khách, tôi xin thông báo.")
    assert isinstance(issues, list)
    assert all(isinstance(issue, str) for issue in issues)
    assert issues == sorted(issues)


def test_score_returns_a_float_in_the_unit_interval() -> None:
    for text in ("", CLEAN, "Kính gửi quý khách, tôi xin thông báo.", "🙈🙈🙈🙈🙈"):
        value = kb_tone.score(text)
        assert isinstance(value, float)
        assert 0.0 <= value <= 1.0


def test_lint_is_deterministic() -> None:
    text = "Theo quy định hiện hành, tôi xin thông báo tới quý khách."
    assert kb_tone.lint(text) == kb_tone.lint(text)
    assert kb_tone.score(text) == kb_tone.score(text)


def test_empty_text_is_clean() -> None:
    assert kb_tone.lint("") == []
    assert kb_tone.lint("   \n ") == []
    assert kb_tone.score("") == 1.0


def test_clean_tim_voice_has_no_issue() -> None:
    assert kb_tone.lint(CLEAN) == []
    assert kb_tone.score(CLEAN) == 1.0


def test_issue_kind_and_is_hard() -> None:
    assert kb_tone.issue_kind("wrong_pronoun:tôi") == kb_tone.KIND_WRONG_PRONOUN
    assert kb_tone.issue_kind("english_only") == kb_tone.KIND_ENGLISH_ONLY
    assert kb_tone.is_hard("rude_slang:vãi")
    assert not kb_tone.is_hard("long_sentence:40")
    assert not kb_tone.is_hard("too_many_emoji:5")


# ── banned officialese ───────────────────────────────────────────────────────


@pytest.mark.parametrize("text", [
    "Theo quy định hiện hành, bạn được nghỉ phép.",
    "Kính gửi bạn thông tin sau.",
    "Quý anh/chị vui lòng chờ.",
    "Xin thông báo về chế độ nghỉ phép.",
    "Căn cứ vào quy định của công ty.",
    "Trân trọng.",
])
def test_robotic_openings_are_flagged(text: str) -> None:
    issues = kb_tone.lint(text)
    assert any(kb_tone.issue_kind(i) == kb_tone.KIND_BANNED_PHRASE for i in issues), issues
    assert kb_tone.score(text) <= 0.5


def test_can_cu_without_vao_is_not_officialese() -> None:
    """Tím's own refusals say "chưa đủ căn cứ" — that must stay clean."""
    assert kb_tone.lint("Tím chưa gom đủ căn cứ để trả lời chắc chắn.") == []


# ── pronouns ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text,pronoun", [
    ("Tôi sẽ kiểm tra lại giúp anh chị.", "tôi"),
    ("Bạn cần Tím hỗ trợ gì nào?", "bạn"),
    ("Quý khách vui lòng chờ trong giây lát.", "quý khách"),
    ("Kính mời quý vị theo dõi.", "quý vị"),
])
def test_wrong_self_reference_is_flagged(text: str, pronoun: str) -> None:
    assert f"{kb_tone.KIND_WRONG_PRONOUN}:{pronoun}" in kb_tone.lint(text)


def test_em_is_an_allowed_self_reference_now() -> None:
    """OQ-1 flipped the rule: "em" is Tím's cute self-reference, not a violation."""
    assert not any(
        kb_tone.issue_kind(i) == kb_tone.KIND_WRONG_PRONOUN
        for i in kb_tone.lint("Em tra giúp anh chị nha 😊")
    )


@pytest.mark.parametrize("text", [
    "Chế độ áp dụng cho con em nhân viên.",
    "Quy định về trẻ em đi cùng khi công tác.",
    "Chế độ hiếu hỉ áp dụng cho bạn đời của nhân viên.",
    "Nhân viên rủ bạn bè cùng tham gia sự kiện nội bộ.",
])
def test_pronoun_compounds_are_not_self_references(text: str) -> None:
    assert not any(
        kb_tone.issue_kind(i) == kb_tone.KIND_WRONG_PRONOUN for i in kb_tone.lint(text)
    ), kb_tone.lint(text)


# ── quoted spans are quotations, not voice (OQ-22, B 2026-10-20) ────────────


@pytest.mark.parametrize("text", [
    "Anh chị có thể vào mục “Yêu cầu của tôi” để xem lại nhé.",
    'Anh chị vào mục "Yêu cầu của tôi" để xem lại nhé.',
    "Văn bản ghi: “Bạn cần nộp đơn trước ngày 10” nên anh chị lưu ý ạ.",
    'Trên hệ thống nút tên là "Yêu cầu của bạn" ạ.',
])
def test_a_pronoun_inside_quotation_marks_is_not_an_address(text: str) -> None:
    """A UI label or a quoted line of policy text is something the reply POINTS
    AT, not the voice it speaks in. One generic rule in the mask, which also
    settles the production metric ``agentos_kb_tone_violations_total``."""
    assert not any(
        kb_tone.issue_kind(i) == kb_tone.KIND_WRONG_PRONOUN for i in kb_tone.lint(text)
    ), kb_tone.lint(text)


@pytest.mark.parametrize("text", [
    "Tôi sẽ kiểm tra lại giúp anh chị nhé.",
    "Anh chị bấm “Gửi” rồi tôi sẽ xử lý nhé.",
    'Anh chị gõ " rồi tôi sẽ xem nhé.',
    "Bạn cần nộp đơn trước ngày 10 nhé.",
])
def test_an_unquoted_self_reference_is_still_flagged(text: str) -> None:
    """RED if the mask swallows more than the quoted span: an unpaired mark masks
    nothing, and a sentence after the closing mark is still linted."""
    assert any(
        kb_tone.issue_kind(i) == kb_tone.KIND_WRONG_PRONOUN for i in kb_tone.lint(text)
    ), kb_tone.lint(text)


def test_post_check_does_not_count_a_quoted_label_on_the_body() -> None:
    """The production observer reads the same rule — one definition, not two."""
    reply = "Anh chị vào mục “Yêu cầu của tôi” để xem lại ticket nhé."
    assert kb_tone.post_check(reply, turn_id="t1") == []


# ── diacritic collisions (the false-positive guard) ─────────────────────────


@pytest.mark.parametrize("text", [
    "Vai trò trong quy trình này là người duyệt.",
    "Hợp đồng tới hạn vào ngày 05/01 nha.",
    "Chính sách này khá dẻo, tuỳ bộ phận áp dụng.",
    "Anh chị kéo tệp lên khung bên phải nhé.",
    "Đường chéo của bảng thì bỏ qua.",
    "Phần eo hẹp của quy trình là bước duyệt.",
])
def test_ordinary_words_are_not_slang_or_pronouns(text: str) -> None:
    assert kb_tone.lint(text) == [], kb_tone.lint(text)


@pytest.mark.parametrize("text", [
    "Vãi, cái này không có trong văn bản.",
    "Đéo thấy quy định nào cả.",
    "Éo có gì trong kho hết.",
    "Cái này vcl luôn.",
])
def test_rude_slang_is_flagged(text: str) -> None:
    issues = kb_tone.lint(text)
    assert any(kb_tone.issue_kind(i) == kb_tone.KIND_RUDE_SLANG for i in issues), issues
    assert kb_tone.score(text) <= 0.5


# ── language ─────────────────────────────────────────────────────────────────


def test_english_only_reply_is_flagged() -> None:
    text = "The policy says you are entitled to twelve days and we will confirm this."
    assert kb_tone.KIND_ENGLISH_ONLY in kb_tone.lint(text)


def test_vietnamese_without_diacritics_is_not_english() -> None:
    assert kb_tone.KIND_ENGLISH_ONLY not in kb_tone.lint(
        "Ban duoc nghi 12 ngay phep moi nam nha")


def test_a_short_english_fragment_is_tolerated() -> None:
    """A product name or code is not an English reply."""
    assert kb_tone.lint("MyFPT") == []


# ── sentence length ──────────────────────────────────────────────────────────


def test_a_decree_length_sentence_is_flagged() -> None:
    long_one = "Nhân viên " + " ".join(["nghỉ"] * (kb_tone.MAX_SENTENCE_WORDS + 5)) + "."
    issues = kb_tone.lint(long_one)
    assert any(kb_tone.issue_kind(i) == kb_tone.KIND_LONG_SENTENCE for i in issues)
    assert not kb_tone.is_hard(
        next(i for i in issues if kb_tone.issue_kind(i) == kb_tone.KIND_LONG_SENTENCE))


def test_emoji_ends_a_sentence_so_short_clauses_stay_clean() -> None:
    """Tím joins clauses with an emoji — that must not read as one long sentence."""
    text = (
        "Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ việc này 🥲 "
        "Tím không trả lời đoán, sợ anh chị làm theo rồi sai."
    )
    assert kb_tone.lint(text) == []
    assert len(kb_tone.sentences(text)) == 2


# ── emoji budget ─────────────────────────────────────────────────────────────


def test_two_emoji_are_fine() -> None:
    assert kb_tone.lint("Tím chào anh chị 😊 Tím tra giúp nha 💜") == []


def test_more_than_three_emoji_is_flagged() -> None:
    issues = kb_tone.lint("Tím vui lắm 😊😊 nè 💜 nha 🙌 ✨")
    assert any(kb_tone.issue_kind(i) == kb_tone.KIND_TOO_MANY_EMOJI for i in issues), issues


def test_emoji_outside_the_allowed_set_is_flagged() -> None:
    issues = kb_tone.lint("Tím đây nha 🤖")
    assert f"{kb_tone.KIND_EMOJI_NOT_ALLOWED}:🤖" in issues


def test_allowed_emoji_are_never_flagged_as_unapproved() -> None:
    for char in persona.ALLOWED_EMOJI:
        issues = kb_tone.lint(f"Tím chào anh chị {char}")
        assert not any(
            kb_tone.issue_kind(i) == kb_tone.KIND_EMOJI_NOT_ALLOWED for i in issues
        ), (char, issues)


def test_emoji_in_lists_every_pictograph() -> None:
    assert kb_tone.emoji_in("a😊b💜c") == ["😊", "💜"]
    assert kb_tone.emoji_in("không có emoji — chỉ dấu gạch • và ›") == []


# ── score weighting ──────────────────────────────────────────────────────────


def test_two_hard_issues_floor_the_score() -> None:
    assert kb_tone.score("Kính gửi quý khách.") == 0.0


def test_a_soft_issue_only_dents_the_score() -> None:
    value = kb_tone.score("Tím vui lắm 😊😊 nè 💜 nha 🙌 ✨")
    assert 0.0 < value < 1.0


# ── post_check: observe, never block ────────────────────────────────────────


def _violation_count(kind: str) -> float:
    value = REGISTRY.get_sample_value(
        "agentos_kb_tone_violations_total", {"kind": kind})
    return float(value or 0.0)


def test_post_check_counts_hard_issues_only_and_returns_them() -> None:
    before = _violation_count(kb_tone.KIND_WRONG_PRONOUN)
    issues = kb_tone.post_check(
        "Tôi xin trả lời anh chị 😊😊 nè 💜 nha 🙌 ✨", turn_id="kbt_tone")
    assert issues == [f"{kb_tone.KIND_WRONG_PRONOUN}:tôi"]
    assert _violation_count(kb_tone.KIND_WRONG_PRONOUN) == before + 1
    # Soft issues are NOT counted — they would drown the signal.
    assert _violation_count(kb_tone.KIND_TOO_MANY_EMOJI) == 0.0


def test_post_check_is_silent_on_clean_text() -> None:
    assert kb_tone.post_check(CLEAN, turn_id="kbt_tone") == []


def test_post_check_never_raises_on_odd_input() -> None:
    """It runs on a PROVEN answer — it must never be the thing that loses it."""
    for text in ("", "   ", "«NAME_1»", "😊" * 50, "a" * 5000):
        assert isinstance(kb_tone.post_check(text, turn_id="kbt_tone"), list)


# ── frame vs body: two halves, two owners ───────────────────────────────────


def _frame_violation_count(kind: str) -> float:
    value = REGISTRY.get_sample_value(
        "agentos_kb_tone_frame_violations_total", {"kind": kind})
    return float(value or 0.0)


def test_split_frame_separates_curated_frame_lines_from_the_body() -> None:
    opener = persona.FAQ_OPENERS[0]
    closer = next(c for c in persona.FAQ_CLOSERS if c)
    reply = f"{opener}\n\nNhân viên được nghỉ 12 ngày phép mỗi năm.\n\n{closer}"
    frame, body = kb_tone.split_frame(reply)
    assert frame == (opener, closer)
    assert "12 ngày" in body
    assert opener not in body and closer not in body


def test_split_frame_does_not_claim_a_model_invented_opener() -> None:
    """Only the CLOSED set is frame — same rule the output verifier applies."""
    frame, body = kb_tone.split_frame("Chào bạn, câu hỏi hay lắm.\n\nNội dung.")
    assert frame == ()
    assert "Chào bạn" in body


@pytest.mark.parametrize("line", [
    line for line in (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS,
                      *persona.FAQ_CLOSERS) if line
])
def test_no_frame_pool_line_can_carry_a_hard_tone_issue(line: str) -> None:
    """The whole pool, line by line: a hard issue in persona-OWNED copy is a code
    defect, so it must be impossible before the copy can ever be served."""
    assert kb_tone.frame_issues(line) == []
    assert [i for i in kb_tone.lint(line) if kb_tone.is_hard(i)] == []


def test_post_check_counts_a_body_issue_but_not_the_frame_around_it() -> None:
    """The frame is clean, so only the body's hard issue is counted — and the
    answer is still returned (observe-only; cleaning a stiff FAQ body is a
    publish-time job)."""
    opener = persona.FAQ_OPENERS[0]
    before = _violation_count(kb_tone.KIND_WRONG_PRONOUN)
    before_frame = _frame_violation_count(kb_tone.KIND_WRONG_PRONOUN)
    issues = kb_tone.post_check(
        f"{opener}\n\nTôi xin trả lời anh chị.", turn_id="kbt_tone")
    assert issues == [f"{kb_tone.KIND_WRONG_PRONOUN}:tôi"]
    assert _violation_count(kb_tone.KIND_WRONG_PRONOUN) == before + 1
    assert _frame_violation_count(kb_tone.KIND_WRONG_PRONOUN) == before_frame


def test_post_check_flags_frame_copy_on_its_own_canary_series(monkeypatch) -> None:
    """If unlinted copy ever reaches the frame pool, the canary moves — not the
    body series, which is where model drift is tracked. (The real pool carries no
    such line: ``test_no_frame_pool_line_can_carry_a_hard_tone_issue`` walks it.)"""
    bad = "Kính gửi quý khách, Tím xin thông báo:"
    assert bad not in persona.PERSONA_FRAME_LINES    # precondition, real pool
    monkeypatch.setattr(persona, "PERSONA_FRAME_LINES", frozenset({bad}))
    before = _frame_violation_count(kb_tone.KIND_BANNED_PHRASE)
    issues = kb_tone.post_check(f"{bad}\n\nNội dung trả lời ạ.", turn_id="kbt_tone")
    assert any(kb_tone.issue_kind(i) == kb_tone.KIND_BANNED_PHRASE for i in issues)
    assert _frame_violation_count(kb_tone.KIND_BANNED_PHRASE) > before
