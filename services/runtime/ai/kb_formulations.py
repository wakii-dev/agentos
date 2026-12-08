"""The turn's QUESTION FORMULATIONS, and the evidence pool they retrieve (Context).

A follow-up turn has two truthful wordings, and the platform already decided which
one is authoritative — at T1. :func:`kb_answer_router.find_faq_for_turn` offers the
FAQ gate **both** ("the rewrite is a model HYPOTHESIS, so letting it REPLACE the
question bets the turn on the model… Employee's words first"), with the measurement
behind it: the rewrite "grafts the PREVIOUS turn's premise onto a follow-up that
already carried its own subject".

T2 never got the same treatment: the rewrite stage used to overwrite
``turn.search_question`` inline, and from there on the rewrite was the ONLY question
retrieval ever saw. This module closes that asymmetry for the retrieval leg — one
concept ("the turn's formulations"), two readers (T1's FAQ gate, T2's pool) — and
since R-9 (3) it is also the ONE WRITER: ``rewrite_phase`` hands the resolved
wording to :func:`adopt`, and everything in this file set reads it back through
:func:`resolved_question` instead of touching the attribute.

**Measured on CI** (read-only probe in the api pod, golden
``20261017-ci-restore-s200t``, the 14 turns that refused at T2 with
``composer_no_answer``): the expected answer's 4-gram coverage of the admitted pool,
retrieved with the REWRITE vs with BOTH formulations:

====================  ==========  ==========
turn                  rewrite     both
====================  ==========  ==========
``g_multi_000405`` t2 0.00        **1.00**
``g_multi_000196`` t2 0.02        **1.00**
``g_multi_000844`` t1 0.02        **1.00**
``g_multi_000561`` t3 0.10        **0.76**
``g_multi_000160`` t3 0.32        **1.00**
====================  ==========  ==========

i.e. for five of them the rewrite's pool did not contain the answer at all and the
employee's own wording did. The other nine already carried it, so for those the
turn is decided downstream (reported in the stage-1-L3 handoff, not papered over
here).

Why this cannot make an answer WORSE:

* the primary pool is retrieved by the cascade and ORDERED exactly as before, and
  the second formulation's passages are APPENDED — never interleaved, never reordered. The
  evidence gate reads ``hits[0]["score"]`` (the primary's best), so its verdict is
  bit-identical to today's;
* only passages the primary pool did not already hold are added, capped at
  :data:`MAX_SECOND_FORMULATION_HITS`, so the prompt stays bounded;
* retrieval re-applies tenant/audience/effectivity/scope IN SQL for the second
  query too (it goes through the same ``knowledge.search`` tool), so the ACL cannot
  widen;
* nothing is relaxed downstream: scope resolution, the conflict gate, the clarify
  rule and the deterministic verifier all run unchanged on the merged pool.

Cost: ONE extra retrieval query (no model call) and only on a turn whose rewrite
actually differs from what the employee typed — a turn with no rewrite pays nothing.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import kb_scope as scope_mod

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: How many passages the employee's own wording may ADD to the pool.
#:
#: Same posture (and the same number) as
#: :data:`kb_faq_evidence.MAX_PINNED_CHUNKS`: enough to carry the paragraph the
#: other formulation found, small enough that the composer's prompt stays in the
#: shape the verifier and the citation builder were measured on. The primary pool
#: is ``kb_answer.RETRIEVAL_TOP_N`` = 5, so a turn sees at most 8 retrieved
#: passages (plus any FAQ-pinned ones, which were already possible).
MAX_SECOND_FORMULATION_HITS = 3


def asked_question(turn: Any) -> str:
    """What the EMPLOYEE typed, normalised the way retrieval expects it.

    The same expression T1 uses (``normalize_query(turn.clean_question, tenant_id=…)``) so the
    two tiers cannot disagree about "the employee's wording": chat shorthand is
    expanded, nothing else is changed, and no history is grafted on.
    """
    from .kb_query_norm import normalize_query

    return normalize_query(str(getattr(turn, "clean_question", "") or ""),
                           tenant_id=getattr(turn, "tenant_id", None) or None)


def adopt(turn: Any, resolved: str) -> None:
    """Record the R-29 rewrite as the turn's RESOLVED formulation — the ONE writer.

    R-9 (3) "bỏ mutate" lands here. ``rewrite_phase`` used to assign
    ``turn.search_question`` / ``turn.standalone_question`` inline, so every later
    stage silently inherited a model HYPOTHESIS as if it were the question the
    employee asked; the formulations are the source of truth and this module is
    where they are written, so a stage can no longer overwrite the question on its
    own and :func:`resolved_question` is the only way to read one back.

    Two attributes are still SET, and the reason is measured, not convenient:

    ``standalone_question``
        is not an input to any stage — it is the turn's OUTPUT contract. It is
        persisted (``kb_answer_store.insert_assistant_message`` →
        ``kb_message.standalone_question``), emitted as ``done.data`` and the
        ``rewrite`` frame (``kb_answer_frames:252``, ``kb_answer:236``), read back
        by the topic anchor (``kb_followup_topic:146``), scored by the golden
        runner (``kb_golden_run:144``) and rendered by the FE
        (``useKbChat.ts:211``, ``ChatBubble``/``FeedbackDetailDialog``). Dropping
        the assignment would break five consumers and tell the employee nothing
        about how their follow-up was understood.
    ``search_question``
        is the derived PROJECTION of the resolved formulation, kept for the
        consumers that still read the field and live outside this slice's file set
        (measured: ``kb_answer:219-381``, ``kb_answer_progressive:136,181``,
        ``kb_answer_frames:290,342,440``, ``kb_evidence_admit:243``, plus the
        SECOND writer ``kb_followup_topic:300-301``). It is written in exactly ONE
        place now, from the formulation, which is what makes removing the field a
        change to this function plus those six modules — see OQ-T13-1 (T-15/T-16).

    Normalisation is retrieval's own (:func:`kb_query_norm.normalize_query`), as
    before, so what the lexical leg receives is byte-identical.
    """
    from .kb_query_norm import normalize_query

    turn.standalone_question = resolved
    turn.search_question = normalize_query(resolved,
                                           tenant_id=getattr(turn, "tenant_id", None) or None)


def resolved_question(turn: Any) -> str:
    """The turn's RESOLVED formulation: the rewrite when there is one, else the
    employee's own normalised question.

    The one reader for "which question did this turn actually run on". Every
    consumer inside this module's file set goes through it instead of reading the
    attribute, so the carrier can change in one place (OQ-T13-1).
    """
    return str(getattr(turn, "search_question", "") or "")


def formulations(turn: Any) -> tuple[str, ...]:
    """The turn's truthful wordings, most SEARCHABLE first, de-duplicated.

    Order is deliberate and is the opposite of T1's: the resolved question leads
    because retrieval and the scope dictionary are lexical and need the full
    subject (that is why the rewrite exists), while T1 leads with the employee's
    words because it serves curated prose verbatim. Both readers see both.

    One entry when the rewrite left the question alone — the common case, which is
    what keeps this free for first turns and self-contained questions.
    """
    resolved = resolved_question(turn).strip()
    asked = asked_question(turn).strip()
    out: list[str] = []
    seen: set[str] = set()
    for text in (resolved, asked):
        if not text:
            continue
        key = " ".join(scope_mod.fold(text).split())
        if key in seen:
            continue
        seen.add(key)
        out.append(text)
    return tuple(out)


def append_new(
    primary: Sequence[dict[str, Any]], extra: Sequence[dict[str, Any]], *,
    limit: int = MAX_SECOND_FORMULATION_HITS,
) -> list[dict[str, Any]]:
    """``primary`` unchanged, then up to ``limit`` passages it did not hold (pure).

    De-duplicated by ``chunk_id``. A passage both formulations found keeps the
    PRIMARY query's measurements (score / ranks) — the evidence gate and every log
    line must keep reading a number retrieval actually produced for the question
    the turn ran on.

    One exception, merged from v3 TD-0341 (kb-v2-port R-4): LEXICAL SUPPORT found by
    either wording is kept. When the primary copy has no ``fts_rank`` and the other
    wording's copy does, the primary hit (a copy — the input is never mutated) takes
    that ``fts_rank``/``fts_score``. Its ``score`` and order are untouched, so the
    evidence gate's verdict is unchanged; only admission
    (:mod:`kb_evidence_admit`, monotone) may now keep a passage the employee's own
    words support lexically instead of dropping it as ``no_lexical_support``.
    """
    out = list(primary)
    if not extra or limit <= 0:
        return out
    known = {int(h["chunk_id"]) for h in out if h.get("chunk_id") is not None}
    by_id = {int(h["chunk_id"]): i for i, h in enumerate(out) if h.get("chunk_id") is not None}
    added = 0
    for hit in extra:
        if hit.get("chunk_id") is None:
            continue
        chunk_id = int(hit["chunk_id"])
        if chunk_id in known:
            i = by_id.get(chunk_id)
            if (i is not None and out[i].get("fts_rank") is None
                    and hit.get("fts_rank") is not None):
                out[i] = {**out[i], "fts_rank": hit["fts_rank"],
                          "fts_score": hit.get("fts_score")}
            continue
        known.add(chunk_id)
        out.append(hit)
        added += 1
        if added >= limit:
            break
    return out


def _search(turn: Any, requested: Any, question: str, *, top_n: int) -> list[dict[str, Any]]:
    """Hybrid retrieval through the ``knowledge.search`` TOOL (R-11) — the one door
    the chatbot and MCP share, so the ACL and lifecycle filters cannot diverge.

    Scope filter is R-3's ancestor chain, from the same door the primary query uses
    (:func:`kb_topic_closure.retrieval_scope_ids`): the second formulation must not
    search a NARROWER applicability than the first, or the widening would depend on
    which wording found the passage.
    """
    from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

    from . import kb_topic_closure as closure

    principal = KbPrincipal(
        tenant_id=turn.tenant_id, groups=tuple(turn.groups), roles=tuple(turn.roles),
    )
    return knowledge_search(
        principal=principal, conn=turn.conn, query=question,
        scope_ids=closure.retrieval_scope_ids(turn, requested), top_n=top_n,
    )


def widen(
    turn: Any, requested: Any, hits: Sequence[dict[str, Any]], *, top_n: int,
) -> list[dict[str, Any]]:
    """``hits`` plus the passages the EMPLOYEE's own wording finds (R-3/R-7).

    ``hits`` is the primary pool the cascade already retrieved on
    ``turn.search_question``; it is returned UNCHANGED and in its own order when the
    rewrite left the question alone — the common case, which pays nothing (no second
    query, no extra embedding).

    Called from :func:`kb_answer_stages.retrieve`, which keeps the primary call so
    the cascade still shows which question the turn searches on (R-7's seam).
    """
    found = formulations(turn)
    pool = list(hits)
    for other in found[1:]:
        extra = _search(turn, requested, other, top_n=top_n)
        widened = append_new(pool, extra)
        if len(widened) != len(pool):
            logger.info(
                "kb turn %s: the employee's own wording added %d passage(s) the "
                "rewrite's pool did not hold", getattr(turn, "turn_id", "?"),
                len(widened) - len(pool))
        pool = widened
    return pool


__all__ = [
    "MAX_SECOND_FORMULATION_HITS", "adopt", "append_new", "asked_question",
    "formulations", "resolved_question", "widen",
]
