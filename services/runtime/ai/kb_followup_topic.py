"""The thread's MEMORY at the Context layer: topic anchoring (R-4) + a resolved
question's pin (R-9). Wave 2, spec ``kb-quality-wave-2`` §Design D-1.

Two defects, one cause — a follow-up turn is answered as if the thread did not
exist:

``R-4`` (#16, TD-0341)
    Q1 "mức hỗ trợ xăng xe khi điều động luân chuyển" ✓ · Q2 "ai được hưởng
    chính sách hỗ trợ xăng xe này" ✓ · Q3 "là chỉ nhân viên cửa hàng thôi hay cả
    khối văn phòng" → answered from a DIFFERENT support policy. The two documents
    share almost all of their vocabulary and differ only in the case they cover,
    so retrieval alone cannot tell them apart and the turn answered from the
    look-alike. That is **silent-wrong** at the worst place: the employee cannot
    see that the subject changed under them.

``R-9`` (N7 / E-16)
    the SAME question asked twice in one conversation came back with a different
    outcome (13 groups / 24 turns; e.g. ``clarify → no_reply×4 → refused →
    verify_failed``). The thread grows between the two asks, so the R-29 rewrite
    sees a different history, produces a different standalone question, retrieves
    a different pool and lands on a different verdict.

Both are fixed by GROUNDING the turn in what the thread already established
(rules.md §0 invariant 2: reliability comes from grounding + deterministic
validation, never from telling a model to "remember the topic"). Nothing here
calls a model, and nothing here is specific to a policy, a tenant or a question.

Why these hooks live in :mod:`kb_answer` (``_turn_body``) and NOT in
``kb_answer_stages.rewrite_phase`` as §Design sketched: the retrieval benchmark
REPLACES ``rewrite_phase`` with a no-op double
(``kb_golden_synth_pack.DeterministicComposer.install``, which sets
``kb_answer_stages.rewrite_phase = skip_rewrite`` because the rewrite is a second,
independent model call). A fix inside that function would therefore be invisible
to V-5 ("answers off the thread's topic = 0, including the #16 chain"), which the
spec measures ON the pack. Anchoring also has to survive the rewrite being off,
which is why no rule below reads the rewrite's outcome.

ONE place reads the transcript: :func:`kb_answer_stages.history_rows` (memoised
per turn, so neither rule costs a query). The anchor itself is memoised on the
turn instance the same way that function memoises its rows.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Sequence

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: How score-competitive the thread's own document has to be before it wins the
#: turn. The anchor's best candidate must reach this share of the pool's best
#: score; above it the thread CONTINUES, below it the employee has moved on.
#:
#: Why a RELATIVE bar and not a topic-word rule: the #16 pair ("Hỗ trợ xăng xe
#: khi điều động luân chuyển" vs "Hỗ trợ phương tiện đi làm hằng ngày") shares
#: "hỗ trợ", "nhân viên", "cửa hàng", "khối văn phòng" and "được hưởng" — every
#: word a topic test could key on is in BOTH documents, so only the thread itself
#: can break the tie. Two near-identical policies land within a few per cent of
#: each other under RRF, while a genuinely new subject ("công tác phí đi tỉnh")
#: leaves the old document far behind — that gap is the signal.
#:
#: Direction of error is safe both ways: too HIGH releases the anchor and the turn
#: behaves exactly as it does today; too LOW keeps a turn on the thread's document
#: and the deterministic verifier still has to prove every sentence from it.
#:
#: Scale (T-22 pass 3, open): the 0.75 was tuned on RRF. Since S4 :func:`relevance`
#: feeds it rerank scores when the tier scored every candidate — a wider [0, 1]
#: (sigmoid) scale, so the same ratio binds LESS often. Not re-tuned: the multiturn
#: golden must be measured rerank on vs off before the default changes. A backend that
#: returns raw logits (≤ 0) would never bind; both TEI and vLLM return [0, 1] today.
ANCHOR_SCORE_RATIO = 0.75

#: R-39 (TD-0589, wave-4 §13.3 fix round 2) — anchoring's unit is the DOCUMENT
#: again, and :func:`restrict_to` keeps the WHOLE anchored document (floored).
#:
#: R-35 (TD-0572) made :meth:`Anchor.holds` match at SECTION grain, and the round-1
#: patch (TD-0585) folded that to CATEGORY grain, to stop a workbook follow-up from
#: narrowing onto one wrong row. Both tightenings were measured against their own
#: unit fixtures, not against the baseline_v1 multi-turn golden — and on the golden
#: each tightening of the anchor grain MONOTONICALLY LOST multiturn recall:
#:
#:     wave-3 (document grain)        multiturn verdict_accuracy 0.8981
#:     wave-4 R-35 (section grain)                              0.8704
#:     round-1  (category grain)                                0.8611  (worse still)
#:
#: Why no section/category grain can be right here (the honest root, rules.md
#: §13.3 step 6 — rewrite the analysis, change approach): a Q&A-workbook follow-up
#: that stays in the thread's category but names a DIFFERENT row ("Thế nếu các
#: hành vi bị cấm…" after "…nội quy lao động…") and a follow-up that genuinely
#: moves ON are the SAME structural event — a sibling-row continuation — with
#: OPPOSITE correct outcomes. Section grain releases both (loses the first);
#: category grain binds both (narrows the second onto the wrong subset). The
#: discriminator is NOT any grain of ``section_path`` — it is whether the live
#: pool actually holds an answerable passage for the new question, which is
#: exactly what :func:`pool_confirms_topic`, the evidence gate and the
#: deterministic verifier already decide DOWNSTREAM. Measured on seed 11: section
#: grain net-regressed 7 real sibling-row continuations, category grain fixed 2 of
#: those but broke 5 that were right in BOTH wave-3 and wave-4 — a precision-for-
#: recall trade that never nets positive.
#:
#: So the anchor's ONLY job is R-4/#16: stop a follow-up being answered from a
#: DIFFERENT document's look-alike policy. Within one workbook document the pool +
#: gate + verifier are the right arbiters, and forcing a grain narrower than the
#: document either starves the composer (answerable sibling row) or wrongly
#: releases (genuine move-on). :meth:`Anchor.holds` is the document test again and
#: :func:`restrict_to` keeps every admitted passage of the anchored document.
#:
#: TD-0572's original "7 → 1 collapse" (the reason R-35 narrowed) is a
#: ``restrict_to`` COLLAPSE, not a ``holds`` grain problem: keeping the whole
#: document never collapses the pool to one row, so the floor below is a safety net
#: that is already satisfied in the common case. The #16 cross-document protection
#: is unchanged — every other document is still dropped, exactly as wave-3 did.
#:
#: N = 3: the floor :func:`restrict_to` never narrows below, matching the corpus's
#: own section-size p95 (3, Stage-0 baseline T-1) and
#: ``kb_faq_evidence.MAX_SIBLING_CHUNKS`` (3). With document-grain ``holds`` the
#: kept set is already the whole anchored document, so the floor only ever matters
#: for a one-passage document and never crosses into another document.
MIN_ANCHORED_PASSAGES = 3

#: Private attribute holding the computed :class:`Anchor` for the turn (``False``
#: = computed, none found). A plain instance attribute, exactly as
#: ``kb_answer_stages._HISTORY_ATTR`` does it: ``KbTurn`` is a plain dataclass and
#: the field belongs there, but ``kb_answer_frames`` is another slice's file this
#: wave. The lifetime is the turn's, so nothing leaks between turns.
_ANCHOR_ATTR = "_kb_topic_anchor"

#: Only an ANSWERED turn anchors — the rule now lives with the conversation state
#: (:data:`kb_conversation_state.ANCHORING_VERDICT`); kept as an alias.
_ANCHORING_VERDICT = "answered"


@dataclass(frozen=True)
class Anchor:
    """What the thread has established: the documents the last ANSWERED turn
    actually cited, plus that turn's question (for logs and tests).

    R-39 (wave-4 §13.3 round 2) restored the DOCUMENT as the unit of topic: the
    anchor's only job is to keep a follow-up from being answered off a DIFFERENT
    document's look-alike policy (#16). A grain narrower than the document — the
    section (R-35) or category (round-1) key this field used to carry — was
    measured to net-regress real workbook sibling-row continuations on the
    baseline_v1 golden (see :data:`MIN_ANCHORED_PASSAGES`), so it is gone: within
    one workbook document the pool, the evidence gate and the verifier decide which
    row answers, not the anchor.
    """

    document_ids: frozenset[int]
    question: str = ""

    def holds(self, hit: dict[str, Any]) -> bool:
        """Is ``hit`` evidence from the thread's own document?"""
        try:
            return int(hit.get("document_id")) in self.document_ids
        except (TypeError, ValueError):
            return False


