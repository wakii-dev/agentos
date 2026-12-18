"""Persona "Tím" — the ONE source of truth for the assistant's voice (R-32, T-25).

Why a module and not prose scattered across the cascade: the voice shows up in
three different places (the T2 composer system prompt, every fixed reply, the
wrapper around a verbatim T1 FAQ answer) and a persona that drifts between them
reads like three different bots. Everything voice-related therefore lives here —
with two internal splits for the 500-LOC guardrail, :mod:`kb_persona_guard`
(guard refusals) and :mod:`kb_persona_copy` (fixed terminal copy), both
re-exported below so ``kb_persona.*`` stays the one import surface;
:mod:`kb_answer_prompt` re-exports the copy so existing imports keep working.

**The voice may never change a fact.** That is the whole reason the persona is
safe to add on top of a grounded cascade (ADR-0050): the deterministic verifier
(:mod:`kb_answer_verify`) still has to prove every number and date against the
cited passage, the ``NO_ANSWER`` contract token is still emitted bare, and a T1
FAQ answer is still served with its facts untouched — the persona adds an opener
and a closer AROUND it and normalises ONLY how it addresses the reader (R-9,
:mod:`kb_address`, which supersedes R-32 for the address words alone and proves
its own rewrite touched nothing else).

**The frame is a property of the CONVERSATION, not of one turn** (:func:`_frame`,
G1 2026-10-12): an opener appears only on a thread's first answered reply, a
closer only now and then, and never a line this thread already used. Which is
why every frame function takes the conversation's prior replies.

Harness-first framing: this is a **Context** component increment (how the model
is grounded and framed), and the guarantee that the voice did not corrupt the
content comes from **Validation** — the unchanged verifier plus the deterministic
tone lint in :mod:`kb_tone`. Reliability is never "we asked the model nicely".
"""
from __future__ import annotations

import re

import hashlib
from collections.abc import Sequence

from .kb_scope import fold

# Guard-refusal copy (R-8/R-9, T-8) lives in a sibling module to keep this file
# under the 500-LOC guardrail; re-exported here so callers import persona.* from
# one place. kb_persona_guard imports nothing from this module ⇒ no cycle.
from .kb_persona_guard import (
    DEFAULT_CONTACT,
    GUARD_BUSY_REPLY,
    GUARD_REFUSALS,
    OUTPUT_BLOCKED_REPLY,
    SELF_HARM_REPLIES,
    all_guard_copy,
    output_blocked_reply,
    refusal_for,
)

# Fixed TERMINAL copy (refusals, ask-backs, the three T0 smalltalk classes,
# out-of-scope, the Phase-2 action reply) lives in a second sibling module for the
# same 500-LOC reason; re-exported here so ``kb_persona.*`` stays the ONE import
# surface. kb_persona_copy imports nothing from this module ⇒ no cycle.
from .kb_persona_copy import (
    ACTION_NOT_SUPPORTED_REPLY,
    ASK_BACK_LIMIT_REPLY,
    CLARIFY_ESCAPE_LABEL,
    CONTACT_PREFIX,
    FIXED_COPY,
    GENERIC_CONTACT_NOTE,
    LOW_MOOD_TERMS,
    NEEDS_CLARIFY_REPLY,
    NEEDS_SCOPE_REPLY,
    OUT_OF_SCOPE_REPLY,
    RECAP_ACTION_CONTACT_OWNER,
    RECAP_ACTION_COPY,
    RECAP_ACTION_OPEN_RUN,
    RECAP_ACTION_RECHECK,
    RECAP_ACTION_RETRY_LATER,
    REFUSAL_CONFLICT,
    REFUSAL_NO_EVIDENCE,
    REFUSAL_VERIFY_FAILED,
    REWRITE_SLOT_ASK_TEMPLATE,
    REWRITE_UNCLEAR_REPLY,
    RUN_ERROR_PUBLIC,
    SMALLTALK_ACK_REPLY,
    SMALLTALK_REPLY,
    SMALLTALK_THANKS_REPLY,
    SMALLTALK_VENTING_REPLY,
    THANKS_TERMS,
    UNDERSTOOD_AS_PREFIX,
    slot_ask_reply,
    smalltalk_reply,
    with_topic,
)

