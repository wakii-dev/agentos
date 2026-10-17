"""S2 — T0 router: kNN over ``intent_example`` with RBAC applied IN THE SQL.

Generalises ``ai/kb_answer_router.route_intent`` from a closed 5-label set to the
open grammar of :mod:`.labels`, and adds the two things the v2 router cannot do:

1. **RBAC before similarity.** The allowed label set (S1, :mod:`.context`) is
   bound into the query as ``label = ANY(%(labels)s)`` together with
   ``(owner_sub IS NULL OR owner_sub = %(sub)s)``. A label the caller may not use
   never gets a score — it is not filtered out after ranking, it is never ranked.
   Filtering afterwards would leak through every path that reports candidates
   (clarify options, ``intent_event.t0_top``, the eval's ``rbac_leak`` metric).
2. **Escalate instead of guessing.** Where v2 fell back to ``policy_question``
   whenever the top score was low, this returns a DECISION — ``route``, ``t1``
   (ask the decision tier) or ``fallback`` — and the gateway acts on it.

``DISTINCT ON (label)`` is kept from v2 and is load-bearing: the corpus is
imbalanced by construction (``kb:*`` grows with the document corpus while a new
workflow has a handful of paraphrases), so a global ``LIMIT k`` would return
mostly KB rows and leave the minority labels with NO score at all. Scoring the
BEST neighbour per label keeps every label comparable.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Sequence

from .config import IntentSettings
from .labels import END_TURN_LABELS, FALLBACK_LABEL, is_effectful_prefix

#: Best neighbour PER LABEL, restricted to the labels this caller may use and to
#: rows that are either tenant-wide (``owner_sub IS NULL``) or the caller's own.
_INTENT_SQL = """
    SELECT DISTINCT ON (label) label,
           1 - (embedding <=> %(qvec)s::vector) AS sim,
           source_ref,
           origin
    FROM intent_example
    WHERE tenant_id = %(tenant)s
      AND embedding IS NOT NULL
      AND label = ANY(%(labels)s::text[])
      AND (owner_sub IS NULL OR owner_sub = %(sub)s)
    ORDER BY label, embedding <=> %(qvec)s::vector, id
