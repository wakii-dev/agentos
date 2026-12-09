"""#2967 B08/B09 — a short follow-up is ALWAYS resolved against the thread, and a
resolved question may not bend the employee's own words (Harness · Context + Validation).

Measured on tenant data (2026-12-09), the same follow-up was resolved on one ask and
searched as typed on the next, then refused with its fragment quoted back
("chưa thấy chỗ nào nói rõ về nộp"). Three exits of :func:`kb_rewrite.rewrite_question`
leave an elliptic turn unresolved, and none of them is wrong on its own terms:

==========================  ==============================  ===========================
turn (after …)              rewrite outcome                 why
==========================  ==============================  ===========================
"nộp trong bao lâu"         ``unchanged``                   the model echoed the turn
"trùng ngày nghỉ thì sao"   ``leak_rejected``               referent taken from answer
"ủa sao không có",          ``gated``                       thread not settled (the
"lại xem"                                                   previous turn abstained)
==========================  ==============================  ===========================

So the fix is not a better prompt: :func:`settle` is a DETERMINISTIC last step. An
:func:`elliptic` turn (anaphoric frame, or at most :data:`MAX_ELLIPTIC_TERMS` topic
word of its own) that reached none of the model's accepted resolutions is resolved by
:func:`carry` — the newest non-elliptic earlier question's topic phrase + the turn's
own words (or that whole question again when the turn names no topic at all: "lại
xem" is a retry). Built only from the employee's own text, so it cannot invent a
number or leak the answer; retrieval still also searches the words as typed
(:mod:`kb_formulations`), so a wrong carry costs recall nothing.

B09 is the mirror image: an ACCEPTED model rewrite is checked by :func:`check` — it
must keep every topic word of the turn, and it may not carry the previous turn's
interrogative ("bao lâu") onto a turn that has its own question focus or already
restates the previous subject ("thử việc bao lâu" → "lương thử việc" must not become
"lương thử việc bao lâu"). A failed check falls back to :func:`carry` for an elliptic
turn and to the question as typed otherwise.

Runs only on the live path (``kb_answer_stages.rewrite_phase``, not mock mode), after
the model, cache and gate have spoken; the ask-back outcomes (``invalid``/``unsure``)
are governance decisions and are never overridden.
"""
from __future__ import annotations

import unicodedata
from typing import Any, Sequence

from prometheus_client import Counter

from . import kb_anaphora as anaphora
from . import kb_rewrite as rw
from . import kb_scope as scope_mod
from .kb_clarify_terms import (
    TOPIC_STOP, TOPIC_STOP_WORDS, TRIM, topic_phrase, topic_terms, words,
)

#: Conversation-meta words — a retry or a complaint about the last answer ("lại
#: xem", "tìm lại", "ủa", "coi", "nữa"). They are not a topic, so a turn made only of
#: them re-asks the earlier question and is never quoted back as one. Domain-safe on
#: purpose: "thử" (thử việc), "đi" (đi công tác), "kiểm" (kiểm kê) are NOT here.
META_WORDS: tuple[str, ...] = ("lại", "xem", "tìm", "ủa", "coi", "check", "nữa")
_META = frozenset(scope_mod.fold(w) for w in META_WORDS)

#: A turn with at most this many CONTENT syllables cannot name a subject ("nộp trong
#: bao lâu" → nộp): Vietnamese subjects are multi-syllable. Counted on the words AS
#: TYPED (marks decide, :func:`content_syllables`), because folding merges "dược"
#: (pharmacist) onto the stop word "được" and drops every 2-letter syllable ("sĩ").
MAX_ELLIPTIC_TERMS = 1
_STOP_MARKED = frozenset(TOPIC_STOP_WORDS)
_META_MARKED = frozenset(META_WORDS)

#: Question-focus words, AS TYPED (marked) plus their unmarked spellings where the
#: unmarked form is not also a common content word ("may" = máy, "sao" kept as is).
INTERROGATIVES = frozenset({
    "bao", "nhiêu", "nhieu", "lâu", "lau", "mấy", "gì", "gi", "nào", "nao", "sao",
    "đâu", "dau",
})

#: ``Rewrite.detail`` markers.
DETAIL_CARRY = "carry"
REASON_TOPIC_DROPPED = "rewrite_dropped_topic"
REASON_PREDICATE_CARRIED = "rewrite_carried_predicate"

#: Outcomes that leave an elliptic turn unresolved and may be settled by :func:`carry`.
#: ``error`` is NOT here: a provider outage keeps its documented contract — the raw
#: question, exactly the pre-R-29 behaviour (``kb_rewrite`` degradation ladder).
_UNRESOLVED = frozenset({
    rw.OUTCOME_UNCHANGED, rw.OUTCOME_GATED, rw.OUTCOME_SWAP_REJECTED,
    rw.OUTCOME_STALE_REJECTED, rw.OUTCOME_LEAK_REJECTED,
})

CARRY_TOTAL = Counter(
    "agentos_kb_rewrite_carry_total",
    "Deterministic follow-up settlement (#2967), by event",
    ["event"],  # carried | reask | check_failed | kept_typed
)


def own_terms(question: str) -> frozenset[str]:
    """The turn's topic words minus its anaphoric frame ("còn … thì sao") and
    :data:`META_WORDS` (folded)."""
    return frozenset(t for t in topic_terms(anaphora.own_subject(question))
                     if t not in _META)


def _skip(word: str, marked: frozenset[str], folded: frozenset[str]) -> bool:
    """Is the typed ``word`` in a list? Marked words compare marked, unmarked folded
    (the policy of ``kb_clarify_terms._is_stop_word``, #2818)."""
    flat = scope_mod.fold(word)
    return word in marked if flat != word else flat in folded