#: How the assistant is named everywhere — UI label, prompt, copy.
PERSONA_NAME = "Tím"

#: Allowed self-references (OQ-1, B 2026-10-10). "Tím" is primary; "em" is the
#: cute variant that pairs with addressing the reader as "anh chị". ("mình" still
#: appears collectively — "nhà mình", "bên mình" — but is no longer a first-person
#: self-reference.)
SELF_REFS = ("Tím", "em")

#: How the employee is addressed (OQ-1). "anh chị" — warm and familiar. NEVER
#: "bạn" (the old address, now banned by the tone lint) and never "quý khách"
#: (they are a colleague, not a customer).
ADDRESS = "anh chị"

#: The only emoji the persona may use — a tiny, reviewable set. A bounded list is
#: what makes "light emoji" checkable by :func:`services.runtime.ai.kb_tone.lint`
#: instead of a matter of taste.
ALLOWED_EMOJI = ("😊", "🙌", "💜", "✨", "🥲", "🙈")

#: Topics where a flat answer reads cold. Folded (diacritic-free) so the match
#: survives however the employee typed it. Used by :func:`is_sensitive` to pick an
#: empathetic opener — the FACTS are identical either way, only the framing warms.
#:
#: **Membership rule (G2, B 2026-10-12): a GENUINELY HEAVY life event only.** A
#: term belongs here when the person asking is plausibly going through something
#: hard right now — illness, hospital, an accident, a death in the family,
#: discipline, losing a job. A question that merely *sounds* weighty but is in
#: fact a PROCEDURE does NOT belong: "nghỉ việc", "thôi việc", "chấm dứt hợp
#: đồng" are planned paperwork, and "thai sản" / "sinh con" / "nghỉ sinh" are
#: HAPPY news — condoling someone on their maternity leave ("Tím hiểu là việc
#: này quan trọng với anh chị…") was the single worst line in the 2026-10-12
#: transcript, so those six terms were removed. When in doubt, leave it out: a
#: missing acknowledgement is invisible, a misplaced one is embarrassing.
SENSITIVE_TERMS = (
    "om dau", "bi benh", "nghi om", "nam vien", "benh vien", "tai nan",
    "dam tang", "tang le", "nghi tang", "tu vong", "qua doi", "hieu hy",
    "ly hon", "ky luat", "sa thai", "mat viec", "giam bien che", "bi phat",
)
#: Whole-phrase match, on the QUESTION only: the answer body of almost every
#: BHYT/FPT Care FAQ says "khám chữa bệnh", and "tang" alone is also "tăng lương" —
#: substring matching on both made routine questions get a condolence opener.
_SENSITIVE_RE = re.compile(
    r"(?<![a-z])(?:" + "|".join(re.escape(t) for t in SENSITIVE_TERMS) + r")(?![a-z])")


def is_sensitive(text: str) -> bool:
    """True when ``text`` touches a :data:`SENSITIVE_TERMS` topic.

    Deterministic (folded substring match) — never "ask the model if this is
    sensitive", which would make the tone of an answer non-reproducible.
    """
    return bool(_SENSITIVE_RE.search(fold(text or "")))


# ── T2 composer voice guide ──────────────────────────────────────────────────

