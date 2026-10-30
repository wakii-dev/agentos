"""Partial answers: say what the passages support, and say plainly what they do not.

Spec ``kb-learning-loop`` R-10 · harness components 3 (**Validation**) + 1 (Context).

Before R-10 the composer contract was binary: a full answer, or
:data:`kb_answer_prompt.NO_ANSWER_TOKEN`. At temperature 0 a question the passages
answer only in part ("lương ngày lễ … khối văn phòng") was abstained on EVERY run,
although most of it was provable (RCA 2026-10-29, group A: 9 questions).

The contract now has a third, STRUCTURED outcome. The composer answers the supported
part with its ``[c:id]`` markers and ends with ONE gap marker::

    [[THIEU: <the missing part, in the question's own words>]]

What makes this safe is code, not the prompt (rules §0):

* the gap marker is removed BEFORE verification (:func:`body_of`) — the body faces
  the unchanged :func:`kb_answer_verify.verify_answer`, sentence by sentence, while
  streaming and in full at the end; a body with no content sentence is still a
  no-answer (the backlog row is kept);
* the model's gap phrase is shown ONLY if :func:`valid_gap` proves it carries no fact:
  no digit, no marker, no redaction sentinel, no negation/exclusion word, at most
  :data:`MAX_GAP_WORDS` words, and every content word taken from the QUESTION — the
  missing part is a part of what was asked, so it can name nothing the asker did
  not. Otherwise the generic line is used (degrade-to-resolvable, never fail-open);
* the sentence the employee reads is persona copy
  (:func:`kb_persona.partial_gap_line`), appended by code after verification.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from . import kb_persona
from . import kb_verify_leadin as leadin

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: The contract token's name (folded ASCII, like ``[[KHONG_CO_CAN_CU]]``).
GAP_TAG = "THIEU"
GAP_RE = re.compile(r"\[\[\s*" + GAP_TAG + r"\s*:?\s*([^\n]{0,200}?)\s*\]\](?!\])")
#: A ``[[…`` still arriving at the very end of a streamed prefix — held, never cut.
_ARRIVING_RE = re.compile(r"\[\[[^\n]*$")
_DIGIT_RE = re.compile(r"\d")
_UNSAFE_RE = re.compile(r"[«»\[\]<>{}|]")

#: A missing part is a short noun phrase ("khối văn phòng", "mức cho cấp quản lý").
MAX_GAP_WORDS = 12
MAX_GAP_CHARS = 80


@dataclass(frozen=True)
class Partial:
    """``body`` = the model text without its gap marker (what the verifier judges).
    ``gap`` is ``None`` when the answer is not partial, else the validated phrase
    (``""`` ⇒ the phrase failed :func:`valid_gap` and the generic line is shown)."""

    body: str
    gap: str | None = None

    def gap_line(self) -> str:
        """The persona line to append, or ``""`` for a full answer."""
        return "" if self.gap is None else kb_persona.partial_gap_line(self.gap)


def body_of(raw: str, *, final: bool) -> str:
    """``raw`` with every complete gap marker removed; mid-stream, a trailing ``[[…``
    that may still become one is held back (the streaming filter's posture)."""
    body = GAP_RE.sub("", raw or "")
    if not final:
        m = _ARRIVING_RE.search(body)
        if m:
            body = body[:m.start()]
    return body


def valid_gap(phrase: str, question: str) -> bool:
    """Is ``phrase`` fact-free and drawn from the question? (see module docstring)"""
    from . import kb_clarify_terms as terms

    text = " ".join((phrase or "").split())
    if not text or len(text) > MAX_GAP_CHARS or len(text.split()) > MAX_GAP_WORDS:
        return False
    if _DIGIT_RE.search(text) or _UNSAFE_RE.search(text) or leadin.negates(text):
        return False
    wanted = terms.topic_terms(text)
    return bool(wanted) and wanted <= set(terms.words(question))


def split(raw: str, *, question: str) -> Partial:
    """The final model text → body + validated gap (one marker at most)."""
    phrases = [m.group(1) for m in GAP_RE.finditer(raw or "")]
    body = body_of(raw, final=True).strip()
    if not phrases:
        return Partial(body)
    phrase = phrases[0].strip()
    if len(phrases) > 1 or not valid_gap(phrase, question):
        logger.info("kb partial answer: gap phrase not shown (markers=%d)", len(phrases))
        phrase = ""
    return Partial(body, phrase)


__all__ = [
    "GAP_RE", "GAP_TAG", "MAX_GAP_CHARS", "MAX_GAP_WORDS", "Partial", "body_of",
    "split", "valid_gap",
]
