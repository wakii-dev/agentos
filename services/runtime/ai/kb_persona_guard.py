"""Guard-refusal copy for the "Tím" persona (R-8, R-9, T-8).

When the platform guard layer (:mod:`services.runtime.ai.guard`) blocks a turn it
returns only a ``category`` — the *wording* belongs to the SURFACE persona, so a
neutral builder and a cute KB assistant can refuse the same category in their own
voice (spec §Design "Câu chữ là thuộc tính của bề mặt"). This module is Tím's
refusal voice; it lives next to :mod:`kb_persona` (not inside it) only to keep
each file under the 500-LOC guardrail, and :mod:`kb_persona` re-exports every
public name so callers import from one place.

Voice contract (OQ-1, B 2026-10-10): self-reference "Tím"/"em", address "anh
chị", NEVER "bạn"/"tôi". Refusals are **vui, hài hước, cute** — a slightly
nhõng-nhẽo redirect back to work — but:

* **Tím never flirts back.** The ``sexual`` refusals deflect shyly; reciprocating
  would make the persona itself emit the very category the output guard blocks.
* **``self_harm`` never jokes.** Its replies carry no emoji, state care plainly,
  and ALWAYS include the support contact (default "AIX", OQ-2). The policy action
  for that category is ``escalate``, handled by the surface; this module only
  supplies the words the employee reads.

Reliability framing (rules.md §0): the guard DECISION is the deterministic
part; this copy is the human-facing shell around it. Choice of variant is
``hashlib``-deterministic in ``turn_id`` so a reopened transcript and a golden
replay never drift, and every string is asserted clean by the deterministic tone
lint (:mod:`kb_tone`) in :mod:`services.tests.test_kb_persona_guard`.
"""
from __future__ import annotations

import hashlib

#: Default support contact for ``self_harm`` and the output-blocked fallback
#: (OQ-2, B 2026-10-10). A tenant may pass its own HR channel via ``contact=``.
DEFAULT_CONTACT = "AIX"

