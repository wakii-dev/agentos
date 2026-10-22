"""R-32 / T-25 — persona "Tím" is ONE source of truth, and it never edits a fact.

Three things are proven here, all without a DB or a model:

1. **Every fixed reply passes the deterministic tone lint** (:mod:`kb_tone`), so
   "the copy is in Tím's voice" is a checked property rather than a review
   opinion. A new string added to :data:`kb_persona.FIXED_COPY` is linted the
   moment it exists.
2. **Semantics survived the rewrite.** A refusal still refuses, the scope
   ask-back still ends in the colon that its option list hangs off, and the
   action reply still carries the load-bearing "chưa thực hiện được".
3. **A T1 FAQ answer is still VERBATIM.** The persona may only wrap it, so the
   curated text stays a CONTIGUOUS substring of the reply — the one place where
   neither a model nor a tone rule is allowed to change a word (R-14 + R-32).
"""
from __future__ import annotations

import re

import pytest

from services.runtime.ai import kb_answer_prompt as copy
from services.runtime.ai import kb_display
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_tone

#: Copy budget from the brief: "emoji vừa phải" = at most two per reply.
MAX_COPY_EMOJI = 2


# ── voice conformance of every fixed string ──────────────────────────────────


@pytest.mark.parametrize("name", sorted(persona.FIXED_COPY))
def test_fixed_copy_passes_tone_lint(name: str) -> None:
    text = persona.FIXED_COPY[name]
    assert kb_tone.lint(text) == [], f"{name}: {kb_tone.lint(text)}"
    assert kb_tone.score(text) == 1.0


@pytest.mark.parametrize("name", sorted(persona.FIXED_COPY))
def test_fixed_copy_speaks_as_tim_to_anh_chi(name: str) -> None:
    text = persona.FIXED_COPY[name]
    assert any(ref in text for ref in persona.SELF_REFS), "no self-reference"
    # "anh chị" is the address now (OQ-1); the lint bans bạn/tôi/quý khách.
    assert persona.ADDRESS in text.lower() or name == "SMALLTALK_REPLY"


@pytest.mark.parametrize("name", sorted(persona.FIXED_COPY))
def test_fixed_copy_emoji_is_light_and_from_the_allowed_set(name: str) -> None:
    found = kb_tone.emoji_in(persona.FIXED_COPY[name])
    assert len(found) <= MAX_COPY_EMOJI, f"{name}: {found}"
    assert all(char in persona.ALLOWED_EMOJI for char in found), f"{name}: {found}"


@pytest.mark.parametrize(
    "text",
    [*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS, *persona.FAQ_CLOSERS],
)
def test_faq_wrapper_lines_pass_tone_lint(text: str) -> None:
    assert kb_tone.lint(text) == []


# ── semantics preserved (the voice changed, the meaning did not) ─────────────


def test_scope_ask_back_still_introduces_a_closed_list() -> None:
    """The option list is appended straight after this string (R-17/ADR-0054)."""
    assert persona.NEEDS_SCOPE_REPLY.rstrip().endswith(":")
    rendered = persona.NEEDS_SCOPE_REPLY + copy.scope_options_line(
        [{"label": "Long Châu · Nhà thuốc"}, {"label": "FPTShop"}])
    assert "• Long Châu · Nhà thuốc" in rendered and "• FPTShop" in rendered


def test_clarify_ask_back_still_asks_which_case() -> None:
    assert persona.NEEDS_CLARIFY_REPLY.rstrip().endswith("?")


def test_action_reply_never_implies_it_filed_anything() -> None:
    """Load-bearing phrase — the cascade test asserts it too (R-21/ADR-0053)."""
    assert "chưa thực hiện được" in persona.ACTION_NOT_SUPPORTED_REPLY


@pytest.mark.parametrize("name", [
    "REFUSAL_NO_EVIDENCE", "REFUSAL_VERIFY_FAILED", "OUT_OF_SCOPE_REPLY",
    "ASK_BACK_LIMIT_REPLY",
])
def test_refusals_still_say_they_are_not_answering(name: str) -> None:
    """A friendlier refusal is still a refusal — it must not read like an answer."""
    folded = persona.FIXED_COPY[name].lower()
    assert any(cue in folded for cue in ("không", "chưa", "dừng"))