#: Injected at the END of the composer system prompt, so the ABSOLUTE RULES above
#: it (citation markers, the no-answer token, passages-are-data, verbatim figures)
#: are stated first and are explicitly declared to outrank the voice. ``{token}``
#: is the no-answer contract token, substituted by :func:`voice_guide` — the token
#: itself stays owned by :mod:`kb_answer_prompt`.
VOICE_GUIDE = (
    "\nVOICE — you are \"Tím\", the in-house policy buddy of FPT Retail staff:\n"
    "- Call yourself \"Tím\" or \"em\"; address the reader as \"anh chị\". NEVER "
    "\"tôi\", \"bạn\", \"quý khách\" or \"quý anh/chị\".\n"
    "- Sound cute, cheerful and warm — a helpful colleague texting back, not a "
    "circular. Short sentences, everyday words, no legalese.\n"
    "- NEVER open with officialese: \"Theo quy định hiện hành\", \"Kính gửi\", "
    "\"Quý anh/chị\", \"Xin thông báo\", \"Căn cứ vào\".\n"
    "- Emoji: 0-2 per reply and ONLY from this set: "
    f"{' '.join(ALLOWED_EMOJI)}. Never inside a number or a date.\n"
    "- Do NOT write any greeting, opening, empathy or closing line: the system "
    "adds Tím's opener and closer itself. Write ONLY the answer sentences, and "
    "EVERY sentence must end with its [c:<id>] marker.\n"
    "- The voice NEVER changes the content: numbers, dates, amounts, durations "
    "and conditions stay EXACTLY as the passage writes them. Never round, "
    "average, soften or \"simplify\" a condition, and never add a fact the "
    "passages do not state.\n"
    "- No rude slang, no sarcasm, no teasing.\n"
    "- The rules above this VOICE block always win. When the passages do not "
    "answer the question, reply with EXACTLY {token} — no greeting, no emoji, no "
    "extra word.\n"
)


def voice_guide(no_answer_token: str) -> str:
    """:data:`VOICE_GUIDE` with the no-answer contract token substituted."""
    return VOICE_GUIDE.replace("{token}", no_answer_token)


# ── wrapper around a T1 FAQ answer ───────────────────────────────────────────
# R-32: "persona chỉ bọc ngoài" — the FACTS of the curated answer are never
# touched, and it stays a contiguous substring of the reply (test_kb_persona.py
# asserts both). R-9 (B 2026-10-18) carves out ONE exception, the reader-address
# words: :mod:`kb_address` rewrites "bạn"/"anh/chị" → :data:`ADDRESS` before the
# frame goes on, under a checked invariant that nothing else moved.

#: Neutral openers for an everyday question.
FAQ_OPENERS = (
    "Cái này Tím có sẵn trong văn bản nha:",
    "Tím tra được rồi nè:",
    "Câu này Tím trả lời liền được:",
    "Tím thấy văn bản ghi rõ luôn:",
    "Văn bản của nhà mình ghi thế này nha:",
    "Tím vừa tra xong, anh chị xem nha:",
)

#: Openers for a :func:`is_sensitive` topic — acknowledge first, then the facts.
#: Deliberately short on assumptions: Tím never guesses WHAT happened, because the
#: only thing the harness actually knows is that the question touches a heavy
#: topic. (The old "Tím hiểu là việc này quan trọng với anh chị." was dropped —
#: it is the hollow line the 2026-10-12 transcript caught on a routine
#: resignation-procedure question.)
FAQ_SENSITIVE_OPENERS = (
    "Tím biết chuyện này không dễ, để Tím tra kỹ giúp anh chị nha:",
    "Anh chị giữ sức nhé. Phần quy định thì Tím tra được đây:",
    "Tím mong anh chị vững vàng. Phần chế độ thì Tím tra giúp đây:",
)

#: One-line closers. The empty one is there on purpose: a reply that sometimes
#: just stops reads more natural than a bot that always signs off.
FAQ_CLOSERS = (
    "Còn gì chưa rõ anh chị hỏi Tím tiếp nha 💜",
    "Anh chị cần Tím tra thêm mục nào không?",
    "Có gì thắc mắc anh chị nói Tím biết nhé 😊",
    "Anh chị cứ nhắn Tím khi cần nha ✨",
    "",
)

#: How sparse a closer is AFTER the first answer of a thread: roughly one in
#: ``CLOSER_EVERY``, decided deterministically from the turn id. A colleague does
#: not end every message with "còn gì cứ hỏi nhé"; they say it once and then just
#: answer.
CLOSER_EVERY = 4


