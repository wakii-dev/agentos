"""Fixed user-facing copy for the "Tím" persona — every TERMINAL reply (R-32).

Split out of :mod:`kb_persona` (2026-10-13) to stay under the 500-LOC guardrail,
exactly like :mod:`kb_persona_guard` before it; :mod:`kb_persona` re-exports every
public name, so callers keep importing ``kb_persona.*`` from one place and this
module is an internal split, NOT a new import surface (pinned by
``test_kb_persona.py::test_the_copy_split_kept_every_public_name``).

What lives here: the strings shown when a turn ENDS without a composed answer —
refusals, ask-backs, the T0 smalltalk classes, out-of-scope and the Phase-2 action
reply — plus :data:`FIXED_COPY`, the registry the tone-lint suite walks so a new
string cannot be added without being voice-checked. What stays in
:mod:`kb_persona`: the identity (name, self-refs, address, emoji set), the
sensitivity detector, the T2 voice guide and the FAQ frame policy.

Imports only :func:`services.runtime.ai.kb_scope.fold` and ``DEFAULT_CONTACT``
from :mod:`kb_persona_guard` — nothing from :mod:`kb_persona` ⇒ no cycle.
"""
from __future__ import annotations

import re

from .kb_persona_guard import DEFAULT_CONTACT
from .kb_scope import fold

# Semantics are PINNED to the pre-persona copy: a refusal still refuses, an
# ask-back still offers the same closed list, nothing new is promised. Only the
# wording changed. Every string below is asserted clean by test_kb_persona.py via
# kb_tone.lint.

#: R-07 standard refusal — no evidence retrieved / evidence gate stopped the turn.
REFUSAL_NO_EVIDENCE = (
    "Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ việc này 🥲 Tím không "
    "trả lời đoán, sợ anh chị làm theo rồi sai. Tím ghi lại câu hỏi để bên mình "
    "bổ sung tài liệu nha."
)

#: ADR-0050 §4 — shown INSTEAD of the streamed text when the verifier rejects it.
REFUSAL_VERIFY_FAILED = (
    "Tím soạn xong rồi, nhưng đối chiếu lại với văn bản gốc thì chưa khớp 🙈 Tím "
    "giữ lại, không đưa anh chị nội dung chưa chắc. Anh chị thử hỏi cụ thể hơn "
    "giúp Tím nhé — tên văn bản hoặc điều khoản. Hoặc anh chị liên hệ đầu mối "
    "ngay bên dưới."
)

#: R-25 — same scope, two sources in force that disagree. A ``kb_conflict`` is
#: already filed; answering from either side would be picking one, so the turn
#: refuses and hands over the owner contact.
REFUSAL_CONFLICT = (
    "Tím thấy hai văn bản đang còn hiệu lực nói khác nhau về việc này 🥲 Tím "
    "không chọn bên nào, vì chọn sai là anh chị làm sai theo. Tím đã gắn cờ để "
    "bên mình rà lại nguồn nha."
)

#: ADR-0054 §2 — more than one applicability scope, answers may differ. Ends with
#: ":" because the closed option list is appended right after it.
NEEDS_SCOPE_REPLY = (
    "Câu này mỗi đơn vị một quy định khác nhau nè. Tím không chọn thay anh chị "
    "đâu 😊 Anh chị bấm đúng phạm vi của mình để Tím trả lời chuẩn nha:"
)

#: R-31 — cùng phạm vi nhưng căn cứ nằm ở nhiều mục (nhiều trường hợp khác nhau).
NEEDS_CLARIFY_REPLY = (
    "Trong phạm vi này Tím thấy mấy mục cho các trường hợp khác nhau. Tím không "
    "đoán bừa đâu nha 😊 Anh chị đang hỏi về trường hợp nào thế?"
)

#: R-31 — hết lượt hỏi lại (MAX_CLARIFY). Không hỏi thêm, chuyển đầu mối.
ASK_BACK_LIMIT_REPLY = (
    "Tím hỏi lại mấy lần mà vẫn chưa gom đủ căn cứ để trả lời chắc chắn 🥲 Tím "
    "dừng ở đây, không đưa anh chị thông tin sai. Anh chị liên hệ đầu mối ngay "
    "bên dưới nhé. Hoặc mở hội thoại mới, nói rõ đơn vị và trường hợp cụ thể, "
    "Tím làm lại từ đầu nha."
)