def test_contact_prefix_is_a_one_line_label() -> None:
    assert persona.CONTACT_PREFIX.endswith(": ")
    assert copy.contact_line("hr@example.com").endswith(
        f"{persona.CONTACT_PREFIX}hr@example.com")
    assert copy.contact_line("") == ""


# ── one source of truth ──────────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(persona.FIXED_COPY))
def test_prompt_module_reexports_the_persona_string_itself(name: str) -> None:
    """``kb_answer_prompt`` must re-export, never re-type, the copy (DRY)."""
    assert getattr(copy, name) is persona.FIXED_COPY[name]


def test_prompt_module_reexports_contact_and_faq_wrapper() -> None:
    assert copy.CONTACT_PREFIX is persona.CONTACT_PREFIX
    assert copy.UNDERSTOOD_AS_PREFIX is persona.UNDERSTOOD_AS_PREFIX
    # TD-0522 (closed by T-13): ``kb_answer_prompt`` must NOT re-export the FAQ
    # wrapper. The alias let a call site write ``copy.faq_reply(...)`` and wrap the
    # persona around an answer while bypassing the ONE display door — no
    # ``frame_strip``, so the thread got a second opener. The voice has one owner
    # (``kb_persona``) and one door (``kb_display.display_reply``).
    assert not hasattr(copy, "faq_reply")
    assert "faq_reply" not in copy.__all__
    assert callable(persona.faq_reply) and callable(kb_display.display_reply)


def test_the_copy_split_kept_every_public_name() -> None:
    """``kb_persona_copy`` is an internal 500-LOC split, not a new import surface.

    The cascade, the frames module, ``kb_answer_prompt`` and these tests all reach
    the fixed copy through ``kb_persona``; this pins the re-export (identity, not
    equality) so the split cannot quietly break a caller — the same guard
    ``test_kb_persona_guard`` puts on the guard-copy split.
    """
    from services.runtime.ai import kb_persona_copy as fixed

    for name in fixed.__all__:
        assert getattr(persona, name) is getattr(fixed, name), name
    # The registry itself must be the SAME dict, so adding a string in one place
    # cannot leave the tone-lint suite walking a stale copy.
    assert persona.FIXED_COPY is fixed.FIXED_COPY
    assert fixed.smalltalk_reply is persona.smalltalk_reply


def test_thanks_copy_closes_the_turn_without_introducing_or_stating_a_fact() -> None:
    """R-32: the third T0 class thanks back, states nothing, invites the next ask."""
    reply = persona.SMALLTALK_THANKS_REPLY
    assert not re.search(r"\d", reply), "a closing line must state no figure"
    assert "Tím là trợ lý" not in reply, "a thank-you must not get the intro"
    assert persona.ADDRESS in reply.lower()
    assert any(ref in reply for ref in persona.SELF_REFS)


# ── the voice never outranks the grounding contract ─────────────────────────


def test_system_prompt_states_the_contract_before_the_voice() -> None:
    prompt = copy.SYSTEM_PROMPT
    assert prompt.startswith(copy.BASE_RULES)
    assert prompt.index("ABSOLUTE RULES") < prompt.index("VOICE")


def test_system_prompt_keeps_the_citation_and_no_answer_contract() -> None:
    prompt = copy.SYSTEM_PROMPT
    assert "[c:<chunk_id>]" in prompt
    # The token appears in the contract AND in the voice block's carve-out.
    assert prompt.count(copy.NO_ANSWER_TOKEN) >= 2
    assert "EXACTLY" in prompt


def test_voice_guide_forbids_changing_figures_and_inventing_facts() -> None:
    guide = persona.voice_guide(copy.NO_ANSWER_TOKEN)
    assert "EXACTLY as the passage writes them" in guide
    assert "never add a fact" in guide
    assert "The rules above this VOICE block always win." in guide
    assert "{token}" not in guide


def test_voice_guide_names_the_persona_and_bans_the_wrong_pronouns() -> None:
    guide = persona.voice_guide(copy.NO_ANSWER_TOKEN)
    assert persona.PERSONA_NAME in guide
    for banned in ("tôi", "bạn", "quý khách"):
        assert banned in guide
    for emoji in persona.ALLOWED_EMOJI:
        assert emoji in guide


# ── T1 FAQ: wrapped, never edited ───────────────────────────────────────────