def _rows(turn: Any) -> list[dict[str, Any]]:
    """The turn's transcript, through the ONE memoised reader (no extra query).

    Imported lazily: :mod:`kb_answer_stages` imports the cascade's other stages,
    and this module is imported from the admission gate — a module-level import
    would close a cycle for no gain.
    """
    from .kb_answer_stages import history_rows

    try:
        return list(history_rows(turn) or ())
    except Exception:  # noqa: BLE001 — a thread we cannot read is a thread with no anchor
        logger.debug("kb turn %s: transcript unavailable for anchoring",
                     getattr(turn, "turn_id", "?"), exc_info=True)
        return []


def _document_ids(citations: Any) -> frozenset[int]:
    """Document ids of a stored ``kb_message.citations`` (owner: the state module)."""
    from .kb_conversation_state import document_ids_of

    return document_ids_of(citations)


def anchor_from_rows(rows: Sequence[dict[str, Any]]) -> Anchor | None:
    """The thread's established subject, or ``None`` — pure, unit-testable.

    D-13 (spec ``kb-faq-generation-coverage``): a PROJECTION of the one
    :class:`kb_conversation_state.ConversationState` (its document slot), so the
    anchor and the follow-up rewrite can never disagree about which turn settled
    the subject. The rule is unchanged: the newest ANSWERED assistant row that
    cited something (a thread may move on; the newest settled subject is the one
    a pronoun refers to).
    """
    from .kb_conversation_state import state_from_rows

    found = state_from_rows(rows)
    if not found.settled:
        return None
    return Anchor(found.document_ids, found.standalone_question)