#: R-29 — câu hỏi nối tiếp không hiểu được từ lịch sử ⇒ nhờ người dùng nói lại.
REWRITE_UNCLEAR_REPLY = (
    "Tím chưa chắc câu vừa rồi đang nối tiếp ý nào ở trên 🙈 Tím không đoán đâu. "
    "Anh chị nhắc lại câu hỏi đầy đủ giúp Tím nhé — nói rõ chủ đề, kèm đơn vị "
    "nếu có."
)

#: T0 ``smalltalk`` — not a knowledge gap, so it is NOT logged as unanswered.
SMALLTALK_REPLY = (
    "Hiii, Tím đây nè 💜 Tím là trợ lý tra quy định, quy trình nội bộ của nhà "
    "mình. Anh chị cứ hỏi Tím về chế độ, thủ tục hay quy trình nha — Tím trả lời "
    "kèm trích dẫn văn bản luôn!"
)

#: Smalltalk that carries a LOW MOOD — the employee is venting, not asking. Folded
#: whole-phrase match (same mechanism as :data:`SENSITIVE_TERMS`) used ONLY by
#: :func:`smalltalk_reply`: these terms must never reach the FAQ opener pools,
#: where acknowledging a mood the harness merely guessed at was the G2 defect.
LOW_MOOD_TERMS = (
    "ap luc", "cang thang", "stress", "met qua", "met moi", "buon qua", "chan qua",
    "qua tai", "kiet suc", "nan qua", "tui than", "khong muon lam",
)
_LOW_MOOD_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(t) for t in LOW_MOOD_TERMS) + r")(?![a-z])")

#: T0 ``smalltalk`` for a vent. Warm, states NO fact (so there is nothing for the
#: verifier to prove and nothing invented), and points at the humans who can
#: actually help — the same support channel the R-8 copy uses.
SMALLTALK_VENTING_REPLY = (
    "Nghe vậy Tím thương anh chị quá 🥲 Tím là bé trợ lý tra quy định, không kể "
    "chuyện vui được. Anh chị cần tra chế độ gì là Tím có mặt liền nha. Còn nếu "
    f"mệt thật, anh chị nói với quản lý trực tiếp, hoặc nhắn {DEFAULT_CONTACT} nhé 💜"
)


#: Smalltalk that CLOSES the exchange — a thank-you, not a question. Folded
#: whole-phrase markers (the :data:`LOW_MOOD_TERMS` mechanism), so "cảm ơn" and
#: "cám ơn" both arrive as ``cam on`` and one marker covers both spellings plus
#: "ok cảm ơn" / "cảm ơn em nhé" / "cảm ơn nhiều".
#:
#: **Why this class exists (2026-10-13).** A closing thanks is ALREADY routed to
#: T0 smalltalk by design — :mod:`kb_answer` runs the T0 kNN on the raw message
#: BEFORE the rewrite, on every turn and regardless of thread length, so "cảm ơn
#: nha" is never handed to the rewriter (that was the 2026-10-10 fix: 360/5075
#: turns came back "please restate your question" when the user said thank you).
#: But :func:`smalltalk_reply` had only TWO classes — vent and intro — so the
#: thank-you was answered with the INTRODUCTION ("Hiii, Tím đây nè 💜 Tím là trợ
#: lý…"). Introducing yourself as the other person says goodbye is the defect.
#:
#: It is a COPY-CLASS gap, not a routing bug, which is why the fix lives here and
#: the cascade is untouched: the generic tier that owns "which words does a
#: terminal smalltalk turn get" is this module (rules.md §4.7 — the voice is owned
#: by the persona, §13.3 — fix at the layer that allows the whole class).
THANKS_TERMS = (
    "cam on", "thank", "thanks", "tks", "thks", "thanh kiu",
)
_THANKS_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(t) for t in THANKS_TERMS) + r")(?![a-z])")

#: T0 ``smalltalk`` for a closing thank-you. Thanks back and leaves the door open
#: WITHOUT re-introducing itself, and states NO fact — no number, no date, no
#: condition — so there is nothing for the verifier to prove and nothing invented.
#: Leaving the door open is also what makes a mis-class harmless: a message that
#: both greets and thanks loses no information by getting this line instead of the
#: intro, because it still invites the next question.
SMALLTALK_THANKS_REPLY = (
    "Dạ, có gì đâu anh chị 💜 Tím giúp được là Tím vui rồi. Lúc nào cần tra quy "
    "định hay chế độ gì, anh chị cứ nhắn Tím nha!"
)


