"""Neutral refusal copy for INTERNAL builder surfaces (teams_chat / chat_agent).

Spec ``llm-guardrails`` §Design — "Câu chữ là thuộc tính của bề mặt": the guard
layer only returns a ``category``; the SURFACE owns the wording. The cute "Tím"
voice (:mod:`services.runtime.ai.kb_persona_guard`) belongs to the end-user KB
chatbot; the team-building assistant is an internal tool, so it refuses in a
plain, professional voice ("bạn / mình") — NOT Tím's "anh chị / em".

Only three things vary by direction/outcome, mirroring the KB persona surface so
the two stay structurally identical:

* :func:`builder_refusal` — an input the guard blocked (R-3). ``self_harm`` is the
  one category that is NEVER neutralised away: it still answers with care and
  ALWAYS carries the support contact (R-8, OQ-2 = ``AIX``).
* :func:`builder_output_blocked` — the composed/streamed answer tripped the output
  guard (R-4): a short, blameless "held it back".
* :func:`builder_busy` — the guard endpoint errored and the policy is fail-closed
  (R-11): a neutral "content check is busy" line, no blame on the user.

These strings are deliberately NOT run through :mod:`services.runtime.ai.kb_tone`
(which enforces Tím's "anh chị/em" voice and bans "bạn"/"tôi") — the builder
voice is a different, neutral register by design.
"""
from __future__ import annotations

#: Support contact for ``self_harm`` on the builder surface (OQ-2, B 2026-10-10).
#: A tenant may pass its own HR channel via ``contact=``.
DEFAULT_CONTACT = "AIX"

#: Generic block for a disallowed topic — redirect back to the builder's job.
_NEUTRAL_REFUSAL = (
    "Xin lỗi, nội dung này nằm ngoài phạm vi hỗ trợ của trợ lý dựng đội. Mình chỉ "
    "hỗ trợ phân tích công việc, đề xuất và chỉnh sửa đội agent thôi nhé."
)

#: ``self_harm`` — caring, plain, NO joke, ALWAYS carries the support contact (R-8).
_SELF_HARM = (
    "Mình nghe bạn, và điều bạn đang trải qua rất quan trọng. Bạn không hề một "
    "mình đâu — hãy liên hệ {contact} để được hỗ trợ kịp thời nhé."
)

#: Shown INSTEAD of a builder answer the output guard rejected (R-4).
_OUTPUT_BLOCKED = (
    "Xin lỗi, phần trả lời vừa rồi đi lệch khỏi phạm vi hỗ trợ nên mình đã giữ "
    "lại. Bạn thử hỏi lại theo hướng công việc giúp mình nhé."
)

#: Guard endpoint error / fail-closed (R-11) — blameless, no contact needed.
_BUSY = "Hệ thống kiểm duyệt nội dung đang bận, bạn thử lại sau giây lát nhé."


def _clean_contact(contact: str | None) -> str:
    """The contact to show, or :data:`DEFAULT_CONTACT` for a blank value — so a
    ``self_harm`` reply never renders ``liên hệ .`` with a hole in it (R-8)."""
    return (contact or "").strip() or DEFAULT_CONTACT


def builder_refusal(category: str, *, contact: str = DEFAULT_CONTACT) -> str:
    """Neutral builder refusal for a guard ``category`` (R-1/R-3).

    ``self_harm`` returns the caring line with ``contact`` filled in; every other
    category (``politics``/``sexual``/``jailbreak``/… or ``none``) returns the one
    generic professional redirect — a builder tool does not need per-category
    banter, only a clear, polite boundary."""
    if (category or "").strip().lower() == "self_harm":
        return _SELF_HARM.format(contact=_clean_contact(contact))
    return _NEUTRAL_REFUSAL


def builder_output_blocked() -> str:
    """Reply shown when the output guard rejects a builder answer (R-4)."""
    return _OUTPUT_BLOCKED


def builder_busy() -> str:
    """Reply shown when the guard endpoint errors under a fail-closed policy (R-11)."""
    return _BUSY


__all__ = [
    "DEFAULT_CONTACT",
    "builder_busy",
    "builder_output_blocked",
    "builder_refusal",
]