"""

#: Decisions this tier can reach. ``t1`` is a REQUEST for the decision tier, not
#: an answer — the gateway owns what happens next (SDD 3.5 S3).
DECISION_ROUTE = "route"
DECISION_T1 = "t1"
DECISION_FALLBACK = "fallback"


@dataclass(frozen=True)
class Candidate:
    """One scored label."""

    label: str
    sim: float
    source_ref: str | None = None
    origin: str = "seed"


@dataclass(frozen=True)
class RouterDecision:
    """T0 output. ``label`` is the best candidate even when ``decision`` is not
    ``route`` — the gateway needs it for the clarify options and the audit row."""

    decision: str
    label: str
    score: float
    margin: float
    top: tuple[Candidate, ...] = ()
    #: why T0 did not route on its own (audit + eval grouping); "" when it did.
    reason: str = ""


def _vector_literal(vector: Sequence[float]) -> str:
    """pgvector text literal. Same helper as the KB router (kept local so the
    two modules do not grow an import cycle through ``kb_answer_router``)."""
    return "[" + ",".join(str(float(v)) for v in vector) + "]"


def embed(text: str) -> list[float]:
    """Embed a user turn with the ``query`` instruction prefix.

    Delegates to the ONE embedding path (``knowledge.ingest._embed_text`` via
    ``kb_answer_router.embed_question``): the corpus in ``intent_example`` and
    the query MUST come from the same model/prefix convention or cosine is
    meaningless (§6.4 — one reader, one embedder).
    """
    from services.runtime.ai.kb_answer_router import embed_question

    return embed_question(text)


def knn(
    conn: Any, *, tenant_id: str, query_vector: Sequence[float],
    labels: Sequence[str], owner_sub: str, top_k: int,
) -> tuple[Candidate, ...]:
    """Best neighbour per ALLOWED label, strongest first, truncated to ``top_k``.

    Returns ``()`` when the caller has no labels (a principal with nothing they
    may run is a legitimate state, not an error) — the gateway then falls back.
    """
    allowed = [str(label) for label in labels if label]
    if not allowed:
        return ()
    started = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(_INTENT_SQL, {
            "tenant": tenant_id,
            "qvec": _vector_literal(query_vector),
            "labels": allowed,
            "sub": owner_sub,
        })
        rows = list(cur.fetchall())
    from .metrics import observe

    observe("t0_knn", time.perf_counter() - started)
    scored = [
        Candidate(label=str(row["label"]), sim=float(row["sim"]),
                  source_ref=row["source_ref"],
                  origin=str(row["origin"] or "seed"))
        for row in rows
    ]
    # Deterministic order: similarity desc, then label asc so equal scores never
    # depend on the planner's row order (the eval must be reproducible).
    scored.sort(key=lambda c: (-c.sim, c.label))
    return tuple(scored[: max(1, int(top_k))])


def decide(
    top: Sequence[Candidate], settings: IntentSettings, *, question: str = "",
) -> RouterDecision:
    """Pure T0 decision over scored candidates (no DB, no LLM, no clock).

    Rules, in order:
      * nothing scored, or top < ``tau_route`` ⇒ ``fallback`` to the KB cascade —
        the safe direction (its evidence gate can still refuse);
      * top1 − top2 < ``margin_clarify`` ⇒ ``t1``: two labels are too close to
        separate by cosine, which is exactly where the decision tier earns its
        cost (SDD 3.5 S3);
      * an END-TURN label below ``tau_short_circuit`` ⇒ ``fallback``: these
        labels end the turn with a canned reply, so a false hit REFUSES an
        answerable question (measured on the v2 router: tau alone short-circuited
        24.4% of real policy questions, tau+margin 1.6%);
      * an effectful label on a turn that ASKS HOW something works ⇒ ``t1``:
        "log nghỉ phép ở đâu" and "log nghỉ phép giúp em" share every content
        word, so the embedding cannot separate the two MOODS — the deterministic
        marker set says they differ, and T1 arbitrates;
      * otherwise ⇒ ``route``.
    """
    if not top:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, 0.0, 0.0, (),
                              "no_candidate")
    best = top[0]
    runner_up = top[1].sim if len(top) > 1 else -1.0
    margin = best.sim - runner_up
    if best.sim < settings.tau_route:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, best.sim,
                              margin, tuple(top), "below_tau_route")
    if margin < settings.margin_clarify:
        return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                              tuple(top), "ambiguous")
    if best.label in END_TURN_LABELS and best.sim < settings.tau_short_circuit:
        return RouterDecision(DECISION_FALLBACK, FALLBACK_LABEL, best.sim,
                              margin, tuple(top), "short_circuit_guard")
    if question and is_effectful_prefix(best.label) and asks_how(question):
        return RouterDecision(DECISION_T1, best.label, best.sim, margin,
                              tuple(top), "mood_conflict")
    return RouterDecision(DECISION_ROUTE, best.label, best.sim, margin,
                          tuple(top))


def asks_how(question: str) -> bool:
    """``True`` when the turn asks HOW/WHERE/WHEN something works.

    Reuses the deterministic, diacritic-folded marker set already measured and
    tuned on real HR turns (``kb_answer_router.asks_for_information``) rather
    than growing a second copy that would drift from it (§6.4).
    """
    from services.runtime.ai.kb_answer_router import asks_for_information

    return asks_for_information(question)


__all__ = [
    "DECISION_FALLBACK", "DECISION_ROUTE", "DECISION_T1", "Candidate",
    "RouterDecision", "asks_how", "decide", "embed", "knn",
]
