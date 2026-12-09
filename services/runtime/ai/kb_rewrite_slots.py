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

D-10 also owns the REFERENT rule (#2843, :func:`referent_unresolved`): a vague
follow-up ("còn mức kia?", "vậy người đó thì sao?") whose referent the cited data does
not fix is asked back (:data:`REASON_UNGROUNDED_REFERENT`) instead of being rewritten
by the model's guess — reproduced on ci-agentos (6/6 runs of ``mt_ambiguous_03/05``
rewritten confidently, ``validate_rewrite`` returned ``()``).
"""
from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Sequence

from prometheus_client import Counter

from .kb_anaphora import DEMONSTRATIVES
from .kb_rewrite_switch import replace_span, token_spans

logger = logging.getLogger("agentos.runtime.ai.kb_rewrite")
_WORDS = re.compile(r"\w+")

KEEP = "keep"
DROP = "drop"
ASK = "ask"
DECISIONS = (KEEP, DROP, ASK)
#: :data:`SLOT_TOTAL` label of a turn asked back by :func:`referent_unresolved` (#2843).
ASK_REFERENT = "ask_referent"
_LABELS = (*DECISIONS, ASK_REFERENT)

#: ``validate_rewrite`` reason (#2843): the follow-up's own subject names nothing the
#: thread's DATA fixes, so any rewrite of it is a guess ⇒ ask back (D-12).
REASON_UNGROUNDED_REFERENT = "rewrite_ungrounded_referent"

#: ``validate_rewrite`` reason (#2868): the candidate carries a TERM of a subject the
#: thread has LEFT (:func:`stale_subject`) ⇒ the hypothesis is discarded and the question
#: is searched as typed (anchored, R-4) — never an ask-back (#2846: asking was measured
#: wrong on correct rewrites).
REASON_STALE_SUBJECT = "rewrite_stale_subject"
#: A TERM is this many ADJACENT words: one stray syllable ("làm", "việc", "cách") is how
#: a model paraphrases, two in a row is a Vietnamese term ("trưởng nhóm").
STALE_TERM_WORDS = 2

#: The demonstratives (one home: :data:`kb_anaphora.DEMONSTRATIVES`) only LOCATE the
#: noun they follow ("mức «kia»", "người «đó»"); whether to ask is decided by counting
#: that noun's values in the cited data, never by the word itself.
_DEMONSTRATIVE_HEAD = re.compile(r"(?<!\w)(\w+)\s+(?:%s)(?!\w)" % "|".join(DEMONSTRATIVES))
#: A head noun's VALUE is the first topic word within this many words after it
#: ("mức «tháng»", "mức theo «ngày» công") — the measured rule of the #2843 replay.
VALUE_WINDOW = 3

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
    "Follow-up rewrite slot check (D-10) decisions, by decision "
    "(keep|drop|ask; ask_referent = vague referent asked back, #2843)",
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
    SLOT_TOTAL.labels(decision=decision if decision in _LABELS else "other").inc()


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


def check_state(candidate: str, question: str, state: Any,
                passages: Sequence[str]) -> SlotCheck | None:
    """:func:`check` against a :class:`ConversationState` — ``None`` without one."""
    prior = str(getattr(state, "question", "") or "")
    return check(candidate, question=question, prior_question=prior,
                 passages=passages) if prior and passages else None


def last_answer(history: Sequence[dict[str, Any]]) -> str:
    """The newest assistant row of a model-view ``history`` (``""`` when none)."""
    return next((str(r.get("content") or "") for r in reversed(list(history or ()))
                 if str(r.get("role")) != "user"), "")


def _own_terms(question: str) -> set[str]:
    """The follow-up's OWN subject words: its non-frame part
    (:func:`kb_anaphora.own_subject`) minus question-template words and numbers (the
    shared ``faq_gate_text`` vocabulary), folded by the one splitter
    (:func:`kb_clarify_terms.words`)."""
    from services.runtime.knowledge.faq_gate_text import _is_selector, subject_terms

    from .kb_anaphora import deictic_nouns, own_subject
    from .kb_clarify_terms import words
    from .kb_scope import fold

    named = {fold(w) for w in subject_terms(question) if not _is_selector(w)}
    own = {*words(own_subject(question)), *(w for h in deictic_nouns(question) for w in h.split())}
    return {w for w in own if w in named}


def _heads(question: str) -> set[tuple[str, ...]]:
    """Folded noun phrases a demonstrative points at in ``question`` ("mức kia" →
    ``("muc",)``, "trường hợp này" → ``("truong", "hop")``).

    The noun heads of the fixed :data:`kb_anaphora.DEICTIC` phrases come from
    :func:`kb_anaphora.deictic_nouns` (#2850: :func:`kb_anaphora.own_subject` strips
    those phrases as frame, so this rule must read them from the same source). A
    one-word head that is the tail of such a phrase ("hop") is that phrase, not a
    second head. A calendar unit ("tháng này", "năm đó") is a TIME phrase: it points at
    the clock, not back into the thread, so it is no referent. The units are the shared
    period grammar's (:data:`_period_grammar._UNIT`, one source), not a list kept here."""
    from ._period_grammar import _UNIT
    from .kb_anaphora import deictic_nouns
    from .kb_scope import fold

    phrases = {tuple(h.split()) for h in deictic_nouns(question)}
    text = unicodedata.normalize("NFC", question or "").casefold()
    single = {(fold(m.group(1)),) for m in _DEMONSTRATIVE_HEAD.finditer(text)
              if m.group(1) not in _UNIT}
    return phrases | {h for h in single if not any(p[-1:] == h for p in phrases)}