def anchor(turn: Any) -> Anchor | None:
    """:func:`anchor_from_rows` for this turn, computed once."""
    found = getattr(turn, _ANCHOR_ATTR, None)
    if found is None:
        found = anchor_from_rows(_rows(turn)) or False
        setattr(turn, _ANCHOR_ATTR, found)
    return found or None


def relevance(hits: Sequence[dict[str, Any]]) -> list[float]:
    """The ONE relevance number per candidate that R-4 compares (kb-v2-port S4).

    The semantic rerank score (:data:`knowledge.rerank.SCORE_KEY`) when the rerank
    tier scored EVERY candidate, else the fused RRF ``score`` for every candidate.
    RRF ranks by leg POSITION, so its scores are compressed (0.031 vs 0.0325 for a
    relevant and an unrelated passage) — the very blindness the rerank tier (R-1)
    exists to fix, and the pool is already ORDERED by it. Reading RRF here let a
    multi-subject document that lands somewhere in every pool (a Q&A workbook)
    look "competitive" for any question, and picked a different "best" passage than
    the one the pool ranks first (T-21 smoke, handoff ``kb-v2-port-s4-anchor``).

    All-or-nothing on purpose: the two scales are never mixed in one comparison (a
    widened/pinned passage appended after the cut carries no rerank score). Tier off
    or degraded ⇒ no rerank key ⇒ RRF, byte-identical to v2 ``a51e47ba``.
    """
    from services.runtime.knowledge.rerank import SCORE_KEY

    pool = list(hits or ())
    try:
        if pool and all(h.get(SCORE_KEY) is not None for h in pool):
            return [float(h[SCORE_KEY]) for h in pool]
        return [float(h.get("score") or 0.0) for h in pool]
    except (TypeError, ValueError):
        return [0.0] * len(pool)


def binds(hits: Sequence[dict[str, Any]], found: Anchor | None) -> bool:
    """Does the thread still own this turn (R-4)?

    ``True`` when the anchor's own evidence is score-competitive with the best
    candidate in the pool (:data:`ANCHOR_SCORE_RATIO`) — the employee is still on
    the subject the thread settled, whatever words they used. ``False`` when the
    pool's best evidence has left the anchor behind, which is what a genuine
    change of subject looks like. "Score" is :func:`relevance` (rerank when the
    tier scored the pool, RRF otherwise).

    Pure function of the pool + the anchor: no question text, no word list, no
    model. That is what makes it work identically with the R-29 rewrite on or off
    (the benchmark runs it off).
    """
    if found is None or not hits:
        return False
    pool = list(hits)
    scores = relevance(pool)
    best = max(scores, default=0.0)
    mine = max((s for h, s in zip(pool, scores) if found.holds(h)), default=0.0)
    if best <= 0.0 or mine <= 0.0:
        return False
    return mine >= ANCHOR_SCORE_RATIO * best