FAQ_ANSWER = "Nhân viên được nghỉ 12 ngày phép mỗi năm, tính từ 01/01."


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(12)])
def test_faq_answer_stays_a_contiguous_substring(turn_id: str) -> None:
    reply = persona.faq_reply(FAQ_ANSWER, turn_id=turn_id)
    assert FAQ_ANSWER in reply          # contiguous, byte-for-byte
    assert reply.count(FAQ_ANSWER) == 1
    assert reply != FAQ_ANSWER          # a persona wrapper WAS added


def test_faq_wrapper_adds_no_number_or_date_of_its_own() -> None:
    """A wrapper that invented a figure would be an ungrounded claim."""
    reply = persona.faq_reply(FAQ_ANSWER, turn_id="kbt_1")
    around = reply.replace(FAQ_ANSWER, " ")
    assert not any(char.isdigit() for char in around)


def test_faq_wrapper_is_deterministic_in_turn_id() -> None:
    first = persona.faq_reply(FAQ_ANSWER, turn_id="kbt_abc")
    assert first == persona.faq_reply(FAQ_ANSWER, turn_id="kbt_abc")
    # Different turns must not all read the same (that is the point of the pool).
    variants = {persona.faq_reply(FAQ_ANSWER, turn_id=f"kbt_{i}") for i in range(30)}
    assert len(variants) > 1


def test_faq_wrapper_uses_the_full_opener_pool() -> None:
    picked = {persona.faq_opener(f"kbt_{i}") for i in range(200)}
    assert picked == set(persona.FAQ_OPENERS)


def test_faq_wrapper_is_empathetic_on_a_genuinely_heavy_topic() -> None:
    """A bereavement DOES get an acknowledgement — on the thread's first answer.

    (Was "nghỉ việc" until 2026-10-12: a resignation procedure is paperwork, and
    condoling someone for asking about it is the G2 defect. See
    ``test_procedural_questions_get_no_empathy_opener``.)
    """
    reply = persona.faq_reply(
        "Nhân viên được nghỉ 3 ngày khi cha mẹ qua đời.", turn_id="kbt_7",
        question="bố em mất, nghỉ tang được mấy ngày",
    )
    assert reply.startswith(tuple(persona.FAQ_SENSITIVE_OPENERS))
    assert "Nhân viên được nghỉ 3 ngày khi cha mẹ qua đời." in reply


def test_faq_wrapper_leaves_an_empty_answer_alone() -> None:
    """Never dress nothing up as an answer."""
    assert persona.faq_reply("", turn_id="kbt_1") == ""
    assert persona.faq_reply("   ", turn_id="kbt_1") == "   "


@pytest.mark.parametrize("turn_id", [f"kbt_{i}" for i in range(12)])
def test_faq_reply_passes_tone_lint(turn_id: str) -> None:
    assert kb_tone.lint(persona.faq_reply(FAQ_ANSWER, turn_id=turn_id)) == []


# ── G1: the frame is a property of the CONVERSATION, not of one turn ─────────
# Root cause (B's 2026-10-12 transcript, 15 turns): EVERY answer opened with one
# of four fixed lines, so the thread read like a form letter and two answers in a
# row could open identically. These tests are the executable rule.

ANSWERED_BODY = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
ALL_OPENERS = (*persona.FAQ_OPENERS, *persona.FAQ_SENSITIVE_OPENERS)


def _thread(turn_ids, *, questions=None):
    """Run one CONVERSATION through the frame policy.

    Returns ``(frames, replies)``: the ``(opener, closer)`` pair chosen for each
    answer, and the replies as the employee would see them — each answer's reply
    is fed back as history for the next, which is exactly how the cascade calls
    it.
    """
    frames, replies = [], []
    for index, turn_id in enumerate(turn_ids):
        question = (questions or [""] * len(turn_ids))[index]
        opener, closer = persona.frame_for(
            turn_id, question=question, prior_replies=list(replies))
        frames.append((opener, closer))
        replies.append(persona.faq_reply(
            f"{ANSWERED_BODY} (lượt {index})", turn_id=turn_id, question=question,
            prior_replies=list(replies)))
    return frames, replies


def _frame_lines(reply: str) -> list[str]:
    return [line.strip() for line in reply.splitlines()
            if line.strip() in persona.PERSONA_FRAME_LINES]