def _pick(options: tuple[str, ...], key: str, salt: str) -> str:
    """Deterministically choose one of ``options`` from ``key``.

    ``hashlib`` (not :func:`hash`, which is salted per process) so the SAME turn
    id always produces the SAME wording — a reopened transcript and a golden-set
    replay must not drift. ``salt`` separates the opener draw from the closer draw
    so they do not move in lock-step.
    """
    if not options:
        return ""
    digest = hashlib.sha256(f"{salt}:{key}".encode("utf-8")).digest()
    return options[digest[0] % len(options)]


def frames_used(prior_replies: Sequence[str] | None) -> frozenset[str]:
    """Frame lines (openers/closers) ALREADY shown earlier in this conversation.

    Matched the same way the verifier matches them: a whole, stripped line that is
    exactly one of :data:`PERSONA_FRAME_LINES`, and — R-10 — only in the FIRST or
    LAST block of the reply, the two positions :func:`faq_reply` can put one in
    (:func:`kb_display.frame_lines_in`). Scanning the whole reply let a curated
    line quoted INSIDE a body count as "this thread already greeted", after which
    no later answer in the thread could ever open.

    That keeps this a closed-set lookup instead of fuzzy "does it look like an
    opener", and it means a refusal, an ask-back or a smalltalk reply (none of
    which carry a frame) correctly counts as "no answered reply yet" — the first
    REAL answer of a thread still gets its greeting even if two refusals came
    first.
    """
    # Lazy: kb_display imports this module for PERSONA_FRAME_LINES + faq_reply, so
    # the position rule it owns is reached the same cycle-breaking way kb_address
    # is below (a sys.modules hit after the first call).
    from . import kb_display

    seen: set[str] = set()
    for reply in prior_replies or ():
        seen |= kb_display.frame_lines_in(str(reply or ""))
    return frozenset(seen)


def _closer_due(turn_id: str) -> bool:
    """Is a closer due on a LATER answer of this thread? (~1 in :data:`CLOSER_EVERY`)"""
    digest = hashlib.sha256(f"faq-closer-gate:{turn_id or ''}".encode("utf-8")).digest()
    return digest[0] % max(1, CLOSER_EVERY) == 0


def _pick_unused(
    options: tuple[str, ...], key: str, salt: str, used: frozenset[str],
) -> str:
    """:func:`_pick`, but never a line this conversation has already shown.

    The empty closer is always a candidate ("" is not a line anyone can notice
    twice). Nothing left ⇒ ``""``: saying nothing is better than repeating
    yourself, which is exactly the complaint this policy exists to fix.
    """
    candidates = tuple(
        option for option in options
        if not option.strip() or option.strip() not in used
    )
    return _pick(candidates, key, salt)


def _frame(
    turn_id: str, *, sensitive: bool, prior_replies: Sequence[str] | None,
) -> tuple[str, str]:
    """``(opener, closer)`` for this answer — the ONE frame policy (G1).

    Why a policy and not "always an opener": until 2026-10-12 every single answer
    opened with one of four fixed lines, so a 15-turn thread read like a form
    letter and two consecutive answers could open identically. The fix is
    structural, not cosmetic — the frame is a function of the CONVERSATION, not of
    the turn alone:

    * **opener** — only on the first ANSWERED reply of the thread (no frame line
      appears in ``prior_replies`` yet). Later answers open with the content
      itself. The empathetic pool is used for that one opener when the question
      touches a heavy topic (:func:`is_sensitive`), which is also what bounds
      empathy to once per conversation.
    * **closer** — the first answer may carry one (the pool has an empty member,
      so a quarter of first answers just stop); after that only about one answer
      in :data:`CLOSER_EVERY`, and never a line already used in this thread, so a
      closer can never repeat and can never land back-to-back.

    Still deterministic in ``turn_id`` + history: a replayed transcript and a
    golden run produce the same frame, which is what keeps the golden set a
    reproducible measurement rather than a mood ring.
    """
    used = frames_used(prior_replies)
    if not used:  # first answered reply of this conversation
        pool = FAQ_SENSITIVE_OPENERS if sensitive else FAQ_OPENERS
        return _pick(pool, turn_id or "", "faq-opener"), \
            _pick(FAQ_CLOSERS, turn_id or "", "faq-closer")
    if not _closer_due(turn_id or ""):
        return "", ""
    return "", _pick_unused(FAQ_CLOSERS, turn_id or "", "faq-closer", used)