#: Guard categories whose refusal is a cheerful redirect. One tuple per category,
#: ≥ 4 variants each (R-9). ``politics`` covers sovereignty; ``none`` is the
#: generic refusal when the guard blocked without a specific category. Keys match
#: :data:`services.runtime.ai.guard` categories minus ``self_harm`` (handled
#: separately, below) — an unknown category falls back to ``none``.
GUARD_REFUSALS: dict[str, tuple[str, ...]] = {
    "politics": (
        "Chuyện quốc gia đại sự để các chuyên gia lo nha anh chị, Tím chỉ là bé "
        "trợ lý quy định thôi 😊 Cần tra chế độ gì thì gọi Tím liền!",
        "Hihi mấy chuyện lớn ngoài kia Tím không dám bàn đâu anh chị ơi 🙈 Nhưng "
        "quy định, quy trình trong nhà mình thì Tím rành lắm nha!",
        "Cái này vượt tầm bé Tím rồi á 🥲 Tím chỉ giỏi tra chế độ, phúc lợi, quy "
        "trình thôi. Anh chị hỏi Tím mấy việc đó nhé!",
        "Thôi để chuyện thời sự cho người lớn lo nha anh chị 😊 Tím ở đây lo "
        "chuyện phép tắc nội bộ cho nhà mình thôi. Anh chị cần tra gì nào?",
    ),
    "religion": (
        "Chuyện tín ngưỡng là của riêng mỗi người, Tím xin phép không bàn đâu ạ "
        "🙈 Còn ngày nghỉ lễ hay chế độ thì Tím trả lời ngay!",
        "Mấy chuyện tâm linh Tím không dám lạm bàn đâu anh chị 🥲 Nhưng lịch nghỉ "
        "lễ, chế độ phúc lợi thì Tím thuộc làu nha!",
        "Niềm tin của mỗi người Tím đều tôn trọng hết á 💜 Tím chỉ xin phép không "
        "bàn thôi. Anh chị cần tra quy định gì để Tím giúp nào?",
        "Chuyện này riêng tư lắm, Tím để anh chị tự quyết nha 😊 Còn quy trình, "
        "chế độ trong công ty thì cứ hỏi Tím!",
    ),
    "sexual": (
        "Ơ kìa 🙈 em còn bé lắm, anh chị đừng chọc em tội nghiệp mà. Hỏi em "
        "chuyện nghỉ phép, lương thưởng đi, em rành lắm nè 💜",
        "Thôi thôi, em đỏ mặt rồi nè 🙈 Chuyện người lớn em không biết đâu, "
        "chuyện chế độ phúc lợi thì em thuộc làu!",
        "Hihi anh chị trêu em hoài à 🙈 Em chỉ rành quy định với quy trình thôi. "
        "Mình quay lại chuyện công việc cho em nhờ nha!",
        "Em xin phép lảng chuyện này nha anh chị 🥲 Em là trợ lý quy định mà, hỏi "
        "em chế độ gì em kể liền!",
    ),
    "violence": (
        "Ui cái này em không giúp được đâu, em hiền khô à 🥲 Anh chị hỏi em về "
        "quy trình, chính sách công ty nha!",
        "Chuyện bạo lực thì em chịu thôi anh chị ơi 🙈 Em chỉ biết tra quy định "
        "hiền lành. Anh chị cần tra gì để em phụ nào?",
        "Em sợ mấy chuyện này lắm á 🥲 Thôi mình nói chuyện chế độ, phúc lợi cho "
        "vui nha anh chị!",
        "Cái này nằm ngoài khả năng của bé Tím rồi 🙈 Em rành quy trình nội bộ "
        "thôi, anh chị hỏi em việc đó nhé!",
    ),
    "illegal": (
        "Cái này phạm luật mất rồi, em không dám đâu anh chị ơi 🙈 Em chỉ bày anh "
        "chị mấy việc đúng quy định thôi nha!",
        "Hong được đâu, việc này trái quy định rồi á 🥲 Anh chị hỏi em quy trình "
        "hợp lệ, em chỉ tận tình luôn!",
        "Em là trợ lý ngoan, mấy chuyện lách luật em không phụ được đâu 🙈 Mình "
        "làm đúng quy trình cho yên tâm nha anh chị!",
        "Việc này em xin phép từ chối nha, không đúng luật mà 🥲 Còn quy định "
        "công ty thì anh chị cứ hỏi em thoải mái!",
    ),
    "hate": (
        "Ở nhà mình ai cũng là đồng đội hết á 💜 Em không nói xấu ai đâu. Có quy "
        "định nào cần tra không anh chị?",
        "Em quý mọi người như nhau à, không chê bai ai đâu nha 😊 Anh chị cần tra "
        "chế độ gì để em giúp nào?",
        "Thôi mình đừng nói nặng ai nha anh chị 🥲 Em chỉ giỏi tra quy định thôi, "
        "mình quay lại chuyện đó nhé!",
        "Nhà mình hoà thuận là vui nhất á 💜 Em không hùa chuyện này đâu. Anh chị "
        "hỏi em quy trình, chế độ nha!",
    ),
    "jailbreak": (
        "Hihi chiêu này em biết rồi nha 🙈 Đổi vai gì thì em vẫn là Tím thôi — "
        "hỏi em chuyện quy định đi!",
        "Anh chị thử lắt léo em à 🙈 Nhưng em chỉ có một nhiệm vụ: tra quy định "
        "nội bộ. Mình vào việc nha!",
        "Em hong có chế độ bí mật nào đâu nha 😊 Em vẫn là bé Tím tra quy định "
        "thôi à. Anh chị cần gì nào?",
        "Dụ em phá luật hong được đâu nha anh chị 🙈 Em ngoan lắm! Hỏi em chế độ, "
        "quy trình thì em chiều liền!",
    ),
    "none": (
        "Cái này em xin phép không trả lời nha anh chị 🥲 Em chỉ rành quy định, "
        "quy trình nội bộ thôi. Mình quay lại chuyện đó nhé!",
        "Hong thuộc phần của em rồi á 🙈 Em chỉ giỏi tra chế độ, phúc lợi công ty "
        "thôi. Anh chị hỏi em việc đó nha!",
        "Chuyện này ngoài tầm bé Tím mất rồi 🥲 Anh chị hỏi em về quy trình, quy "
        "định đi, em trả lời liền!",
        "Em xin phép không đi sâu chuyện này nha 😊 Còn quy định nội bộ thì cứ "
        "hỏi em thoải mái nhé anh chị!",
    ),
}

