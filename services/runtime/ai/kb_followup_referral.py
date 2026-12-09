"""A thread's document that DELEGATES part of its subject to another document (#2883).

Context layer, R-4 anchoring (:mod:`kb_followup_topic`). Policies routinely hand a
part of their subject to a companion document by its code — "Hồ sơ và thời hạn
nộp hồ sơ xem văn bản GMT-HS-01". When a follow-up asks about exactly that part
("thủ tục hồ sơ gồm những gì?"), the thread's document is still competitive (its
referral line names the topic), so :func:`kb_followup_topic.binds` holds the turn
and :func:`kb_followup_topic.restrict_to` used to drop every other document —
including the very document the thread's own text points to. The composer was left
with the referral line alone and answered "xem tại văn bản GMT-HS-01" instead of
the dossier (golden chain ``mt_followup_dossier_02``, reproduced 3/3 on ci).

The rule: a document in the admitted pool whose ``doc_code`` the anchored
document's OWN passages name is part of the thread's subject — the thread's
document says so itself. It is kept beside the anchored document. Grounded in the
corpus (a code the KB stores, printed in a passage the thread already relied on),
not in a word list or a model, and nothing here is specific to a policy or tenant.

Bounds, so the #16 look-alike protection holds:

* ONE hop — only the anchored document's passages are read, never a referral's.
* Only documents ALREADY in the admitted pool (retrieval applied the ACL); this
  never fetches a passage, never widens the ACL.
* Only a code that is an identifier (:func:`_is_identifier`): letters AND digits,
  at least :data:`MIN_CODE_CHARS` long, matched as a whole CODE (``-`` and ``/``
  count as part of it, :func:`_names`), and never one of the anchored document's
  own codes. A code that fails the bar simply does not widen — today's
  behaviour, never a wrong answer.
* It runs only inside :func:`kb_followup_topic.restrict_to`, whose two callers
  have already tied the turn to the thread's OWN document: ``candidates`` after
  :func:`binds` held, and :func:`kb_followup_topic.on_topic` after a passage of
  the thread's document confirmed the question's topic. A genuine move-on (the
  thread's document neither competitive nor confirming) never reaches it.
* The anchored document's passages stay FIRST; referred passages follow, tagged
  :data:`REFERRED_KEY` so the case step never counts them as a competing case.
* Only when the anchored text DELEGATES the asked part (:func:`_delegates`, #2894):
  a referral the question does not touch never widens. #2883 widened on any
  referral and regressed three golden chains (ask-backs between a policy and its
  annex; a leave question answered off the annex's registration rule).

The deterministic verifier still has to prove every sentence against a cited
passage, so widening decides what the composer may LOOK at, not what it may claim.
"""
from __future__ import annotations

import logging
import re
from dataclasses import replace
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Shortest ``doc_code`` treated as an identifier a passage can name. With the
#: letters-and-digits requirement it keeps codes like "HS1" or "01" (which could
#: be a clause number or a form) from widening the pool.
MIN_CODE_CHARS = 4


def _is_identifier(code: str) -> bool:
    """Is ``code`` shaped like a document identifier, not a prose word or a number?"""
    return (len(code) >= MIN_CODE_CHARS
            and any(ch.isdigit() for ch in code)
            and any(ch.isalpha() for ch in code))


#: Characters that belong to a document code. ``-`` and ``/`` join its parts
#: ("GMT-HS-01", "QĐ-15/2024", "45/2019/QH14"), so a shorter code found INSIDE a
#: longer one ("HS-01" in "GMT-HS-01", "QH14" in "45/2019/QH14") is a different
#: identifier, not a mention.
_CODE_CHARS = r"\w/\-"


def _names(text: str, code: str) -> bool:
    """Does ``text`` name ``code`` as a whole code (case-insensitive)?

    Whole = no code character on either side. A trailing sentence "." is fine, a
    "." that continues the code ("QĐ-15.2024") is not.
    """
    pattern = rf"(?<![{_CODE_CHARS}]){re.escape(code)}(?![{_CODE_CHARS}]|\.\w)"
    return re.search(pattern, text or "", flags=re.IGNORECASE) is not None


#: A sentence ends on "." / "!" / "?" / ";" followed by space, at a blank line, or
#: where the next line opens a list item, a heading or a table row. A single line
#: break inside running text is a SPACE (a PDF wraps "Hồ sơ và thời hạn nộp hồ sơ
#: / xem văn bản GMT-HS-01." over two lines). A "." inside a code ("QĐ-15.2024")
#: is not followed by space.
_SENTENCE_END = re.compile(
    r"(?<=[.!?;])\s+|\n\s*\n\s*|\n(?=\s*(?:[-*•|#]|\d+[.)]\s))")