def smalltalk_reply(question: str = "") -> str:
    """The T0 ``smalltalk`` reply for ``question`` — one of THREE classes.

    Precedence, deterministic and folded-whole-phrase throughout (no model, so a
    replayed transcript and a golden run read identically):

    1. **vent** (:data:`LOW_MOOD_TERMS`) — a low mood outranks a thank-you, so
       "cảm ơn em, nay mệt quá" gets the line that points at a human rather than a
       cheerful "có gì đâu".
    2. **thanks** (:data:`THANKS_TERMS`) — a closing remark is thanked back and
       invited to ask again, NEVER introduced to (see :data:`THANKS_TERMS`).
    3. **intro** (:data:`SMALLTALK_REPLY`) — the default, and what every greeting
       ("xin chào", "hello", "em là ai") still gets.
    """
    folded = fold(question or "")
    if _LOW_MOOD_RE.search(folded):
        return SMALLTALK_VENTING_REPLY
    if _THANKS_RE.search(folded):
        return SMALLTALK_THANKS_REPLY
    return SMALLTALK_REPLY

#: T0 ``out_of_scope`` — a real question the KB cannot serve (logged, R-07).
OUT_OF_SCOPE_REPLY = (
    "Câu này nằm ngoài kho văn bản nội bộ mà Tím tra được 🥲 Tím không trả lời "
    "khi không có căn cứ, sợ sai. Tím ghi lại câu hỏi của anh chị rồi nha."
)

#: T0 ``action:*`` — Phase 2 (R-21 / ADR-0053). Still a flat refusal: the persona
#: must never make it SOUND like something was filed ("chưa thực hiện được" is the
#: load-bearing phrase and is asserted by the cascade test).
ACTION_NOT_SUPPORTED_REPLY = (
    "Hiện Tím chỉ tra cứu và trả lời về quy trình, quy định thôi. Mấy việc như "
    "tạo đơn hay gửi yêu cầu thì Tím chưa thực hiện được thay anh chị 🙈 Anh chị "
    "hỏi Tím về quy định liên quan, Tím chỉ anh chị thủ tục nha."
)

#: Appended to a refusal when the source documents declare an owner contact
#: (R-07). Mirrored by the FE bubble (``kbLabels.TIM.contactPrefix``) — change
#: both sides together.
CONTACT_PREFIX = "Đầu mối giúp anh chị: "

#: R-29 — prefix of the line that shows how the follow-up was understood. Lives
#: here so the FE label (``ChatBubble``) and this module say the same thing.
UNDERSTOOD_AS_PREFIX = "Tím hiểu câu hỏi là:"


#: Every fixed reply the employee can see — the lint suite walks this so a new
#: string cannot be added without being tone-checked.
FIXED_COPY = {
    "REFUSAL_NO_EVIDENCE": REFUSAL_NO_EVIDENCE,
    "REFUSAL_VERIFY_FAILED": REFUSAL_VERIFY_FAILED,
    "REFUSAL_CONFLICT": REFUSAL_CONFLICT,
    "NEEDS_SCOPE_REPLY": NEEDS_SCOPE_REPLY,
    "NEEDS_CLARIFY_REPLY": NEEDS_CLARIFY_REPLY,
    "ASK_BACK_LIMIT_REPLY": ASK_BACK_LIMIT_REPLY,
    "REWRITE_UNCLEAR_REPLY": REWRITE_UNCLEAR_REPLY,
    "SMALLTALK_REPLY": SMALLTALK_REPLY,
    "SMALLTALK_VENTING_REPLY": SMALLTALK_VENTING_REPLY,
    "SMALLTALK_THANKS_REPLY": SMALLTALK_THANKS_REPLY,
    "OUT_OF_SCOPE_REPLY": OUT_OF_SCOPE_REPLY,
    "ACTION_NOT_SUPPORTED_REPLY": ACTION_NOT_SUPPORTED_REPLY,
}

__all__ = [
    "ACTION_NOT_SUPPORTED_REPLY", "ASK_BACK_LIMIT_REPLY", "CONTACT_PREFIX",
    "FIXED_COPY", "LOW_MOOD_TERMS", "NEEDS_CLARIFY_REPLY", "NEEDS_SCOPE_REPLY",
    "OUT_OF_SCOPE_REPLY", "REFUSAL_CONFLICT", "REFUSAL_NO_EVIDENCE",
    "REFUSAL_VERIFY_FAILED", "REWRITE_UNCLEAR_REPLY", "SMALLTALK_REPLY",
    "SMALLTALK_THANKS_REPLY", "SMALLTALK_VENTING_REPLY", "THANKS_TERMS",
    "UNDERSTOOD_AS_PREFIX", "smalltalk_reply",
]


