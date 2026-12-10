"""Which retrieved passages may serve as EVIDENCE for one turn (R-2, wave 2).

ONE door — :func:`candidates` — between retrieval and every gate that follows it,
so the question "is this passage allowed to ground an answer?" is decided in a
single place for the chatbot and for MCP. Spec ``kb-quality-wave-2`` §Design D-1.

**The defect (N2 / E-6).** The admission rule used to be one line in the cascade::

    supported = [h for h in hits if h.get("fts_rank") is not None or h.get("faq_pinned")]

i.e. a passage counted as evidence only if the LEXICAL leg had returned it. On the
real CI log that threw away the **rank-1 hit** of 8 turns: they refused with
``no_lexical_support`` while carrying ``top_score = 1/61`` — ``1/(RRF_K + 1)``,
the signature of "ranked first by one leg and nothing else". The vector leg had
found the right passage and the gate dropped it because the employee had not used
the document's own words (a paraphrase, a synonym, no diacritics).

**Why widening here is safe** (R-2, and why it is not a verifier concession): the
deterministic verifier downstream still has to prove every sentence against a
cited chunk, and the scope/conflict gates still run unchanged. Admission decides
what the composer may LOOK at, not what it may claim. Dropping a passage the
vector leg ranked first, on the other hand, is unrecoverable — no later stage can
put it back.

**Why the widening is BOUNDED.** The vector leg always returns its whole top-k,
so admitting vector-only hits without a bar would make every unanswerable
question look answerable and pay for a composer call — losing the ADR-0048 cost
property (``llm_calls_on_refusals = 0``). Three hard caps, all documented
constants in this module and all asserted by ``test_kb_evidence_admit.py``:
rank (:data:`VECTOR_ONLY_MAX_RANK`), count (:data:`VECTOR_ONLY_MAX_KEPT`) and
similarity (:data:`VECTOR_ONLY_MIN_SIMILARITY`).

The rule is MONOTONE: every hit the old rule admitted is still admitted, so this
can only ever add evidence (pinned by
``test_kb_evidence_admit.py::test_admission_never_drops_a_lexically_supported_hit``).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Sequence

from . import kb_followup_topic as followup

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Evidence gate (R-15) — the DEGRADE implementation, used whenever no decision
#: model is deployed (``LLM_DECISION_ENABLED`` unset — the default; spec T-13,
#: OQ-12/OQ-13). An RRF score of ``1/(k+rank)`` means "best rank seen in any
#: leg", so requiring ``>= 1/(RRF_K + MAX_EVIDENCE_RANK)`` accepts a chunk that
#: ranked top-10 in at least one leg and refuses the tail of the candidate pool.
#: Intentionally a WEAK gate: weak here is safe because the verifier still has to
#: prove every claim, whereas a strong heuristic would refuse answerable
#: questions. :mod:`kb_evidence_gate` picks between this and the decision model.
#:
#: Lives here (with :func:`min_rrf_score`) because it IS an admission threshold;
#: :mod:`kb_answer` re-exports both so the monkeypatch seam used by
#: ``test_kb_evidence_gate`` / ``test_kb_answer_cascade`` is unchanged.
MAX_EVIDENCE_RANK = 10

#: How far down the VECTOR leg a passage may sit and still be admitted without
#: lexical support. All 8 turns of E-6 lost a hit at vector rank 1; allowing the
#: first three covers the near neighbours of a paraphrase without letting the
#: tail of the top-k in.
VECTOR_ONLY_MAX_RANK = 3

#: Hard cap (R-2 "trần cứng") on how many vector-only passages one turn may
#: admit, whatever the pool looks like.
VECTOR_ONLY_MAX_KEPT = 2

#: A vector-only passage must also be this similar to the question (cosine, the
#: ``1 - (embedding <=> qvec)`` the vector leg returns as ``vector_score``).
#:
#: Rank alone is not enough: the leg returns its top-k by construction, so the
#: rank-1 of an unanswerable question is whatever happened to be least far away.
#: The bar is the magnitude the platform already treats as "this vector match is
#: meaningful" for the SAME embedding model (``kb_answer_router.TAU_INTENT`` 0.82
#: for intents, ``TAU_FAQ`` 0.88 for FAQs); it is kept as its own constant rather
#: than imported so retuning intent routing cannot silently move the evidence bar.
#:
#: Error direction is safe: too HIGH admits fewer passages and degrades to
#: today's behaviour, never to a wrong answer.
#:
#: ⚠ Calibrated on the platform's existing bars, NOT yet on this corpus. The
#: benchmark lane cannot calibrate it (see :data:`SEMANTIC_BACKENDS`), so the
#: real-embedding lane must re-measure it at stage 5 (spec §7.1, stage-1-B
#: handoff §4).
VECTOR_ONLY_MIN_SIMILARITY = 0.82

#: Embedding backends whose ``vector_score`` is a REAL semantic similarity.
#:
#: The ``mock`` backend is hash-based and documented "not semantic"
#: (``knowledge.embedding.MockEmbeddingProvider``). Measured 2026-10-16: it
#: returns cosine **0.71–0.81 for completely UNRELATED text**, because every
#: component is a byte in ``[0, 1]`` and two non-negative vectors are never
#: orthogonal — the provider's "near-orthogonal noise" docstring does not hold.
#: A similarity bar is therefore undefined on that lane: no threshold separates
#: "relevant" from "unrelated".
#:
#: So a vector-only passage scored by a non-semantic backend carries no usable
#: evidence and is treated exactly like a hit with no ``vector_score`` at all —
#: NOT admitted. This keeps the hermetic lane bit-for-bit today's behaviour
#: (ADR-0048's ``llm_calls_on_refusals = 0`` cost property is preserved, since an
#: unanswerable question would otherwise reach the composer on hash noise) and
#: makes R-2's gain a real-embedding measurement, exactly like the rerank gain.
SEMANTIC_BACKENDS = frozenset({"local"})

#: No passage in the pool may ground an answer (the pre-wave-2 reason code, kept
#: so the backlog's existing rows stay comparable).
REASON_NO_LEXICAL_SUPPORT = "no_lexical_support"

#: R-4 — the pool held evidence, but none of it was on the thread's subject and
#: the question named no subject of its own. Refusing is the fail-loud branch;
#: answering from the look-alike document is the silent-wrong one.
REASON_OFF_TOPIC_FOLLOWUP = "followup_off_topic"


def min_rrf_score() -> float:
    """Evidence-gate threshold, derived from the retrieval module's RRF constant
    so the two can never drift apart."""
    from services.runtime.knowledge.hybrid import RRF_K

    return 1.0 / (RRF_K + MAX_EVIDENCE_RANK)


@dataclass(frozen=True)
class Candidates:
    """Outcome of the gate: the pool to carry on with, or why the turn stops.

    ``reason`` is a ``kb_unanswered`` reason code (``None`` = carry on). The
    caller owns the refusal FRAME — this module owns the decision, so a new gate
    rule cannot forget to log a backlog row or pick its own copy.
    """

    hits: list[dict[str, Any]]
    reason: str | None = None


def admit(hits: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """R-2 — the passages allowed to ground an answer, in the pool's own order.

    Always admitted:

    * ``fts_rank is not None`` — the lexical leg returned it (min-should-match);
    * ``faq_pinned`` — support a HUMAN signed off (``kb_faq_evidence.pinned_hits``).

    Additionally admitted, bounded by the three caps above: a passage the VECTOR
    leg ranked near the top and judged genuinely similar, which is the hit E-6
    showed the old rule threw away.

    Pure function (no DB, no turn): the whole rule is testable from a list of
    dicts, which is what makes ``vector_only_top_hit_is_admitted`` a real
    red-when-removed test rather than an end-to-end approximation.
    """
    out: list[dict[str, Any]] = []
    semantic = semantic_vectors()
    vector_only = 0
    for hit in hits or ():
        if hit.get("fts_rank") is not None or hit.get("faq_pinned"):
            out.append(hit)
            continue
        if not semantic or vector_only >= VECTOR_ONLY_MAX_KEPT:
            continue
        if not _vector_only_admissible(hit):
            continue
        vector_only += 1
        out.append(hit)
        logger.info("kb evidence: admitted a vector-only passage (chunk=%s rank=%s)",
                    hit.get("chunk_id"), hit.get("vector_rank"))
    return out


def semantic_vectors() -> bool:
    """Is the configured embedding backend's similarity meaningful?

    Read through the ONE config accessor (``services.api.config``), never a
    scattered env read (rules.md §6.3). Fail-safe: if the backend cannot be
    determined, no widening happens.
    """
    try:
        from services.api.config import get_embedding_backend

        return str(get_embedding_backend()) in SEMANTIC_BACKENDS
    except Exception:  # noqa: BLE001 — unknown backend ⇒ no widening (fail-safe)
        logger.debug("kb evidence: embedding backend unknown; vector-only "
                     "admission stays off", exc_info=True)
        return False


def _vector_only_admissible(hit: dict[str, Any]) -> bool:
    """Does one unsupported passage clear the rank AND similarity caps?"""
    try:
        rank = int(hit.get("vector_rank"))
        score = float(hit.get("vector_score"))
    except (TypeError, ValueError):
        return False  # no vector rank/score reported ⇒ never admitted
    return 1 <= rank <= VECTOR_ONLY_MAX_RANK and score >= VECTOR_ONLY_MIN_SIMILARITY


def candidates(
    turn: Any, hits: Sequence[dict[str, Any]], *, picked: bool = False,
) -> Candidates:
    """The ONE admission door: what this turn may answer from.

    Order matters and is the point of having one door:

    1. **R-2 admission** — which passages count as evidence at all.
    2. **R-4 anchoring** — of those, which are on the thread's own subject
       (:mod:`kb_followup_topic`). A follow-up may not be answered from a
       document the thread never established.

    R-4's two branches, both red-when-removed in ``test_kb_followup_topic.py``:

    * the thread's document is still competitive ⇒ **narrow** to it (#16: turn 3
      answers from the fuel-rotation policy, never from the look-alike);
    * it is not, and the pool's best candidate is not on the question's own
      topic either ("còn cái kia?") ⇒ **refuse**. Answering from whatever ranked
      first is the silent-wrong this requirement exists to stop.

    Anything else — a first turn, a thread that genuinely moved on, a question
    that stands alone — is handed back UNCHANGED, so the common path behaves
    exactly as it does today.

    An EMPTY pool is handed back without a reason: "retrieval returned nothing" is
    the caller's own branch (scope resolution reports ``STATUS_NO_EVIDENCE``), and
    reporting it here would file two backlog rows for one turn.
    """
    pool = list(hits or ())
    if not pool:
        return Candidates([], None)
    admitted = admit(pool)
    if not admitted:
        return Candidates([], REASON_NO_LEXICAL_SUPPORT)
    if picked:
        # #3003: a button press chose its case; the thread's earlier answer must not
        # anchor the pool to the OTHER case. ``pick_evidence`` narrows to the press.
        return Candidates(admitted, None)
    found = followup.anchor(turn)
    if found is None:
        return Candidates(admitted, None)
    if followup.binds(admitted, found):
        kept = followup.restrict_to(admitted, found,
                                    getattr(turn, "search_question", "") or "")
        if len(kept) != len(admitted):
            logger.info(
                "kb turn %s: follow-up anchored to document(s) %s (%d/%d passages)",
                getattr(turn, "turn_id", "?"), sorted(found.document_ids),
                len(kept), len(admitted))
        return Candidates(kept, None)
    kept = followup.on_topic(admitted, getattr(turn, "search_question", ""), found)
    if not kept:  # R-8: judged over the admitted set, not its top passage
        logger.info("kb turn %s: topic-less follow-up with no evidence on the "
                    "thread's subject — refusing instead of answering elsewhere",
                    getattr(turn, "turn_id", "?"))
        return Candidates([], REASON_OFF_TOPIC_FOLLOWUP)
    return Candidates(kept, None)


__all__ = [
    "MAX_EVIDENCE_RANK", "REASON_NO_LEXICAL_SUPPORT", "REASON_OFF_TOPIC_FOLLOWUP",
    "SEMANTIC_BACKENDS", "VECTOR_ONLY_MAX_KEPT", "VECTOR_ONLY_MAX_RANK",
    "VECTOR_ONLY_MIN_SIMILARITY",
    "Candidates", "admit", "candidates", "min_rrf_score", "semantic_vectors",
]
