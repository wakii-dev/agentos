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

Imports only :func:`services.runtime.ai.kb_scope.fold`, ``DEFAULT_CONTACT``
from :mod:`kb_persona_guard` and ``RECHECK_LABEL`` from :mod:`chat_run_followup` (which
imports no persona module) — nothing from :mod:`kb_persona` ⇒ no cycle.
"""
from __future__ import annotations

import re

from .chat_run_followup import RECHECK_LABEL
from .kb_persona_guard import DEFAULT_CONTACT
from .kb_scope import fold

# Semantics are PINNED to the pre-persona copy: a refusal still refuses, an
# ask-back still offers the same closed list, nothing new is promised. Only the
# wording changed. Every string below is asserted clean by test_kb_persona.py via
# kb_tone.lint.

#: R-07 standard refusal — no evidence retrieved / evidence gate stopped the turn.
#: Rendered from :data:`_NO_EVIDENCE_TMPL` so the R-5 variant that NAMES the topic
#: is the same sentence with one slot filled, never a second string that could
#: drift from this one.
_NO_EVIDENCE_TMPL = (
    "Tím tìm trong kho văn bản mà chưa thấy chỗ nào nói rõ {about} 🥲 Tím không "
    "trả lời đoán, sợ anh chị làm theo rồi sai. Tím ghi lại câu hỏi để bên mình "
    "bổ sung tài liệu nha."
)
REFUSAL_NO_EVIDENCE = _NO_EVIDENCE_TMPL.format(about="việc này")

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
#: Same slot mechanism as :data:`_NO_EVIDENCE_TMPL`: R-3 wants the ask-back to
#: NAME the subject ("Về nghỉ phép năm thì …"), so the employee can tell at a
#: glance whether the assistant understood the question at all.
_NEEDS_CLARIFY_TMPL = (
    "{about}Tím thấy mấy mục cho các trường hợp khác nhau. Tím không "
    "đoán bừa đâu nha 😊 Anh chị đang hỏi về trường hợp nào thế?"
)
NEEDS_CLARIFY_REPLY = _NEEDS_CLARIFY_TMPL.format(about="Trong phạm vi này ")

#: R-4 (spec ``kb-clarify-intent-first``) — the LAST button of every ``needs_clarify``
#: ask-back. Not in :data:`FIXED_COPY`: that registry is the set of terminal
#: REPLIES the tone suite walks (each must carry a self-reference and address the
#: reader as "anh chị"), and this is a BUTTON label, which must stay short enough
#: to read on one line. It is still persona copy and still linted — by
#: ``test_kb_clarify_intent.py::test_the_escape_label_is_in_tim_voice``.
#:
#: Says what happens next, so the way out is never a surprise: the turn answers
#: from the best passage of the whole scope instead of one chosen case
#: (``kb_clarify.restrict`` + :data:`kb_clarify.ESCAPE_SECTION_ID`). The earlier
#: bubble keeps its buttons, so the specific cases remain one click away.
CLARIFY_ESCAPE_LABEL = "Không phải mấy trường hợp trên — Tím trả lời theo mục sát nhất nha"

#: Fixed replies that carry a ``{about}`` slot → how that slot is filled once the
#: question's topic is known. A CLOSED registry, because the cascade hands the
#: frame layer a fixed CONSTANT (it cannot pass a template), so this is the only
#: place that can tell "nothing on this topic" apart from any other refusal.
_TOPIC_AWARE: dict[str, tuple[str, str]] = {
    REFUSAL_NO_EVIDENCE: (_NO_EVIDENCE_TMPL, "về {topic}"),
    NEEDS_CLARIFY_REPLY: (_NEEDS_CLARIFY_TMPL, "Về {topic} thì "),
}


#: Words a quoted topic phrase may not END on (R-3 secondary, BUG-1).
#:
#: The refusal and the ask-back quote the employee's own words back
#: (:func:`with_topic`). The phrase itself is built upstream as one whole span of
#: the question between phrase boundaries (``kb_clarify.topic_phrase``), and a span
#: breaks on a question word and on any token carrying a digit — so a question ending
#: "… đi công tác ở tỉnh khác **khoảng 3 ngày**" breaks at "3" and leaves the run
#: hanging on "khoảng". The CI check of 2026-10-16 caught exactly that: *"Tím …
#: chưa thấy chỗ nào nói rõ về công tác ở tỉnh khác khoảng 🥲"*.
#:
#: The diagnosis in that report ("cắt theo độ dài" — cut by length) is NOT what
#: the code does: nothing truncates mid-word, the phrase is dropped whole when it
#: exceeds ``TOPIC_PHRASE_CHARS``. The real defect is a PHRASE-BOUNDARY one, which
#: is why the fix trims whole words here instead of touching a character budget.
#:
#: Why this module and not the phrase builder: these words are perfectly good
#: TOPIC words for retrieval and for the ask-back's topicality test, so removing
#: them from ``kb_clarify_terms.TOPIC_STOP`` would change which candidates count
#: as on-topic on every surface. What is wrong is only quoting a phrase that ENDS
#: on one, and :func:`with_topic` is the single door every quoted topic passes
#: through (refusal + ask-back, both in ``kb_answer_frames``), so the rule belongs
#: here.
#:
#: A CLOSED, hand-curated class — Vietnamese approximators and bound openers,
#: which need a complement to mean anything — in the same spirit as
#: :data:`LOW_MOOD_TERMS` and :data:`THANKS_TERMS`. Compared on the word AS TYPED
#: (lower-cased), deliberately NOT accent-folded: folding collapses distinct
#: words, and "hơn" folds onto "hôn" ("nghỉ kết hôn"), so a folded rule would cut
#: "nghỉ kết hôn" down to "nghỉ kết". "khoang" is the one unaccented form
#: included, because it is the measured case and has no HR reading; a question
#: typed without diacritics otherwise keeps today's behaviour rather than risking
#: a wrong cut — the safe direction.
_DANGLING_TAIL_WORDS = (
    "khoảng", "khoang", "tầm", "chừng", "hơn", "kém", "gần", "tới", "đến", "từ",
    "quá", "ít",
)

#: Trailing punctuation ignored when matching a word against the class above.
_TAIL_TRIM = ".,;:!?…-–—"


def _trim_to_phrase_boundary(topic: str) -> str:
    """``topic`` with any :data:`_DANGLING_TAIL_WORDS` tail removed, or ``""``.

    Trims WHOLE words off the end, so what is left is still a contiguous quote of
    the employee's own sentence. Returns ``""`` when nothing survives (a "topic"
    made only of approximators), which :func:`with_topic` reads as "no topic" and
    answers with the generic copy — the same fail-safe
    ``kb_clarify.topic_phrase`` takes when it cannot vouch for a phrase.
    """
    words = (topic or "").split()
    while words and words[-1].lower().strip(_TAIL_TRIM) in _DANGLING_TAIL_WORDS:
        words.pop()
    return " ".join(words).strip()


def with_topic(body: str, topic: str) -> str:
    """``body`` re-rendered to NAME the topic the employee asked about (R-3/R-5).

    A body outside :data:`_TOPIC_AWARE`, or an empty ``topic``, is returned
    untouched — byte-identical to the pre-R-5 reply, which is also what happens
    when :func:`services.runtime.ai.kb_clarify.topic_phrase` cannot extract a
    phrase it can vouch for.

    The topic is trimmed to a PHRASE BOUNDARY first
    (:func:`_trim_to_phrase_boundary`, R-3 of ``kb-quality-wave-2``): a quote that
    ends on an approximator ("… ở tỉnh khác khoảng") reads as a broken sentence
    and makes the assistant look like it misread the question — worse than not
    naming the topic at all.

    Deliberately NOT naming the tenant/warehouse ("kho Long Châu chưa có…"): a
    user reads a UNION of warehouses (their own + the FRT parent, spec
    ``kb-frt-parent-tenant``), so naming one subsidiary would be wrong as soon as
    that lands. The topic is the useful half anyway — it tells the employee which
    document is missing.
    """
    found = _TOPIC_AWARE.get(body)
    if found is None:
        return body
    trimmed = _trim_to_phrase_boundary(topic)
    if not trimmed:
        return body
    template, filler = found
    return template.format(about=filler.format(topic=trimmed))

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

#: D-12 (#2817) — the follow-up switched the subject and the cited documents tie the
#: old question's condition to the OLD subject only; dropping it left nothing to ask.
#: Filled ONLY with verbatim spans of the employee's thread (:func:`slot_ask_reply`),
#: so the ask-back says exactly what is unclear instead of "nói lại giúp Tím".
REWRITE_SLOT_ASK_TEMPLATE = (
    "Tím muốn hỏi lại cho chắc 🙈 Anh chị đang hỏi cho «{subject}» trong trường hợp "
    "«{condition}», hay hỏi chung cho «{subject}» ạ? Anh chị nói rõ giúp Tím nhé."
)


def slot_ask_reply(subject: str, condition: str) -> str:
    """:data:`REWRITE_SLOT_ASK_TEMPLATE` filled with the two spans; either span
    missing ⇒ the generic :data:`REWRITE_UNCLEAR_REPLY` (never a half sentence)."""
    subject, condition = " ".join(str(subject or "").split()), " ".join(
        str(condition or "").split())
    if not subject or not condition:
        return REWRITE_UNCLEAR_REPLY
    return REWRITE_SLOT_ASK_TEMPLATE.format(subject=subject, condition=condition)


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


#: T0 ``smalltalk`` MID-THREAD (#2967 B12): "Ok", "được không" after Tím already
#: replied is an acknowledgement, not a hello — re-introducing Tím there reads as
#: if the conversation was forgotten. Short, states NO fact, invites the next ask.
SMALLTALK_ACK_REPLY = "Dạ, Tím đây nè 💜 Anh chị cần tra thêm gì cứ nhắn Tím nha!"


def smalltalk_reply(question: str = "", *, in_thread: bool = False) -> str:
    """The T0 ``smalltalk`` reply for ``question`` — one of FOUR classes.

    Precedence, deterministic and folded-whole-phrase throughout (no model, so a
    replayed transcript and a golden run read identically):

    1. **vent** (:data:`LOW_MOOD_TERMS`) — a low mood outranks a thank-you, so
       "cảm ơn em, nay mệt quá" gets the line that points at a human rather than a
       cheerful "có gì đâu".
    2. **thanks** (:data:`THANKS_TERMS`) — a closing remark is thanked back and
       invited to ask again, NEVER introduced to (see :data:`THANKS_TERMS`).
    3. **ack** (:data:`SMALLTALK_ACK_REPLY`) — ``in_thread`` (Tím already replied
       in this conversation): never the full introduction again (#2967 B12).
    4. **intro** (:data:`SMALLTALK_REPLY`) — the default, and what every greeting
       ("xin chào", "hello", "em là ai") still gets.
    """
    folded = fold(question or "")
    if _LOW_MOOD_RE.search(folded):
        return SMALLTALK_VENTING_REPLY
    if _THANKS_RE.search(folded):
        return SMALLTALK_THANKS_REPLY
    if in_thread:
        return SMALLTALK_ACK_REPLY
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

#: R-14 — appended to a reply whose contact was resolved from the tenant's GENERAL
#: ("Khác") category rather than from the subject's own owner, i.e. basis
#: ``tenant_default`` (:func:`services.runtime.ai.kb_contact.note_for` is the only
#: caller, and it is the BASIS that decides — the words belong here because the voice
#: has one owner).
#:
#: **Why a caveat at all.** The contact line used to be silent about where the address
#: came from, so a general contact and a department's own contact looked identical on
#: screen. That is the half of the old defect the resolver alone cannot fix: resolving
#: honestly to "chung" is only honest if the reply SAYS it is "chung" — otherwise the
#: employee reads the fallback as "this is the team that owns your question" and calls
#: it expecting an answer. Says what it does not know, states no fact, and keeps the
#: contact line that follows meaningful.
#:
#: Not in :data:`FIXED_COPY`: that registry is the set of terminal REPLIES the tone
#: suite walks (each must be a complete reply in Tím's voice). This is a clause joined
#: to the end of one — hence the leading space — and it is tone-checked by
#: ``test_kb_contact_routing.py`` instead.
GENERIC_CONTACT_NOTE = (
    " Phần này Tím chưa thấy gắn đầu mối riêng theo bộ phận, nên Tím đưa anh chị "
    "đầu mối chung của nhà mình nha."
)

#: R-29 — prefix of the line that shows how the follow-up was understood. Lives
#: here so the FE label (``ChatBubble``) and this module say the same thing.
UNDERSTOOD_AS_PREFIX = "Tím hiểu câu hỏi là:"


#: spec kb-chat-run-recap R-3 — the next-action line under a run recap. CODE-owned: the
#: model only picks the action (a closed set, ``run_recap_facts.allowed_actions``). The
#: three linked lines end with ":" and the run page link is appended after them.
#: Not in :data:`FIXED_COPY`: that registry is the set of terminal KB REPLIES, each also
#: re-exported by ``kb_answer_prompt`` (``test_kb_persona``); these are lines appended under
#: a recap, tone-checked by ``test_run_recap.py`` instead (like :data:`GENERIC_CONTACT_NOTE`).
RECAP_ACTION_OPEN_RUN = "Anh chị xem chi tiết ở trang lượt chạy:"
RECAP_ACTION_RETRY_LATER = "Anh chị thử chạy lại sau ít phút giúp em nha, chi tiết ở:"
RECAP_ACTION_CONTACT_OWNER = "Anh chị báo người phụ trách quy trình xem giúp, chi tiết ở:"
#: Names the recheck chip of the run_result message by its own label (one spelling).
RECAP_ACTION_RECHECK = f"Anh chị đăng nhập xong thì bấm «{RECHECK_LABEL}» giúp em nha."
#: #2113 — said in the chat INSTEAD of a run's error when that error is not a sentence
#: written for a person (a class name, a request id, an upstream response…). The raw text
#: stays on the run page and in the logs. A line inside the run message, not a terminal
#: KB reply, so not in :data:`FIXED_COPY` (tone-checked by ``test_chat_run_public_error.py``).
RUN_ERROR_PUBLIC = ("Một bước của quy trình gặp lỗi hệ thống nên em chưa làm tiếp được. "
                    "Anh chị xem chi tiết ở trang lượt chạy giúp em nha.")
#: action id → its line (``none`` has no line).
RECAP_ACTION_COPY = {
    "open_run": RECAP_ACTION_OPEN_RUN,
    "retry_later": RECAP_ACTION_RETRY_LATER,
    "contact_owner": RECAP_ACTION_CONTACT_OWNER,
    "recheck": RECAP_ACTION_RECHECK,
}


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
    "SMALLTALK_ACK_REPLY": SMALLTALK_ACK_REPLY,
    "OUT_OF_SCOPE_REPLY": OUT_OF_SCOPE_REPLY,
    "ACTION_NOT_SUPPORTED_REPLY": ACTION_NOT_SUPPORTED_REPLY,
}

__all__ = [
    "ACTION_NOT_SUPPORTED_REPLY", "ASK_BACK_LIMIT_REPLY", "CLARIFY_ESCAPE_LABEL",
    "CONTACT_PREFIX",
    "FIXED_COPY", "GENERIC_CONTACT_NOTE", "LOW_MOOD_TERMS", "NEEDS_CLARIFY_REPLY",
    "NEEDS_SCOPE_REPLY",
    "OUT_OF_SCOPE_REPLY", "RECAP_ACTION_CONTACT_OWNER", "RECAP_ACTION_COPY",
    "RECAP_ACTION_OPEN_RUN", "RECAP_ACTION_RECHECK", "RECAP_ACTION_RETRY_LATER",
    "REFUSAL_CONFLICT", "REFUSAL_NO_EVIDENCE",
    "REFUSAL_VERIFY_FAILED", "REWRITE_SLOT_ASK_TEMPLATE", "REWRITE_UNCLEAR_REPLY",
    "RUN_ERROR_PUBLIC", "SMALLTALK_ACK_REPLY", "SMALLTALK_REPLY",
    "SMALLTALK_THANKS_REPLY", "SMALLTALK_VENTING_REPLY", "THANKS_TERMS",
    "UNDERSTOOD_AS_PREFIX", "slot_ask_reply", "smalltalk_reply", "with_topic",
]