#: Marks a passage :func:`kb_followup_topic.restrict_to` kept ONLY because the
#: thread's document refers to its document (#2894). Such a passage is evidence for
#: the composer, never a competing CASE: the case step (:func:`own`) does not see it.
REFERRED_KEY = "referred"


def _phrases(text: str) -> frozenset[tuple[str, str]]:
    """Adjacent topic-word pairs of ``text`` — the unit a delegation is judged on.

    Pairs, not single words: Vietnamese topic words are two syllables ("hồ sơ",
    "khiếu nại", "nghỉ phép"), and one syllable ("nghỉ", "phép") recurs all over a
    leave policy. Same folding / stop list as the topic gate (:mod:`kb_clarify_terms`
    — one source); a pair with a stop word or a number is not a phrase.
    """
    from .kb_clarify_terms import TOPIC_STOP, words

    found = words(text or "")
    return frozenset(
        (a, b) for a, b in zip(found, found[1:])
        if a not in TOPIC_STOP and b not in TOPIC_STOP
        and not a.isdigit() and not b.isdigit())


def _sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(text or "") if part.strip()]


def _delegates(passages: Sequence[str], code: str, question: str) -> bool:
    """Does an anchored passage hand THE ASKED part over to ``code`` (#2894)?

    True when a phrase of the question is said in a sentence naming ``code`` and in
    no other sentence of THAT passage (the referral's own section, as admitted): the
    section does not cover that part itself, it only points to where it is ("Hồ sơ …
    xem văn bản GMT-HS-01" for "thủ tục hồ sơ gồm những gì?"). Other sections of the
    anchored document speak of other cases and do not cancel the referral. A
    referral the question does not touch ("Cách đăng ký nghỉ phép xem văn bản
    GMT-HS-01" for "còn lại bao nhiêu ngày phép?") leaves the pool alone.
    """
    asked = _phrases(question)
    if not asked:
        return False
    for passage in passages:
        sentences = _sentences(passage)
        naming = [s for s in sentences if _names(s, code)]
        rest = frozenset().union(*(_phrases(s) for s in sentences if not _names(s, code)))
        if any((asked & _phrases(s)) - rest for s in naming):
            return True
    return False


def referred_documents(
    hits: Sequence[dict[str, Any]], found: Any, question: str = "",
) -> frozenset[int]:
    """Pool documents the anchored passages delegate the asked part to — pure."""
    passages = [str(h.get("text") or "") for h in hits if found.holds(h)]
    if not any(passages) or not question:
        return frozenset()
    # A header printing the anchored document's OWN code ("Mã: GMT-SC-01") is not
    # a referral: it would pull other versions / copies carrying the same code.
    own_codes = {str(h.get("doc_code") or "").strip().casefold()
                 for h in hits if found.holds(h)}
    referred: set[int] = set()
    for hit in hits:
        if found.holds(hit):
            continue
        code = str(hit.get("doc_code") or "").strip()
        if code.casefold() in own_codes or not _is_identifier(code):
            continue
        if not _delegates(passages, code, question):
            continue
        try:
            referred.add(int(hit.get("document_id")))
        except (TypeError, ValueError):
            continue
    return frozenset(referred)


def widen(hits: Sequence[dict[str, Any]], found: Any, question: str = "") -> Any:
    """``found`` plus the documents it delegates the asked part to (else ``found``)."""
    referred = referred_documents(list(hits or ()), found, question)
    if not referred:
        return found
    logger.info("kb follow-up: anchor %s keeps document(s) %s it refers to by code",
                sorted(found.document_ids), sorted(referred))
    return replace(found, document_ids=found.document_ids | referred)


def mark(hit: dict[str, Any]) -> dict[str, Any]:
    """A copy of ``hit`` tagged as referred evidence (:data:`REFERRED_KEY`)."""
    return {**hit, REFERRED_KEY: True}


def own(hits: Sequence[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """``(hits the case step may weigh, referred hits)`` in pool order (#2894).

    The ONE split every ask-back / narrowing decision runs on: a referred document
    is the thread's document's own continuation, so offering it as a rival case
    ("Chế độ khi sinh con / Hồ sơ…") asks the employee to choose between a policy and
    the annex the policy points to.
    """
    pool = list(hits or ())
    return ([h for h in pool if not h.get(REFERRED_KEY)],
            [h for h in pool if h.get(REFERRED_KEY)])


__all__ = ["MIN_CODE_CHARS", "REFERRED_KEY", "mark", "own", "referred_documents", "widen"]
