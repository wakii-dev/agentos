"""D-9/D-10 (spec ``kb-faq-generation-coverage``, #2817) — a follow-up that switches
the SUBJECT must not carry the OLD subject's condition onto the new one. Harness ·
Validation, decided by DATA, never by a word list or by the model.

Reproduced on ci-agentos 2026-12-08 (handoff ``…-stage-0-multiturn-repro.md`` §3):

    Q1 "Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?"   answered [408]
    Q2 "còn nhân viên nữ thì sao?"
    rewrite → "Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương?"  abstained

and the reverse (``nữ sinh con`` → "Nhân viên nam sinh con …", also abstained). The
retrieval and the anchor were right; the QUESTION carried a premise no document
states. The rewrite model's wording stays the phrasing step (D-9 last bullet); this
module checks its output against the conversation state (D-8) and the cited data:

1. **Slots by alignment, not vocabulary.** The new subject is the follow-up's own
   words (:func:`kb_anaphora.own_subject`). The candidate is aligned with the
   question the thread last answered (``ConversationState.question``): what precedes
   the new subject is the old question's head, what follows it is the old question's
   TAIL, and the span between them in the old question is the OLD subject. Any
   other shape (several edits, the new words not found) ⇒ ``None``: not checked,
   the candidate is used exactly as today.
2. **Contiguous phrase in the cited passages** (design review point 4 — co-occurrence
   in one chunk proved nothing: chunk 5034 holds both "nhân viên nam" and "sinh con").
   ``k_old`` = how many tail words follow the OLD subject verbatim in the documents
   the thread cited; ``k_new`` = the same for the NEW subject.
   * ``k_old <= 0`` or ``k_new >= k_old``, or the documents hold no statement about
     the new subject on the thread's topic (:data:`STATEMENT_WINDOW`) ⇒ **keep**:
     the data does not prove the tail belongs to the old subject only (gate only
     when certain — the correct rewrites of !1187 and the T-12 PASS chains live here).
   * otherwise ⇒ the words ``tail[k_new:…]`` are the old subject's condition:
     **drop** them — first by re-attaching the new subject to the next tail word the
     data shows right after it ("nhân viên nữ **sinh** con"), else up to the first
     question-frame word (the shared ``faq_gate_text`` template vocabulary) — keeping
     the topic in the rest of the sentence and in the anchored documents (R-4).
   * nothing usable left after the drop ⇒ **ask** (D-12), one sentence built from
     the two verbatim spans.

Every edit is a span CUT through :func:`kb_rewrite_switch.replace_span`, so the
resolved question only ever holds words the conversation already contained.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Sequence

from prometheus_client import Counter

from .kb_rewrite_switch import replace_span, token_spans

logger = logging.getLogger("agentos.runtime.ai.kb_rewrite")
_WORDS = re.compile(r"\w+")

KEEP = "keep"
DROP = "drop"
ASK = "ask"
DECISIONS = (KEEP, DROP, ASK)

#: ``Rewrite.detail`` marker of a candidate repaired by :data:`DROP`.
DETAIL_SLOT_DROP = "slot_drop"

#: Bounds on the evidence read (D-10 "giới hạn số tài liệu của slot"): the anchored
#: documents of ONE settled turn, capped so a long thread cannot make it a scan.
MAX_DOCUMENTS = 5
MAX_PASSAGES = 200
#: How close (in words) a tail word must follow the NEW subject for the documents to
#: count as stating the thread's topic FOR that subject. Without such a statement the
#: data says nothing about the new subject, so the check keeps the candidate (the
#: "CBQL có con nhỏ" review case of !1187: CBQL appears only in a figure table).
STATEMENT_WINDOW = 6

SLOT_TOTAL = Counter(
    "agentos_kb_rewrite_slot_total",
    "Follow-up rewrite slot check (D-10) decisions, by decision",
    ["decision"],
)


@dataclass(frozen=True)
class SlotCheck:
    """The D-10 verdict on one candidate.

    ``question`` is what to search (the candidate on keep, the repaired candidate on
    drop, ``""`` on ask). ``subject`` / ``condition`` are VERBATIM spans of the
    candidate — the ask-back (D-12) quotes them, ``turn_state`` stores them.
    """

    decision: str
    question: str
    subject: str
    condition: str = ""

    def spans(self) -> dict[str, str]:
        return {"decision": self.decision, "subject": self.subject,
                "condition": self.condition}


def record(decision: str) -> None:
    """One observation per checked turn; unknown labels fold into ``other``."""
    SLOT_TOTAL.labels(decision=decision if decision in DECISIONS else "other").inc()


def _is_frame_word(word: str) -> bool:
    """A question-frame word ("có", "được", "là", "bao" …) — the SAME template
    vocabulary the FAQ gate strips (``faq_gate_text.subject_terms``), not a new list."""
    from services.runtime.knowledge.faq_gate_text import subject_terms

    return not subject_terms(word)


class _Evidence:
    """The cited passages as padded folded token strings (one per passage)."""

    def __init__(self, passages: Sequence[str]) -> None:
        # Whole-string fold (no offsets needed here): the same folded words as
        # :func:`token_spans` for Vietnamese text (only a typographic ligature such
        # as "ﬁ" can differ), without a per-character loop over MAX_PASSAGES chunks.
        from .kb_scope import fold

        self._words = [_WORDS.findall(fold(p)) for p in passages if p]
        self._texts = [f" {' '.join(words)} " for words in self._words]

    def states(self, subject: Sequence[str], words: set[str]) -> bool:
        """Does some passage name ``subject`` and, within :data:`STATEMENT_WINDOW`
        words after it, one of ``words`` (a statement about the topic for it)?"""
        n = len(subject)
        for text in self._words:
            for i in range(len(text) - n + 1):
                if text[i:i + n] == list(subject) and \
                        words & set(text[i + n:i + n + STATEMENT_WINDOW]):
                    return True
        return False

    def has(self, words: Sequence[str]) -> bool:
        needle = f" {' '.join(words)} "
        return bool(words) and any(needle in text for text in self._texts)

    def attached(self, subject: Sequence[str], tail: Sequence[str]) -> int:
        """How many ``tail`` words follow ``subject`` verbatim somewhere (``-1`` when
        the subject itself is absent). Monotone, so it stops at the first miss."""
        if not self.has(subject):
            return -1
        k = 0
        while k < len(tail) and self.has([*subject, *tail[:k + 1]]):
            k += 1
        return k


def _common_prefix(a: Sequence[str], b: Sequence[str]) -> int:
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n


def _common_suffix(a: Sequence[str], b: Sequence[str], floor: int) -> int:
    n = 0
    while n < min(len(a), len(b)) - floor and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def _find(words: Sequence[str], needle: Sequence[str]) -> int:
    for i in range(len(words) - len(needle) + 1):
        if list(words[i:i + len(needle)]) == list(needle):
            return i
    return -1


def check(
    candidate: str, *, question: str, prior_question: str, passages: Sequence[str],
) -> SlotCheck | None:
    """The D-10 decision for ``candidate`` — PURE. ``None`` = shape not checked.

    ``prior_question`` must be in the same redaction state as ``candidate`` (the
    rewrite stage passes the redacted form); ``passages`` are the texts of the
    documents the thread cited (:func:`evidence_passages`).
    """
    from .kb_anaphora import own_subject

    new = own_subject(question).split()
    if not new or not prior_question or not passages or not candidate:
        return None
    cand, prior = token_spans(candidate), token_spans(prior_question)
    cw, pw = [t for t, _s, _e in cand], [t for t, _s, _e in prior]
    head = _common_prefix(cw, pw)
    tail_len = _common_suffix(cw, pw, head)
    n0 = _find(cw, new)
    if cw == pw or n0 < 0 or n0 > head:
        return None
    n1 = n0 + len(new)
    o1 = len(pw) - (len(cw) - n1)
    if n1 < len(cw) - tail_len or o1 <= n0 or pw[n0:o1] == new:
        return None  # not "the old question with ONE subject span replaced"
    old, tail = pw[n0:o1], cw[n1:]
    subject = candidate[cand[n0][1]:cand[n1 - 1][2]]
    if not tail:
        return None
    evidence = _Evidence(passages)
    k_old, k_new = evidence.attached(old, tail), evidence.attached(new, tail)
    content = [not _is_frame_word(candidate[cand[n1 + i][1]:cand[n1 + i][2]])
               for i in range(len(tail))]
    topic = {w for w, c in zip(tail, content) if c}
    # A condition carries meaning: a span of frame words only ("có") is not one.
    if (k_old <= 0 or k_new < 0 or k_new >= k_old or not any(content[k_new:k_old])
            or not evidence.states(new, topic)):
        return SlotCheck(KEEP, candidate, subject)
    start = k_new
    end = next((j for j in range(start + 1, min(k_old, len(tail) - 1) + 1)
                if evidence.has([*new, *tail[:start], tail[j]])), None)
    if end is None:
        end, seen = start, False
        while end < k_old and not (seen and not content[end]):
            seen = seen or content[end]
            end += 1
    first, last = cand[n1 + start], cand[n1 + max(end, start + 1) - 1]
    if not any(content[:start] + content[end:]):
        condition = candidate[first[1]:cand[n1 + k_old - 1][2]]
        return SlotCheck(ASK, "", subject, condition)
    cut_to = cand[n1 + end][1] if n1 + end < len(cand) else last[2]
    condition = candidate[first[1]:last[2]]
    return SlotCheck(DROP, replace_span(candidate, first[1], cut_to, ""), subject, condition)


def evidence_passages(conn: Any, tenant_id: str, document_ids: Sequence[int]) -> tuple[str, ...]:
    """Texts of the servable chunks of the documents the thread cited — tenant-scoped,
    parameterised, bounded (:data:`MAX_DOCUMENTS`, :data:`MAX_PASSAGES`).

    Read-only. A failure degrades to ``()`` — the check then cannot run and the
    rewrite is used exactly as before this module (logged, never a silent edit)."""
    from services.runtime.knowledge.kb_acl_predicates import chunk_servable

    ids = sorted({int(d) for d in document_ids or ()})[:MAX_DOCUMENTS]
    if not ids or conn is None:
        return ()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT c.text FROM kb_chunk c "
                "JOIN kb_document d ON d.id = c.document_id "
                "JOIN kb_collection col ON col.id = d.collection_id "
                "WHERE c.document_id = ANY(%s::bigint[]) AND col.tenant_id = %s "
                f"AND {chunk_servable('c')} ORDER BY c.document_id, c.ord LIMIT %s",
                (ids, tenant_id, MAX_PASSAGES),
            )
            return tuple(str((r["text"] if isinstance(r, dict) else r[0]) or "")
                         for r in cur.fetchall())
    except Exception as exc:  # noqa: BLE001 — degrade: no evidence ⇒ no slot check
        logger.warning("kb slot evidence unavailable (%s) — slot check skipped",
                       type(exc).__name__)
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb slot evidence rollback failed", exc_info=True)
        return ()


__all__ = [
    "ASK", "DECISIONS", "DETAIL_SLOT_DROP", "DROP", "KEEP", "MAX_DOCUMENTS",
    "MAX_PASSAGES", "SLOT_TOTAL", "SlotCheck", "check", "evidence_passages", "record",
]