def content_syllables(question: str) -> list[str]:
    """The turn's syllables that are neither question glue nor conversation meta."""
    return [w for w in _typed_tokens(question)
            if not w.isdigit() and not _skip(w, _STOP_MARKED, TOPIC_STOP)
            and not _skip(w, _META_MARKED, _META)]


def elliptic(question: str) -> bool:
    """``True`` ⇒ the turn cannot be searched without the thread (structural)."""
    return (anaphora.has_frame(question)
            or len(content_syllables(question)) <= MAX_ELLIPTIC_TERMS)


def _typed_tokens(text: str) -> list[str]:
    return [w.strip(TRIM) for w in
            unicodedata.normalize("NFC", text or "").lower().split() if w.strip(TRIM)]


def _interrogatives(text: str) -> set[str]:
    return {w for w in _typed_tokens(text) if w in INTERROGATIVES}


def own_focus(question: str) -> bool:
    """The turn asks its OWN question: an interrogative that is not a trailing ellipsis
    ("… thì sao?" asks the thread's question, "nộp trong bao lâu" asks its own)."""
    folded = scope_mod.fold(question or "")
    return not anaphora.TRAIL.search(folded) and bool(_interrogatives(question))


def subject_question(history: Sequence[dict[str, Any]]) -> str:
    """The newest earlier question that names a subject (not itself elliptic), or ``""``."""
    for prior in reversed(anaphora.prior_user_questions(history)):
        if prior.strip() and not elliptic(prior):
            return prior.strip()
    return ""


def carry(question: str, prior: str) -> str:
    """Deterministic resolution of ``question`` against ``prior`` (``""`` = nothing to do)."""
    if not prior:
        return ""
    if not content_syllables(question):
        return prior  # a retry / complaint ("lại xem") re-asks the earlier question
    prior_terms = own_terms(prior)
    if prior_terms and prior_terms <= set(words(question)):
        return ""  # the turn already restates the earlier subject
    head = topic_phrase(prior) or prior.rstrip(" ?.!")
    tail = question.strip()
    if tail[:1].isupper() and tail[1:2].islower():
        tail = tail[0].lower() + tail[1:]  # mid-sentence now; acronyms keep their case
    return f"{head} {tail}"


def check(candidate: str, *, question: str, prior: str) -> tuple[str, ...]:
    """Reasons an accepted rewrite bends the employee's words (B09); ``()`` = keep."""
    reasons: list[str] = []
    # Only a turn that names its OWN subject (not elliptic): on a framed/elliptic turn a
    # dropped word is mostly frame noise ("mức", "khác") — the word-level guard measured
    # and rejected in ``kb_anaphora`` (R-7, 10.6% false positives). Measured here on
    # 7 days of tenant rewrites: 29 accepted, 1 flagged (the B09 case), 0 false positives.
    if not elliptic(question) and own_terms(question) - set(words(candidate)):
        reasons.append(REASON_TOPIC_DROPPED)
    added = _interrogatives(candidate) - _interrogatives(question)
    restated = bool(own_terms(prior)) and own_terms(prior) <= set(words(question))
    if added and (own_focus(question) or restated):
        reasons.append(REASON_PREDICATE_CARRIED)
    return tuple(reasons)


def settle(result: Any, *, question: str, history: Sequence[dict[str, Any]]) -> Any:
    """The rewrite stage's deterministic last step (B08 + B09) — see the module doc.

    ``question``/``history`` are the REDACTED texts the rewrite itself saw; the caller
    restores sentinels exactly as for a model rewrite."""
    if not history or rw.DETAIL_UNIT_SWITCH in tuple(result.detail or ()):
        return result
    prior = subject_question(history)
    if result.outcome == rw.OUTCOME_APPLIED and result.standalone_question:
        reasons = check(result.standalone_question, question=question, prior=prior)
        if not reasons:
            return result
        CARRY_TOTAL.labels(event="check_failed").inc()
        carried = carry(question, prior) if elliptic(question) else ""
        if not carried:
            CARRY_TOTAL.labels(event="kept_typed").inc()
            return rw.Rewrite(question=question, outcome=rw.OUTCOME_UNCHANGED,
                              detail=reasons)
        return rw.Rewrite(question=carried, standalone_question=carried,
                          outcome=rw.OUTCOME_APPLIED, detail=(*reasons, DETAIL_CARRY))
    if result.outcome not in _UNRESOLVED or not elliptic(question):
        return result
    carried = carry(question, prior)
    if not carried or scope_mod.fold(carried) == scope_mod.fold(question):
        return result
    CARRY_TOTAL.labels(event="reask" if not content_syllables(question)
                       else "carried").inc()
    return rw.Rewrite(question=carried, standalone_question=carried,
                      outcome=rw.OUTCOME_APPLIED,
                      detail=(*tuple(result.detail or ()), DETAIL_CARRY), slot=result.slot)


def quoted_topic(question: str) -> str:
    """The topic phrase a refusal may quote back — ``""`` for an elliptic turn (a
    fragment like "nộp" or "lại xem" is not a topic, B08)."""
    return "" if elliptic(question) else topic_phrase(question)


__all__ = [
    "CARRY_TOTAL", "DETAIL_CARRY", "INTERROGATIVES", "MAX_ELLIPTIC_TERMS", "META_WORDS",
    "REASON_PREDICATE_CARRIED", "REASON_TOPIC_DROPPED", "carry", "check", "elliptic",
    "content_syllables", "own_focus", "own_terms", "quoted_topic", "settle", "subject_question",
]
