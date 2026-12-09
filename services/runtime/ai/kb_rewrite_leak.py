"""#2876 (class #2846 "lẫn câu trả lời") — a follow-up rewrite WRITTEN BY THE ANSWER.
Harness · Validation, decided by the thread's own text, never by a word list.

Reproduced on ci-agentos (golden ``mt_followup_dossier_02``, run ``multiturn-final-c``):

    t1 "thủ tục hồ sơ gồm những gì?"   → answered "Anh chị xem thông tin về hồ sơ tại
                                         văn bản GMT-HS-01."
    t2 "hạn nộp là khi nào?"           → rewrite "Hạn nộp hồ sơ theo văn bản GMT-HS-01
                                         là khi nào?"  ⇒ abstained

The rewrite took its referent from the ASSISTANT's reply instead of from the thread's
question (whose subject was "nhân viên nam … vợ sinh con"), and ``validate_rewrite``
returned ``()``: its number rule reads ``question + history`` — the assistant's rows
included — so a code or a figure the ANSWER said counts as "already in the text".

A follow-up's referent is what the EMPLOYEE asked about; the answer is evidence, not
the question. So the rule compares the candidate with what the employee TYPED in the
thread (their rows, the current question, the settled question as typed) against what
only the assistant said. Never when the follow-up POINTS at the answer ("trường hợp đó",
"cái này", "mức đó" — :func:`points_back`): then the answer IS the referent, and naming
it is what the referent rule requires (:func:`kb_rewrite_slots.referent_unresolved`).
Otherwise it fires when the candidate is the answer's:

1. **a number only the assistant said** — a figure, a date or a document code no
   employee row holds, that an assistant row does (one the thread never held at all is
   :data:`kb_rewrite.REASON_NEW_NUMBER`'s, not this rule's);
2. **more than half of its TERMS only the assistant said** (:data:`ANSWER_SHARE_MAX`,
   :func:`_terms`) — the answer's sentence pasted into the question ("… như sau là gì?",
   the answer's conditions). Counted per term, not per syllable: "nhân viên" is one
   term. That is also what separates a leak from an elliptical follow-up resolved
   correctly: "mấy giờ mở cửa?" after "liên hệ phòng Hành chính" → "Phòng Hành chính mấy
   giờ mở cửa?" adds ONE answer term (the referent) to the employee's own ("giờ mở
   cửa"), half, not more — a leak brings more of the answer than the employee's words.

Degrade: the candidate is DISCARDED and the question is searched as typed, anchored to
the thread's documents (R-4) — never an ask-back (#2846: asking was measured wrong on
correct rewrites). Measured on the real rewritten turns of ci (spec
``kb-faq-generation-coverage``, Autonomous Decisions #2876).
"""
from __future__ import annotations

import unicodedata
from typing import Any, Sequence

#: ``validate_rewrite`` reason: the candidate's referent comes from the ANSWER.
REASON_ANSWER_LEAK = "rewrite_answer_leak"
#: Share of the candidate's terms only the assistant said above which the question is
#: the answer's, not the employee's. Strictly MORE than half: a correct rewrite that
#: names the answer's referent next to the employee's own words stays at or under it
#: (measured — spec, Autonomous Decisions #2876).
ANSWER_SHARE_MAX = 0.5


def points_back(question: str) -> bool:
    """``True`` ⇒ the follow-up points at something already said ("mức đó", "cái này"):
    a demonstrative typed WITH its marks (:data:`kb_anaphora.DEMONSTRATIVES`; folded,
    "do"/"nay" are ordinary words) or a fixed deictic phrase (:data:`kb_anaphora.DEICTIC`)."""
    from .kb_anaphora import DEICTIC, DEMONSTRATIVES
    from .kb_scope import fold

    typed = unicodedata.normalize("NFC", question or "").casefold()
    marked = {w.strip("?.,!:;()\"'") for w in typed.split()}
    return bool(marked & set(DEMONSTRATIVES)) or bool(DEICTIC.search(fold(question or "")))


def _terms(candidate: str, employee: set[str], answered: set[str]) -> list[str]:
    """Provenance of each TERM of ``candidate``: ``"employee"``, ``"answer"`` (said only
    by the assistant) or ``"new"``. A term = a run of adjacent words of one provenance
    between question-template words — the KB's one splitter and stop vocabulary
    (:func:`kb_clarify_terms.words`, :data:`kb_clarify_terms.TOPIC_STOP`, as
    :func:`kb_rewrite_slots.stale_subject` reads them); bare numbers are rule 1's."""
    from .kb_clarify_terms import TOPIC_STOP, words

    out: list[str] = []
    current = ""
    for word in words(candidate):
        if word in TOPIC_STOP or word.isdigit():
            current = ""
            continue
        source = "employee" if word in employee else "answer" if word in answered else "new"
        if source != current:
            out.append(source)
            current = source
    return out


def answer_leak(
    candidate: str, *, question: str, history: Sequence[dict[str, Any]], state: Any = None,
) -> bool:
    """``True`` ⇒ ``candidate`` takes its referent from an ASSISTANT row (rules 1–2 of
    the module docstring) — PURE. ``history`` = the model-view rows the rewrite saw;
    ``state`` (:class:`kb_conversation_state.ConversationState`, redacted like the
    candidate) adds the settled question AS TYPED to what the employee said — never its
    stored rewrite, which is itself a model hypothesis (it may carry an earlier leak, the
    same reading as :func:`kb_rewrite_slots.stale_subject`). No assistant row ⇒ ``False``."""
    from .kb_clarify_terms import words
    from .kb_rewrite_standalone import numbers_in

    rows = [(str(r.get("role")) == "user", str(r.get("content") or "")) for r in history or ()]
    said = [question, *(text for user, text in rows if user),
            str(getattr(state, "asked_question", "") or "")]
    answered = "\n".join(text for user, text in rows if not user)
    if not candidate or not answered.strip() or points_back(question):
        return False
    employee = "\n".join(said)
    if (numbers_in(candidate) - numbers_in(employee)) & numbers_in(answered):
        return True
    terms = _terms(candidate, set(words(employee)), set(words(answered)))
    return bool(terms) and terms.count("answer") / len(terms) > ANSWER_SHARE_MAX


__all__ = ["ANSWER_SHARE_MAX", "REASON_ANSWER_LEAK", "answer_leak", "points_back"]