def test_only_the_first_answer_of_a_thread_carries_an_opener() -> None:
    """Five answers in one conversation ⇒ exactly ONE opener, on the first."""
    frames, replies = _thread([f"kbt_turn{i}" for i in range(5)])
    assert [bool(opener) for opener, _closer in frames] == \
        [True, False, False, False, False]
    assert replies[0].startswith(tuple(ALL_OPENERS))
    for reply in replies[1:]:
        assert not reply.startswith(tuple(ALL_OPENERS))
        # Body first: the answer opens with its own content, not a blank line.
        assert reply.startswith(ANSWERED_BODY)


@pytest.mark.parametrize("seed", range(40))
def test_no_frame_line_is_ever_repeated_inside_one_thread(seed: int) -> None:
    """The whole point: a frame line the employee already read never comes back."""
    _frames, replies = _thread([f"kbt_s{seed}_t{i}" for i in range(6)])
    shown = [line for reply in replies for line in _frame_lines(reply)]
    assert len(shown) == len(set(shown)), shown


@pytest.mark.parametrize("seed", range(40))
def test_no_two_consecutive_answers_share_a_frame_line(seed: int) -> None:
    """Stricter reading of the same rule: never back-to-back, in particular."""
    _frames, replies = _thread([f"kbt_b{seed}_t{i}" for i in range(6)])
    for earlier, later in zip(replies, replies[1:]):
        assert not set(_frame_lines(earlier)) & set(_frame_lines(later))


def test_closers_are_sparse_after_the_first_answer() -> None:
    """A colleague says "cứ hỏi tiếp nha" once, not on every message."""
    later_with_closer = sum(
        1 for turn in range(400)
        if persona.faq_closer(f"kbt_later{turn}",
                              prior_replies=[persona.FAQ_OPENERS[0]])
    )
    assert later_with_closer <= 400 // persona.CLOSER_EVERY


def test_a_refusal_does_not_consume_the_thread_opener() -> None:
    """Refusals/ask-backs carry no frame, so the first REAL answer still greets.

    A thread that starts with "Tím chưa thấy văn bản nào…" has not greeted anyone
    yet — treating it as "already opened" would make the first actual answer land
    with no greeting at all.
    """
    history = [persona.REFUSAL_NO_EVIDENCE, persona.NEEDS_CLARIFY_REPLY]
    opener, _closer = persona.frame_for("kbt_after_refusal", prior_replies=history)
    assert opener in persona.FAQ_OPENERS


def test_empathy_opener_is_spent_once_per_conversation() -> None:
    """The heavy-topic acknowledgement is an opener, so it is a once-per-thread
    thing too — asking three bereavement questions must not be condoled three
    times."""
    questions = ["bố em mất, nghỉ tang được mấy ngày",
                 "giấy tờ nghỉ tang cần những gì",
                 "nghỉ tang có bị trừ lương không"]
    frames, replies = _thread([f"kbt_tang{i}" for i in range(3)],
                              questions=questions)
    assert frames[0][0] in persona.FAQ_SENSITIVE_OPENERS
    assert [opener for opener, _ in frames[1:]] == ["", ""]
    assert sum(1 for reply in replies
               if reply.startswith(tuple(persona.FAQ_SENSITIVE_OPENERS))) == 1


def test_frame_is_deterministic_in_turn_id_and_history() -> None:
    """Same turn id + same history ⇒ same frame, so a replay never drifts."""
    history = [persona.faq_reply(ANSWERED_BODY, turn_id="kbt_first")]
    for _ in range(3):
        assert persona.frame_for("kbt_replay", prior_replies=list(history)) == \
            persona.frame_for("kbt_replay", prior_replies=list(history))
    # ... and the history is what changes it (not a clock, not a random draw).
    assert persona.frame_for("kbt_replay", prior_replies=[])[0] != ""


def test_frame_for_is_the_one_mechanism_behind_both_doors() -> None:
    """``faq_opener``/``faq_closer`` must not be a second policy (DRY)."""
    history = [persona.faq_reply(ANSWERED_BODY, turn_id="kbt_one")]
    for turn_id in (f"kbt_door{i}" for i in range(20)):
        opener, closer = persona.frame_for(turn_id, prior_replies=history)
        assert opener == persona.faq_opener(turn_id, prior_replies=history)
        assert closer == persona.faq_closer(turn_id, prior_replies=history)