def _values(head: Sequence[str], texts: Sequence[Sequence[str]]) -> set[str]:
    """Distinct values the ``head`` phrase takes in ``texts`` (word lists): the first
    topic word after each occurrence within :data:`VALUE_WINDOW`, ``""`` when none.

    An occurrence followed by a demonstrative ("Trong «trường hợp này»…", "«Mức đó»
    áp dụng…") POINTS at a value, it does not name one, so it is not counted (#2850
    review: the answer's own "trường hợp này" read as a second value ⇒ a false ask)."""
    from .kb_clarify_terms import TOPIC_STOP
    from .kb_scope import fold

    pointers = {fold(d) for d in DEMONSTRATIVES}
    n, found = len(head), set()
    for ws in texts:
        for i in range(len(ws) - n + 1):
            if tuple(ws[i:i + n]) == tuple(head) and not set(ws[i + n:i + n + 1]) & pointers:
                found.add(next((w for w in ws[i + n:i + n + VALUE_WINDOW]
                                if w not in TOPIC_STOP), ""))
    return found


def referent_unresolved(
    candidate: str, *, question: str, passages: Sequence[str],
    prior_questions: Sequence[str], answer: str, scopes: Sequence[Any] = (),
) -> bool:
    """``True`` ⇒ the thread's DATA does not fix what the follow-up refers to, so the
    candidate is a guess ⇒ ask back (#2843, rule R6 of the replay) — PURE.

    Runs only with ``passages`` (the cited documents of an ANSWERED turn — no data,
    no verdict: gate only when certain) and when the follow-up POINTS BACK — a noun
    pinned by a demonstrative ("mức kia") — and has own subject words. A follow-up
    that names its subject outright ("còn ASM?") has no referent to resolve: a subject
    the documents lack is the evidence gate's abstain, not an ask-back.

    (a) none of them occurs in the cited passages or the employee's earlier questions
        (``prior_questions``, the settled question included), and the follow-up names
        no business unit (``scopes``) ⇒ unresolved;
    (b) they are ONLY demonstrative-headed nouns ("mức kia") ⇒ count each noun's
        values in the last ``answer`` + passages: 0 or ≥ 2 ⇒ unresolved (the data
        offers several, any pick is a guess); exactly 1 ⇒ the candidate must say it.

    A named noun next to a demonstrative ("lương tháng này") is not (b): the own
    subject holds more than the demonstrative's head.
    """
    from .kb_clarify_terms import words
    from .kb_scope import match_explicit_scopes

    heads = _heads(question) if passages and candidate else set()
    own = _own_terms(question) if heads else set()
    if not own:
        return False
    texts = [words(p) for p in passages]
    ground = {w for ws in texts for w in ws}
    ground.update(w for q in prior_questions for w in words(q))
    if not own & ground and not (scopes and match_explicit_scopes(question, scopes)):
        return True
    if not own <= {w for h in heads for w in h}:
        return False
    said = set(words(candidate))
    for head in (h for h in heads if set(h) <= own):
        values = _values(head, [words(answer), *texts])
        if len(values) != 1 or (next(iter(values)) or head[-1]) not in said:
            return True
    return False