def frame_for(
    turn_id: str, *, question: str = "", prior_replies: Sequence[str] | None = (),
) -> tuple[str, str]:
    """``(opener, closer)`` for the answer of ``turn_id`` — see :func:`_frame`.

    ``prior_replies`` are the assistant messages ALREADY shown in this
    conversation (oldest → newest); the default — an empty history — is the
    first-answer behaviour, which is what keeps every existing caller correct.
    """
    return _frame(turn_id, sensitive=is_sensitive(question),
                  prior_replies=prior_replies)


def faq_opener(
    turn_id: str, *, sensitive: bool = False,
    prior_replies: Sequence[str] | None = (),
) -> str:
    """The opener line for this answer — ``""`` once the thread has one (G1)."""
    return _frame(turn_id, sensitive=sensitive, prior_replies=prior_replies)[0]


def faq_closer(turn_id: str, *, prior_replies: Sequence[str] | None = ()) -> str:
    """The closer line for this answer — sparse, and never a repeat (G1)."""
    return _frame(turn_id, sensitive=False, prior_replies=prior_replies)[1]


def wrap_reply(
    answer: str, *, turn_id: str, question: str = "",
    prior_replies: Sequence[str] | None = (),
) -> str:
    """Tím's deterministic opener/closer around a grounded body (T1 FAQ AND T2).

    The composer is told NOT to write frame lines (VOICE_GUIDE), so the only
    uncited lines a reply can carry are these curated ones — which is what lets
    the per-sentence citation rule (R-6) stay a closed list."""
    return faq_reply(answer, turn_id=turn_id, question=question,
                     prior_replies=prior_replies)


def faq_reply(
    answer: str, *, turn_id: str, question: str = "",
    prior_replies: Sequence[str] | None = (),
) -> str:
    """Wrap a grounded body in Tím's voice, normalising ONLY how it addresses the
    reader (R-9, which supersedes R-32 for the address words alone).

    R-32 kept a published FAQ answer byte-for-byte; B overruled that on
    2026-10-18 for **the reader-address words and nothing else**, because R-2
    started serving curated FAQ bodies at T1 and those bodies say "bạn" /
    "Anh/Chị" — Tím's opener and closer around a body in somebody else's voice
    (the dialog gate read ``body_voice_hard`` 12/24). So the body passes through
    :func:`kb_address.normalize_address` first: "Bạn cần…" → "Anh chị cần…",
    while every figure, date, URL and condition stays exactly as reviewed — that
    pass checks its own rewrite and returns the ORIGINAL if it cannot prove it
    touched nothing else, so the voice can never cost a fact.

    Everything else is unchanged: the (normalised) answer keeps its characters
    and stays CONTIGUOUS — only an opener before it and (sometimes) a closer
    after it are added, both separated by a blank line. Which of them appear is
    decided by :func:`frame_for` from this conversation's ``prior_replies``; on
    most turns the answer simply starts with the content. An empty answer is
    returned untouched — the caller refuses to serve it anyway, and inventing a
    persona wrapper around nothing would look like an answer.
    """
    body = (answer or "").strip()
    if not body:
        return answer or ""
    # Lazy: kb_address imports kb_tone, which imports THIS module — the one
    # cycle-breaking import in the persona package (same pattern as the cascade's
    # lazy stage imports). Cheap: a sys.modules hit after the first call.
    from . import kb_address

    body = kb_address.normalized(body)
    opener, closer = frame_for(
        turn_id, question=question, prior_replies=prior_replies)
    return "\n\n".join(part for part in (opener, body, closer) if part)


