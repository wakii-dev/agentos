"""Follow-up anchors for the KB golden set: boundary cuts + corpus evidence (R-34).

Split out of :mod:`.kb_golden_build` for the 500-LOC guardrail (rules.md §6.2),
exactly like :mod:`.kb_golden_tiers` out of :mod:`.kb_golden_report`. It is an
internal split, **NOT a second path**: :mod:`.kb_golden_build` re-exports every
public name here and remains the only producer of ``conversations.jsonl``.

What lives here is the answer to two questions about one ellipsis follow-up —
"what may the anchor be cut to" (:func:`follow_up_anchor`) and "may this turn be
labelled ``answered``" (:func:`corpus_evidence`). Two defects of the previous
generator, both measured on the frozen ``baseline_v1`` corpus (3076
conversations, 1634 follow-up turns):

* the anchor was cut at a budget of **7 whitespace tokens**
  (``kb_golden_text.topic_phrase``). Whitespace separates *syllables* in
  Vietnamese, not words, so a token budget lands inside a lexical word:
  **1337 of 1634** follow-ups (81.8 %) ended exactly at the budget, among them
  ``nội`` ← *nội quy*, ``thử`` ← *thử việc*, ``quá`` ← *quá trình đóng BHXH*,
  ``Bảo`` ← *Bảo hiểm Y tế*, ``cơ`` ← *cơ sở* (TD-0557). 11 of the 19 multiturn
  turns that failed the two 2026-10-20 release runs were asked in such a cut
  sentence;
* the label came from the template: **1634 of 1634** follow-ups expected
  ``answered``, with nothing checking that a corpus row answers the question as
  asked (TD-0566).

Both rules reuse the production topic vocabulary and topicality bar of
:mod:`services.runtime.ai.kb_clarify_terms` — ONE list of grammatical glue and
ONE coverage bar for the assistant and for the eval that grades it, instead of a
second, cruder copy living in the eval tree. Nothing here is keyed to a business
word, a document id or a category name: the only inputs are the folded tokens of
the sentence and the rows of the corpus.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from services.runtime.ai import kb_clarify_terms as clarify

from . import kb_golden_text as gt
from .kb_golden_probes import ANSWERED
from .kb_golden_sheets import QaItem

#: Label of a turn whose asked topic no corpus row answers (ADR-0075 §2). It is
#: not a verdict — such a turn EXPECTS ``abstained``, because refusing a question
#: the corpus cannot answer is the correct behaviour — it records WHY the
#: expectation is a refusal, so a later corpus change can tell a content gap
#: apart from a sound negative (out_of_scope / injection / cross_tenant).
CONTENT_GAP = "content_gap"

#: Punctuation that ends a clause in a sheet question. Every character here is
#: present in the SOURCE text, so cutting at one is a boundary the author wrote
#: rather than an offset this module chose.
CLAUSE_END = re.compile(r"[,;:()\[\]/.?!\n]")

#: Glue punctuation that joins two words without a space (``định danh/số CCCD``,
#: ``Phạt/truy thu``). :func:`kb_clarify_terms.words` only trims punctuation at a
#: token's EDGES, so ``danh/số`` folds to the single token ``danh/so`` and the
#: word ``danh`` then looks absent from the sentence that contains it. Both sides
#: of every topic comparison here are normalised through :func:`spaced` so the
#: anchor — which IS cut at that slash — and the row it came from tokenise the
#: same way. Measured: without this, 9 follow-ups whose topic the corpus plainly
#: holds were labelled ``content_gap``.
GLUE = re.compile(r"[/\\|–—]+")

#: Share of a tenant's rows an anchor may be "on topic" for and still name a
#: TOPIC. Measured over the 371 anchors the 378 ``baseline_v1`` rows produce:
#: 351 are on ≤ 5 % of their tenant's rows, 16 more on ≤ 10 %, and exactly four
#: are above — ``làm`` (56 of 192), ``tải`` (37), ``không nhận đủ`` (51) and
#: ``chế độ`` (20). Those four are pure glue or a bare category word, and they
#: are precisely TD-0557's second class: "câu đúng ngữ pháp nhưng chủ đề không
#: nằm trong văn bản mốc và cũng không có văn bản riêng" — 7 of the 13 bad
#: labels. The bar sits above the 10 % band on purpose: real but broad topics
#: like ``đăng ký người phụ thuộc`` (17 of 192 = 8.9 %) are legitimate cases and
#: an ambiguous one is already covered by the turn's ``accept`` set.
MAX_TOPIC_SHARE = 0.10

#: Word roles. ``break`` is grammatical glue, a question word or a figure
#: (:data:`kb_clarify_terms.TOPIC_STOP`) — a boundary the sentence itself draws.
#: ``term`` is a content word; ``bridge`` is a syllable too short to be a term on
#: its own (``công **ty**``, ``Bảo hiểm **Y tế**``), which is precisely why a cut
#: may never land on one.
BREAK, TERM, BRIDGE = "break", "term", "bridge"


def spaced(text: str) -> str:
    """``text`` with glue punctuation turned into spaces (see :data:`GLUE`)."""
    return GLUE.sub(" ", text or "")


def topic_terms(text: str) -> frozenset[str]:
    """Topic terms of ``text`` by the production rule, glue-normalised."""
    return clarify.topic_terms(spaced(text))


def on_topic(text: str, terms: Iterable[str]) -> bool:
    """Is ``text`` on the topic ``terms``, by the production coverage bar?"""
    return clarify.covers_topic(spaced(text), terms)


def word_kind(word: str) -> tuple[str, str]:
    """``(role, folded_token)`` of one source word — the only classifier here."""
    folded = clarify.words(word)
    token = folded[0] if folded else ""
    if not token or token.isdigit() or token in clarify.TOPIC_STOP:
        return BREAK, token
    return (TERM if len(token) >= clarify.MIN_TOKEN else BRIDGE), token


def anchor_candidates(clause: str) -> list[str]:
    """Every boundary-legal prefix quote of ``clause``, shortest first.

    A candidate ends at the end of a maximal run of consecutive non-break words,
    i.e. immediately before a break word or at the clause end — never after a
    counted number of tokens, which is what split ``nội quy`` into ``nội``. The
    text between two runs is quoted verbatim, so a candidate is always a
    contiguous quote and never a re-assembly of scattered words.

    Trailing one-letter particles (``áp dụng **ở**``) are dropped because a phrase
    must not end on glue, while two-letter compound tails (``công **ty**``) are
    kept; the token decides, not a word list.

    The quote starts at the LAST break word before the first term (``**bảo**
    hiểm FPT Care``) rather than at the term itself. Folding collapses distinct
    Vietnamese words — ``bảo``, ``đề`` and ``đầu`` fold onto the question words
    ``bao``, ``để``, ``đâu`` — so dropping every leading break word would
    decapitate the compound those syllables open, while keeping exactly one can
    only add a harmless ``các`` / ``muốn``.
    """
    words = clause.split()
    kinds = [word_kind(w) for w in words]
    first_term = next((i for i, (role, _t) in enumerate(kinds) if role == TERM), None)
    if first_term is None:
        return []
    run_start = first_term
    while run_start > 0 and kinds[run_start - 1][0] != BREAK:
        run_start -= 1          # bridges in front of the term belong to its run
    start = run_start - 1 if run_start > 0 else 0
    out: list[str] = []
    index = start
    while index < len(words):
        if kinds[index][0] == BREAK:
            index += 1
            continue
        run_end = index
        while run_end < len(words) and kinds[run_end][0] != BREAK:
            run_end += 1
        if any(kinds[i][0] == TERM for i in range(index, run_end)):
            end = run_end
            while (end > index and kinds[end - 1][0] != TERM
                   and len(kinds[end - 1][1]) <= 1):
                end -= 1
            quote = " ".join(words[start:end]).strip()
            if quote:
                out.append(quote)
        index = run_end
    return out


def follow_up_anchor(question: str) -> str:
    """The topic of an ellipsis follow-up, as a boundary-clean verbatim quote.

    The SHORTEST candidate (:func:`anchor_candidates`) that is still on the
    question's own topic by the production bar
    (:func:`kb_clarify_terms.covers_topic`) — shortest, because a follow-up must
    test ellipsis resolution rather than repeat the question, and "still on
    topic", because a quote that no longer names the subject is what left 12 of
    15 failing multiturn turns with nothing to retrieve (TD-0557).

    ``""`` when the question carries no nameable topic at all, and the caller
    then builds no follow-up from that row: a turn whose topic cannot be named is
    not a case, and inventing one asserts an expectation nothing can meet. The
    selection reads the topic of the WHOLE question, not of the clause alone, so
    a candidate cannot look "on topic" merely because the clause it was cut from
    is short — that is what let ``FPT Care có dùng`` stand in for ``FPT Care có
    dùng cùng với Bảo hiểm Y tế``.
    """
    clause = CLAUSE_END.split(gt.question_body(question or ""), maxsplit=1)[0]
    candidates = anchor_candidates(clause)
    if not candidates:
        return ""
    terms = topic_terms(question)
    return next((c for c in candidates if on_topic(c, terms)), candidates[-1])


def names_a_topic(anchor: str, question: str, rows: Iterable[QaItem]) -> bool:
    """Is ``anchor`` specific enough to be asked about? (:data:`MAX_TOPIC_SHARE`)

    A question made only of glue still yields one content word — "Chế độ 1/6
    hoặc Trung thu các con được gì" yields ``chế độ`` — and the folded token
    passes every purely textual check, so only the CORPUS can say the cut threw
    the topic away: that question is matched by 2 of the 192 ``fptshop`` rows
    while ``chế độ`` alone is matched by 20. Asked as a follow-up, such an anchor
    has no retrievable answer and no honest expectation, so the caller drops the
    turn rather than labelling it (TD-0557's second class, 7 of 13 bad labels).

    The comparison is RELATIVE — the anchor must be no less specific than the
    question it was cut from, with :data:`MAX_TOPIC_SHARE` as slack so a broad
    but real topic stays a case (``đăng ký người phụ thuộc``, 17 of 192). An
    absolute bar would instead reject every row of a corpus built from
    near-duplicates, where being matched by 7 of 40 rows says something about the
    corpus and nothing about the question. A corpus where EVERY row is on the
    question's topic is single-topic: specificity cannot be measured in it at
    all, so it is accepted rather than read as a defect.
    """
    terms = topic_terms(anchor)
    if not terms:
        return False
    corpus = list(rows)
    if not corpus:
        return True
    on_question = sum(1 for row in corpus
                      if on_topic(row.question, topic_terms(question)))
    if on_question >= len(corpus):
        return True
    slack = max(1, int(len(corpus) * MAX_TOPIC_SHARE))
    return sum(1 for row in corpus
               if on_topic(row.question, terms)) <= max(slack, on_question)


def corpus_evidence(anchor: str, quoted: QaItem,
                    rows: Iterable[QaItem]) -> QaItem | None:
    """The corpus row that answers ``anchor``, or ``None`` (ADR-0075 §2).

    ``quoted`` — the row the anchor was cut from — wins whenever it is on the
    anchor's topic, which is the normal case because the anchor is a verbatim
    quote of its question. That matters: a 1-term anchor matches dozens of rows
    and Vietnamese homographs survive folding (``mật **khẩu**`` vs ``sổ hộ
    **khẩu**``), so picking a "best" row by overlap re-pointed 171 follow-ups at
    rows about something else. The row the text actually came from is the real
    evidence; the corpus-wide search is only the fallback.

    ``None`` means no row is on that topic, and the caller MUST label the turn
    :data:`CONTENT_GAP` instead of ``answered``: expecting an answer the corpus
    does not hold marks a CORRECT refusal wrong, which is the label defect this
    function exists to make impossible.
    """
    terms = topic_terms(anchor)
    if not terms:
        return None
    if on_topic(quoted.question, terms):
        return quoted
    scored = [row for row in rows if on_topic(row.question, terms)]
    if not scored:
        return None
    scored.sort(key=lambda row: (row.sheet, row.row))
    return scored[0]


def assert_evidence_recorded(conversations: list[dict[str, Any]]) -> None:
    """Post-condition of R-34: no generated follow-up is ``answered`` on trust.

    The defect being closed is a LABEL coming from a template, so the guarantee
    cannot live in a comment: every turn built from an anchor either records the
    corpus row that answers it or carries the :data:`CONTENT_GAP` label, and a
    build producing anything else fails loudly instead of shipping expectations
    nothing in the KB supports.
    """
    unsupported = [
        (conv["id"], index)
        for conv in conversations
        for index, turn in enumerate(conv["turns"])
        if turn["expect"].get("anchor")
        and turn["expect"].get("verdict") == ANSWERED
        and not turn["expect"].get("evidence")
    ]
    if unsupported:
        raise AssertionError(
            f"{len(unsupported)} follow-up turns expect 'answered' with no corpus "
            f"evidence recorded, first {unsupported[:3]} — label by evidence, "
            "not by template (ADR-0075 §2)")


__all__ = ["BREAK", "BRIDGE", "CLAUSE_END", "CONTENT_GAP", "GLUE",
           "MAX_TOPIC_SHARE", "TERM", "anchor_candidates",
           "assert_evidence_recorded", "corpus_evidence", "follow_up_anchor",
           "names_a_topic", "on_topic", "spaced", "topic_terms", "word_kind"]