def stale_subject(
    candidate: str, *, question: str, state: Any, history: Sequence[dict[str, Any]],
    passages: Sequence[str],
) -> bool:
    """``True`` ⇒ ``candidate`` carries a term of a subject the thread has LEFT (#2868,
    class #2846 "gộp hai câu trước") — PURE, decided by DATA.

    Reproduced on ci-agentos (``mt_followup_dossier_03``): t0 asked the lodging
    allowance of a team lead, t1 "đi về thì phải quyết toán trong bao lâu?" was ANSWERED
    from the dossier document, t2 "có được tạm ứng trước không?" came back as "… tạm ứng
    trước phụ cấp lưu trú của trưởng nhóm …" ⇒ ask-back / abstain (typed, it answered).

    The newest ANSWERED turn is the thread's subject (``state``, the R-4 rule); its user
    row is located in ``history`` (model-view rows) by position. The rule speaks only
    when discarding the rewrite is SAFE — the typed question stands on its own there:

    1. it has no anaphoric frame (:func:`kb_anaphora.has_frame`): "còn nhân viên thì
       sao?" takes its predicate from SOME earlier question, and no data says which;
    2. its own topic is the settled turn's (:func:`kb_clarify_terms.covers_topic`, the
       KB's one topic bar, over that turn's rows + the documents it cited): "quay lại
       câu đầu, …" is not, so going back to an older subject stays the model's call.

    Then a word of the candidate is STALE when the employee did not type it now, an
    OLDER question (before the settled one) holds it, and NOTHING of the settled turn
    holds it — not its question as typed (a stored rewrite is itself a hypothesis), not
    its answer or any later row, not one passage of its documents.
    :data:`STALE_TERM_WORDS` adjacent stale words are a term of the older subject ⇒
    fire. No documents, or the settled question outside the model's window ⇒ no verdict
    (gate only when certain). Measured on the real rewritten turns of ci (spec,
    Autonomous Decisions #2868): that chain only.
    """
    from .kb_anaphora import has_frame
    from .kb_clarify_terms import covers_topic, topic_terms, words
    from .kb_scope import fold

    asked = fold(str(getattr(state, "asked_question", "") or "")).strip()
    rows = [(str(r.get("role")) == "user", str(r.get("content") or "")) for r in history or ()]
    at = next((i for i in range(len(rows) - 1, -1, -1)
               if rows[i][0] and fold(rows[i][1]).strip() == asked), -1)
    if not (candidate and passages and asked and at > 0) or has_frame(question):
        return False
    older = {w for user, text in rows[:at] if user for w in words(text)}
    settled = {w for _user, text in rows[at:] for w in words(text)}
    settled.update(w for p in passages for w in words(p))
    own = topic_terms(question)
    if not older or not covers_topic(" ".join(own & settled), own):
        return False
    typed, topic, run = set(words(question)), topic_terms(candidate), 0
    for word in words(candidate):
        stale = word in topic and word in older and word not in settled and word not in typed
        run = run + 1 if stale else 0
        if run >= STALE_TERM_WORDS:
            return True
    return False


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
    "ASK", "ASK_REFERENT", "DECISIONS", "DEMONSTRATIVES", "DETAIL_SLOT_DROP", "DROP",
    "KEEP", "MAX_DOCUMENTS", "MAX_PASSAGES", "REASON_STALE_SUBJECT",
    "REASON_UNGROUNDED_REFERENT", "SLOT_TOTAL", "STALE_TERM_WORDS", "SlotCheck",
    "VALUE_WINDOW", "check", "check_state", "evidence_passages", "last_answer", "record",
    "referent_unresolved", "stale_subject",
]