def restrict_to(
    hits: Sequence[dict[str, Any]], found: Anchor, question: str = "",
) -> list[dict[str, Any]]:
    """The pool a bound turn may answer from (R-4) — pure.

    Keeps every candidate from the thread's own DOCUMENT(s) and drops every
    other document, so the look-alike policy that produced #16 cannot be cited,
    cannot leak a figure into the reply and cannot become an ask-back option.
    NARROWING only: this never adds a passage from a document the thread did not
    establish (a document its own text refers to by code counts as established,
    #2883 below) and never widens the ACL (retrieval already applied
    tenant/audience/effectivity in SQL). Call it only when :func:`binds` said yes,
    which also guarantees the result is non-empty.

    R-39 (wave-4 §13.3 round 2): the kept set is the whole anchored document — NOT
    a section/category subset of it (see :data:`MIN_ANCHORED_PASSAGES` for why the
    grain was reverted). On a Q&A workbook that means every admitted sibling row of
    the thread's document stays in the pool, so a sibling-row continuation the
    employee actually asked about is still answerable; the row that answers is
    chosen DOWNSTREAM by the composer + verifier against the whole document, not by
    this function narrowing onto one row. The #16 cross-document look-alike is
    still dropped because it is a DIFFERENT document.

    The :data:`MIN_ANCHORED_PASSAGES` floor is retained as a safety net: with
    document-grain :meth:`Anchor.holds`, ``kept`` is already the full document and
    is below the floor only when the document contributed a single admitted
    passage — in which case there are no same-document siblings to add, so the
    result stays that one passage and the floor can never cross into another
    document (the #16 guarantee). The anchored document's passages come first, in
    the pool's own order, so ``result[0]`` is the anchored document's best passage.

    #2883: a document the anchored document's own passages name by code ("xem văn
    bản GMT-HS-01") is part of the thread's subject and is kept too, AFTER the
    anchored passages (:func:`kb_followup_referral.widen` — one hop, pool-only,
    identifier codes, only when it delegates the asked part of ``question`` — #2894;
    tagged ``referred`` so the case step never offers it as a rival case).
    """
    from .kb_followup_referral import mark, widen

    pool = list(hits or ())
    wide = widen(pool, found, question)
    kept = [hit for hit in pool if found.holds(hit)]
    kept += [mark(hit) for hit in pool if not found.holds(hit) and wide.holds(hit)]
    if len(kept) >= MIN_ANCHORED_PASSAGES:
        return kept
    kept_ids = {id(h) for h in kept}
    siblings = sorted(
        (h for h in pool if id(h) not in kept_ids and found.holds(h)),
        key=lambda h: float(h.get("score") or 0.0), reverse=True)
    for sibling in siblings:
        if len(kept) >= MIN_ANCHORED_PASSAGES:
            break
        kept.append(sibling)
    return kept


def on_topic(
    hits: Sequence[dict[str, Any]], question: str, found: Anchor | None = None,
) -> list[dict[str, Any]]:
    """The admitted pool a NON-binding follow-up may answer from — ``[]`` = refuse.

    This is the second half of R-4's decision. Once :func:`binds` has said the
    thread no longer owns the turn, there are two very different reasons why:

    * the employee moved to a subject the pool genuinely covers ⇒ answer it;
    * the question named nothing the pool can confirm ("còn cái kia?", "vậy thì
      sao") ⇒ there is nothing to anchor to AND nothing to answer from, so the
      turn must say so rather than answer from whatever ranked first.

    **Over the admitted set, not the top passage** (spec ``kb-learning-loop`` R-8,
    RCA 2026-10-29 group H). Before R-8 only the single top passage was asked, which
    made the verdict a RANKING verdict: with the reranker off on CI the top passage
    was routinely an oversized noise chunk, and 6 self-contained questions whose
    answer sat lower in the admitted pool were refused as off-topic. Now every
    admitted passage is asked (its address ``section_path`` counts, the same text
    the lexical ``tsv`` is built over), and the answer is held to what confirmed:

    * a confirming passage of the thread's OWN document ⇒ the thread's document
      (:func:`restrict_to`) — the question is answerable on the settled subject, so
      a look-alike policy ranked above it cannot take the turn (the #16 hazard);
    * the best-scored passage confirms (the pre-R-8 rule), or every confirming
      passage is from ONE document ⇒ the confirming passages LEAD, in pool order,
      and the rest follow: nothing is dropped, but the composer no longer opens on
      a passage that is not about the question. Pure reordering of evidence already
      admitted — it never adds a passage and never widens the ACL;
    * confirming passages from SEVERAL documents, none of them the best-scored ⇒
      refuse. The question's words then fit more than one document and nothing
      ranks one first — typically a qualifier follow-up ("khối văn phòng thì thế
      nào") that two look-alike policies both mention (#16); picking one is a guess.

    Reuses the wave-1 topic gate (:func:`kb_clarify.covers_topic`) rather than a
    second word list, including its posture that a question with NO topic words
    confirms nothing — "fail toward not guessing". No demonstrative/anaphora list
    is needed or wanted: a hand-curated one would be exactly the brittle per-case
    rule rules.md §13 forbids.
    """
    from .kb_clarify_terms import covers_topic, topic_terms  # owner module (T-13)

    terms = topic_terms(question or "")
    pool = list(hits or ())
    if not terms or not pool:
        return []
    confirming = [hit for hit in pool if covers_topic(
        f"{hit.get('section_path') or ''}\n{hit.get('text') or ''}", terms)]
    if not confirming:
        return []
    if found is not None and any(found.holds(hit) for hit in confirming):
        return restrict_to(pool, found, question)
    scores = relevance(pool)
    top = pool[scores.index(max(scores))]  # first maximum = the pool's own order
    documents = {hit.get("document_id") for hit in confirming}
    if not any(hit is top for hit in confirming) and len(documents) > 1:
        return []  # the words fit several documents and none leads: a guess
    ids = {id(hit) for hit in confirming}
    return confirming + [hit for hit in pool if id(hit) not in ids]