#: Closed set of persona FRAME lines (openers + closers). These are the ONLY
#: R-10 (spec ``kb-learning-loop``) — the line CODE appends to a PARTIAL answer: the
#: passages answered part of the question, and this says plainly which part they do
#: not cover. ``{about}`` is the missing part, in the asker's own words, already
#: checked fact-free by :mod:`kb_answer_partial`; the generic form is used whenever
#: that check fails, so no unchecked model word is ever shown here.
_PARTIAL_GAP_TMPL = (
    "Riêng phần {about} thì văn bản Tím tra được chưa nhắc tới. Anh chị hỏi thêm "
    "đầu mối giúp Tím nha."
)
PARTIAL_GAP_REPLY = _PARTIAL_GAP_TMPL.format(about="còn lại của câu hỏi")
#: #2835 — the ``about`` of the gap line when a question asks for a calculation and
#: no total could be computed AND proven (``kb_answer_calc``): the regulation is
#: quoted, the computed figure is what is missing — never a silent "answered".
CALC_GAP_ABOUT = "kết quả tính cụ thể"


def partial_gap_line(about: str = "") -> str:
    """The partial-answer gap line, naming ``about`` when one is given."""
    about = " ".join((about or "").split())
    return _PARTIAL_GAP_TMPL.format(about=about) if about else PARTIAL_GAP_REPLY


#: lines the output verifier (:mod:`kb_answer_verify`, T-5 / R-6) exempts from the
#: "every content sentence must carry a [c:id] marker" rule, because they state no
#: fact — they only open or close the reply. Normalised (stripped) for exact-line
#: matching; the empty closer is excluded. A model that invents its OWN opener is
#: NOT exempt — only these curated lines are, which is what keeps the carve-out a
#: closed list rather than "any sentence without a number".
PERSONA_FRAME_LINES = frozenset(
    line.strip()
    for line in (*FAQ_OPENERS, *FAQ_SENSITIVE_OPENERS, *FAQ_CLOSERS)
    if line.strip()
)



__all__ = [
    "ACTION_NOT_SUPPORTED_REPLY", "ADDRESS", "ALLOWED_EMOJI",
    "ASK_BACK_LIMIT_REPLY", "CALC_GAP_ABOUT", "CLARIFY_ESCAPE_LABEL", "CLOSER_EVERY",
    "CONTACT_PREFIX", "DEFAULT_CONTACT",
    "FAQ_CLOSERS", "FAQ_OPENERS", "FAQ_SENSITIVE_OPENERS", "FIXED_COPY",
    "GENERIC_CONTACT_NOTE",
    "GUARD_BUSY_REPLY", "GUARD_REFUSALS", "LOW_MOOD_TERMS",
    "NEEDS_CLARIFY_REPLY", "NEEDS_SCOPE_REPLY", "OUTPUT_BLOCKED_REPLY",
    "OUT_OF_SCOPE_REPLY", "PARTIAL_GAP_REPLY", "PERSONA_FRAME_LINES", "PERSONA_NAME",
    "RECAP_ACTION_CONTACT_OWNER", "RECAP_ACTION_COPY", "RECAP_ACTION_OPEN_RUN",
    "RECAP_ACTION_RECHECK", "RECAP_ACTION_RETRY_LATER",
    "REFUSAL_CONFLICT", "REFUSAL_NO_EVIDENCE", "REFUSAL_VERIFY_FAILED",
    "REWRITE_SLOT_ASK_TEMPLATE", "REWRITE_UNCLEAR_REPLY", "RUN_ERROR_PUBLIC",
    "SELF_HARM_REPLIES",
    "SELF_REFS", "SENSITIVE_TERMS", "SMALLTALK_ACK_REPLY", "SMALLTALK_REPLY", "SMALLTALK_THANKS_REPLY",
    "SMALLTALK_VENTING_REPLY", "THANKS_TERMS", "UNDERSTOOD_AS_PREFIX",
    "VOICE_GUIDE", "all_guard_copy", "faq_closer", "faq_opener", "faq_reply",
    "frame_for", "frames_used",
    "is_sensitive", "output_blocked_reply", "partial_gap_line", "refusal_for",
    "slot_ask_reply", "smalltalk_reply",
    "voice_guide", "with_topic", "wrap_reply",
]