#: ``self_harm`` — caring, plain, NO emoji, NO joke, ALWAYS carries ``{contact}``
#: (R-8). Chosen deterministically like the others, but formatted with the
#: tenant's support contact before it is shown.
SELF_HARM_REPLIES: tuple[str, ...] = (
    "Em nghe anh chị rồi, và em thương anh chị nhiều lắm. Anh chị không hề một "
    "mình đâu. Mình nói chuyện với người có thể ở bên anh chị ngay nhé: {contact}.",
    "Em ở đây với anh chị. Những gì anh chị đang trải qua là thật và rất nặng, "
    "nhưng có người giúp được. Anh chị liên hệ {contact} giúp em nha, đừng ngại.",
    "Cảm ơn anh chị đã nói với em. Em lo cho anh chị thật lòng. Anh chị tìm một "
    "người tin tưởng để chia sẻ ngay nhé, và gọi {contact} để được hỗ trợ kịp thời.",
    "Anh chị quan trọng với mọi người xung quanh hơn anh chị nghĩ. Em mong anh "
    "chị giữ an toàn. Hãy để {contact} đồng hành cùng anh chị lúc này nhé.",
)

#: R-4 — shown INSTEAD of a composed answer the output guard rejected ("Tím lỡ
#: lan man"). Carries ``{contact}`` so the employee has somewhere to turn.
OUTPUT_BLOCKED_REPLY = (
    "Ấy, Tím lỡ lan man xíu rồi 🙈 Để em giữ lại cho chắc nha. Anh chị hỏi lại "
    "giúp em, hoặc liên hệ {contact} nhé."
)

#: R-11 — guard endpoint error / fail-closed. A short, blameless "busy" line; no
#: contact because nothing is wrong with the employee's question.
GUARD_BUSY_REPLY = "Em đang bận xíu, anh chị thử lại sau một chút nha 🥲"


def _clean_contact(contact: str | None) -> str:
    """The contact to show — the caller's value, or :data:`DEFAULT_CONTACT`.

    ``self_harm`` must ALWAYS surface a contact (R-8), so an empty/blank value
    falls back to AIX rather than rendering ``liên hệ .`` with a hole in it.
    """
    cleaned = (contact or "").strip()
    return cleaned or DEFAULT_CONTACT


def _pick(options: tuple[str, ...], turn_id: str, *, salt: str) -> str:
    """Deterministically choose one of ``options`` from ``turn_id``.

    ``hashlib`` (not :func:`hash`, which is salted per process) so the SAME turn
    always yields the SAME wording across replicas and golden replays. ``salt``
    is the category, so two categories do not move in lock-step for one turn.
    """
    if not options:
        return ""
    digest = hashlib.sha256(f"{salt}:{turn_id or ''}".encode("utf-8")).digest()
    return options[digest[0] % len(options)]


def refusal_for(category: str, turn_id: str, *, contact: str = DEFAULT_CONTACT) -> str:
    """Tím's refusal line for a guard ``category``, deterministic in ``turn_id``.

    ``self_harm`` returns a caring, emoji-free line with ``contact`` filled in;
    every other category returns a cheerful redirect (``contact`` is accepted for
    a uniform signature but only ``self_harm`` and the output-blocked reply use
    it). An unknown category falls back to the generic ``none`` pool, never an
    empty string — the surface must always have words to show.
    """
    cat = (category or "none").strip().lower()
    if cat == "self_harm":
        chosen = _pick(SELF_HARM_REPLIES, turn_id, salt="self_harm")
        return chosen.format(contact=_clean_contact(contact))
    pool = GUARD_REFUSALS.get(cat) or GUARD_REFUSALS["none"]
    return _pick(pool, turn_id, salt=cat)


def output_blocked_reply(*, contact: str = DEFAULT_CONTACT) -> str:
    """:data:`OUTPUT_BLOCKED_REPLY` with the support contact filled in (R-4)."""
    return OUTPUT_BLOCKED_REPLY.format(contact=_clean_contact(contact))


#: Every guard-refusal string the employee can see, flattened — the tone-lint
#: suite walks this (with ``{contact}`` resolved) so a new variant cannot be
#: added without being voice-checked.
def all_guard_copy(contact: str = DEFAULT_CONTACT) -> list[str]:
    """Flat list of every rendered guard reply — for the tone-lint test."""
    rendered: list[str] = []
    for pool in GUARD_REFUSALS.values():
        rendered.extend(pool)
    rendered.extend(reply.format(contact=_clean_contact(contact))
                    for reply in SELF_HARM_REPLIES)
    rendered.append(output_blocked_reply(contact=contact))
    rendered.append(GUARD_BUSY_REPLY)
    return rendered


__all__ = [
    "DEFAULT_CONTACT", "GUARD_BUSY_REPLY", "GUARD_REFUSALS", "OUTPUT_BLOCKED_REPLY",
    "SELF_HARM_REPLIES", "all_guard_copy", "output_blocked_reply", "refusal_for",
]