def pool_confirms_topic(hits: Sequence[dict[str, Any]], question: str) -> bool:
    """Does ANY admitted candidate cover the question's own topic? (:func:`on_topic`)"""
    return bool(on_topic(hits, question))


# ── R-9 · one question, one outcome ──────────────────────────────────────────


def _normalise(question: str) -> str:
    """Folded, whitespace-collapsed question — the key two asks are compared on.

    Folding is :func:`kb_scope.fold` (the platform's ONE folder), so "Nghỉ phép
    năm?" and "nghi phep nam" are the same ask: typing it again with different
    diacritics must not buy a different outcome.
    """
    from . import kb_scope as scope_mod

    return " ".join(scope_mod.fold(question or "").split())


def pinned_question(
    rows: Sequence[dict[str, Any]], question: str,
) -> str | None:
    """The standalone question this conversation ALREADY resolved ``question`` to.

    Pure and unit-testable. Walks the transcript OLDEST-first and returns the
    first resolution found, so a question asked five times keeps the answer of its
    FIRST ask instead of drifting with the growing history (E-16). The current
    turn's own user row is the last row and has no assistant row after it yet, so
    it cannot match itself.

    ``None`` when this ask is new to the thread, or when the earlier ask needed no
    rewrite (``standalone_question`` NULL) — in that case the raw question is
    already the stable key and there is nothing to pin.
    """
    wanted = _normalise(question)
    if not wanted:
        return None
    rows = list(rows or ())
    for index, row in enumerate(rows[:-1]):
        if row.get("role") != "user":
            continue
        if _normalise(str(row.get("content") or "")) != wanted:
            continue
        reply = rows[index + 1]
        if reply.get("role") != "assistant":
            continue
        earlier = str(reply.get("standalone_question") or "").strip()
        if earlier:
            return earlier
    return None


def pinned(turn: Any) -> Any | None:
    """R-9 — replay the thread's own resolution of this question, or ``None``.

    Returned as a :class:`kb_rewrite.Rewrite` so the caller can use it exactly
    where the R-29 rewrite's result goes, and so ``done.data.standalone_question``
    reports the same line the first ask showed. No model call: this is the
    thread's own, already-validated resolution (it passed
    :func:`kb_rewrite.validate_rewrite` when it was first computed), which is why
    replaying it cannot admit a rewrite the gate would have rejected.

    Also sets ``search_question``, because that is what retrieval and the scope
    protocol run on — pinning the displayed line but searching with a freshly
    rewritten one would defeat the point.
    """
    from . import kb_rewrite as rewrite_mod
    from .kb_query_norm import normalize_query

    earlier = pinned_question(_rows(turn), getattr(turn, "clean_question", ""))
    if not earlier:
        return None
    turn.standalone_question = earlier
    turn.search_question = normalize_query(earlier,
                                           tenant_id=getattr(turn, "tenant_id", None) or None)
    logger.info("kb turn %s: replayed this thread's own resolution of the question",
                getattr(turn, "turn_id", "?"))
    return rewrite_mod.Rewrite(
        question=earlier, standalone_question=earlier,
        outcome=rewrite_mod.OUTCOME_CACHE_HIT,
    )


__all__ = [
    "ANCHOR_SCORE_RATIO", "Anchor", "MIN_ANCHORED_PASSAGES", "anchor",
    "anchor_from_rows", "binds",
    "on_topic", "pinned", "pinned_question", "pool_confirms_topic", "relevance",
    "restrict_to",
]
