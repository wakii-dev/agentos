"""May this FAQ GROUND an answer? — decoupled from "may it BE the answer" (R-3).

D-4 (``kb-faq-as-evidence``) already says a merely RELATED published FAQ should stop
being the answer and become the *grounds* for one: its source section is pinned into
the T2 pool, the composer writes in the asker's own shape, and the deterministic
verifier proves every figure. But that detour is only reachable **through the T1
admission gate**: :func:`kb_answer_router.find_faq` returns ``None`` whenever
:func:`~kb_answer_router.faq_hit_is_unambiguous` fails, so
:func:`kb_faq_evidence.remember` is never called and the FAQ contributes *nothing*
— not even its location.

That is the wrong layer for that gate, and the gate's own documentation says why it
exists: "a T1 answer is served VERBATIM with no verifier after it, so a near-miss is
a silent-wrong answer". Both halves of it — the ``FAQ_MARGIN`` tie-break and the
``FAQ_MIN_OVERLAP`` Jaccard bar — were measured against *verbatim precision*
(TD-0323), never against "may this section be LOOKED AT". Using a FAQ as evidence
carries none of that risk: the composer still has to find the answer in the text,
the verifier still has to prove every claim against a cited chunk, and
``faq_pinned`` keeps the provenance visible in every log and citation.

**Measured on CI** (read-only probe in the api pod, golden
``20261017-ci-restore-s200t``; "answer-match" = 4-gram coverage of the expected
answer by the FAQ's own approved answer, so 1.00 = this is the right FAQ):

====================  =========  ======  =========  ==================  ==============
turn                  FAQ        sim     margin     gate_unambiguous    answer-match
====================  =========  ======  =========  ==================  ==============
``g_multi_000405`` t2 2466       0.876   0.008      **False**           **1.00**
``g_multi_000712`` t2 2600       0.891   0.003      **False**           **1.00**
``g_multi_000019`` t1 2577       0.899   0.034      **False** (ov 0.22) **1.00**
====================  =========  ======  =========  ==================  ==============

Three turns whose answer a human had already approved, dropped by a tie-break
designed for a different decision. For ``g_multi_000405`` t2 the pinned section is
the ONLY route to it: that turn's retrieved pool covers 0.00 of the expected answer,
the pin covers 1.00.

**No threshold is lowered** (rules.md §13.3). The verbatim path is byte-identical:
``t1_faq`` still asks for a gated hit first and still requires
:data:`kb_faq_evidence.TAU_FAQ_NEAR_EXACT` on top of it. ``TAU_FAQ`` — "a published
FAQ matched this question" — is the ONE bar on the grounding path, unchanged; what
changes is that losing a tie-break no longer destroys the evidence.

Residual risk, and why it is the acceptable direction: when two FAQs sit within
``FAQ_MARGIN`` of each other, the section pinned may be the runner-up's subject. The
composer then finds no answer in it and the turn refuses exactly as it does today —
a latency cost, not a wrong answer — because nothing downstream is relaxed.
"""
from __future__ import annotations

import logging
from typing import Any, Sequence

from . import kb_answer_router as router
from . import kb_faq_evidence as faq_evidence
from . import kb_formulations as formulations

logger = logging.getLogger("agentos.runtime.ai.kb_answer")


def turn_formulations(
    turn: Any, query_vector: Sequence[float],
) -> tuple[tuple[str, Sequence[float] | None], ...]:
    """``(question, vector)`` pairs for the FAQ legs — EMPLOYEE's wording first.

    Precedence is T1's, not retrieval's (see
    :func:`kb_answer_router.find_faq_for_turn`): their wording is the ground truth
    of what was asked, and it is also what the CI probe measured as the formulation
    that finds the RIGHT FAQ (``g_multi_000405`` t2: own wording → the FAQ whose
    answer matches, rewrite → a different one).

    The vectors are built ONCE here and reused by both the verbatim and the
    grounding lookup, so asking the second question costs no extra embedding.
    """
    asked = formulations.asked_question(turn)
    resolved = formulations.resolved_question(turn)
    if not asked or asked == resolved:
        return ((resolved or asked, query_vector),)
    return ((asked, router.embed_question(asked)), (resolved, query_vector))


def faq_for_turn(
    turn: Any, query_vector: Sequence[float], *, scope_ids: Sequence[int] | None,
) -> router.FaqHit | None:
    """The FAQ that may answer VERBATIM, or ``None`` — parking those that may GROUND.

    Two kinds of lookup over the SAME statement, thresholds and row parsing (one
    SQL, one ``FaqHit`` shape — :mod:`kb_faq_sql`):

    1. the UNCHANGED T1 gate, offered every formulation in priority order. A hit is
       returned to the caller, which still applies the near-exact bar before serving
       anything verbatim;
    2. only if that found nothing: the same lookup with the WHICH-of-two tie-break
       off and the RELEVANCE bar still on (``faq_hit_is_relevant``), asked **once
       per formulation** so each truthful wording may contribute its own FAQ. Every
       hit is remembered as grounds (:func:`kb_faq_evidence.remember`, which caps
       the turn at :data:`kb_faq_evidence.MAX_PINNED_FAQ` and de-duplicates), so
       ``kb_answer_stages.retrieve`` pins their source sections into the T2 pool.
       The function still returns ``None`` — such a FAQ may never be the answer.

    Why per-formulation and not one call (R-2 multi-FAQ pinning): :func:`turn_formulations`
    puts the employee's wording first and :func:`router.find_faq_for_turn` stops at
    the FIRST acceptance, so a single call can only ever yield ONE grounding FAQ —
    and the measured case in this module's CI table is exactly the one where the two
    wordings match DIFFERENT FAQs (own wording → the FAQ whose answer matches,
    rewrite → another). Cost is bounded by the formulation count: one query on a
    turn with no rewrite (byte-identical to before), at most two on a rewritten one.

    A FAQ with no source section cannot contribute evidence (``pinned_hits`` would
    return nothing), so it is not remembered: the turn keeps the state it would
    have had, rather than a pin that silently does nothing.
    """
    pairs = turn_formulations(turn, query_vector)
    hit = router.find_faq_for_turn(
        turn.conn, turn.tenant_id, formulations=pairs,
        groups=turn.groups, roles=turn.roles, scope_ids=scope_ids,
        turn=turn)  # kb-learning-loop R-1: trace the nearest FAQs
    if hit is not None:
        return hit
    for pair in pairs:
        grounds = router.find_faq_for_turn(
            turn.conn, turn.tenant_id, formulations=(pair,),
            groups=turn.groups, roles=turn.roles, scope_ids=scope_ids,
            for_grounding=True)
        if grounds is None or grounds.section_id is None \
                or grounds.document_id is None:
            continue
        faq_evidence.remember(turn, grounds)
        logger.info(
            "kb turn %s: FAQ %s matched but lost the T1 tie-break — pinning its "
            "source section as T2 evidence instead",
            getattr(turn, "turn_id", "?"), grounds.id)
    return None


__all__ = ["faq_for_turn", "turn_formulations"]