def test_frames_used_reads_only_the_closed_set() -> None:
    """A model-invented "opener" in an earlier reply must not count as a frame."""
    assert persona.frames_used(["Chào bạn, câu hỏi hay lắm.\n\nNội dung."]) == frozenset()
    assert persona.frames_used(
        [f"{persona.FAQ_OPENERS[1]}\n\nNội dung."]) == {persona.FAQ_OPENERS[1]}
    assert persona.frames_used(None) == frozenset()


def test_default_history_keeps_every_existing_caller_on_first_reply_behaviour() -> None:
    """``prior_replies`` is optional: no history ⇒ the pre-G1 wrapped shape."""
    reply = persona.faq_reply(FAQ_ANSWER, turn_id="kbt_default")
    assert reply.startswith(tuple(persona.FAQ_OPENERS))
    assert persona.wrap_reply(FAQ_ANSWER, turn_id="kbt_default") == reply


# ── sensitive-topic detection ───────────────────────────────────────────────
# G2 (B 2026-10-12): empathy is for GENUINELY HEAVY life events only. The lists
# below are the rule, executable: anything in the second list used to get a
# condolence opener and must never get one again.


@pytest.mark.parametrize("question", [
    "bố em mất, nghỉ tang được mấy ngày",
    "nhà có đám tang thì được hỗ trợ gì không",
    "bị kỷ luật thì có bị trừ thưởng không",
    "nghỉ ốm có cần giấy bệnh viện không",
    "em bị tai nạn trên đường đi làm thì sao",
    "nằm viện dài ngày thì chế độ thế nào",
    "công ty giảm biên chế thì trợ cấp ra sao",
    "em ly hôn thì cập nhật hồ sơ ở đâu",
])
def test_sensitive_topics_are_detected(question: str) -> None:
    assert persona.is_sensitive(question)


@pytest.mark.parametrize("question", [
    # Everyday procedures — never were sensitive.
    "nghỉ phép năm được mấy ngày",
    "quy trình xin cấp lại thẻ nhân viên",
    "công tác phí đi tỉnh tính thế nào",
    "",
    # G2: these six terms were REMOVED from SENSITIVE_TERMS on 2026-10-12.
    # Resignation paperwork is planned, and maternity is happy news — a
    # condolence opener on either reads like a bot guessing at feelings.
    "làm sao để xin nghỉ việc",
    "em muốn nghỉ việc thì báo trước bao lâu",
    "thôi việc thì được trợ cấp bao nhiêu",
    "chấm dứt hợp đồng cần giấy tờ gì",
    "nghỉ thai sản được bao nhiêu tháng",
    "sinh con thì được trợ cấp gì",
    "chế độ nghỉ sinh của nhà mình thế nào",
])
def test_procedural_questions_get_no_empathy_opener(question: str) -> None:
    assert not persona.is_sensitive(question)
    reply = persona.faq_reply("Nội dung quy định ạ.", turn_id="kbt_g2",
                              question=question)
    assert not reply.startswith(tuple(persona.FAQ_SENSITIVE_OPENERS))


def test_bare_sentinel_mention_fails_verification():
    """'câu hỏi có hai tên bị ẩn (NAME_1, NAME_2)' must never reach the employee."""
    from services.runtime.ai.kb_answer_verify import _BARE_SENTINEL_RE

    assert _BARE_SENTINEL_RE.search("có hai tên bị ẩn (NAME_1, NAME_2)")
    assert not _BARE_SENTINEL_RE.search("Điều 5 khoản 2 — mức 1.500.000 VNĐ")


def test_presidio_person_filter_keeps_vietnamese_names_only():
    from services.runtime.ai.redactor import _looks_vietnamese, _starts_with_vn_surname

    assert _looks_vietnamese("Công thức tính Tặng thưởng shop mới")
    assert not _starts_with_vn_surname("Tặng thưởng")
    assert not _starts_with_vn_surname("Công đoàn")
    assert _starts_with_vn_surname("Nguyễn Văn An")
    assert _starts_with_vn_surname("Đặng Thị Bích")
    assert not _looks_vietnamese("Please call John Smith")


def test_routine_questions_do_not_get_a_condolence_opener():
    """Golden 2026-10-09: 'thẻ FPT care' got 'chắc bạn đang suy nghĩ nhiều'."""
    from services.runtime.ai.kb_persona import is_sensitive

    assert not is_sensitive("vẫn chưa nhận được thẻ FPT care?")
    assert not is_sensitive("khi nào được tăng lương")
    assert is_sensitive("bố mất có được hỗ trợ đám tang không")
