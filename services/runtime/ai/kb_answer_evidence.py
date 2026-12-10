"""Evidence half of the KB cascade: admission → … → T2, each stage traced (T-1).

Split out of :mod:`kb_answer` (500-LOC budget) when the cascade became a traced stage
pipeline (spec ``kb-learning-loop`` T-1). The ORDER below is unchanged from the
former ``kb_answer._turn_body`` tail; what is new is that every stage runs inside
``trace.stage(NAME)`` and every terminal decision goes through
:func:`stop_refuse` / ``trace.stop`` BEFORE the frame door, so the turn's
:class:`~kb_turn_trace.TurnTrace` is complete when ``kb_answer_frames.refuse``
writes the ``kb_unanswered`` row (the T-2 contract).

======================  ==========================================================
``admission``           R-2 admission + R-4 follow-up anchoring (one door)
``section_pick``        R-31 — the user picked a case: that case's evidence only
``scope_resolution``    ADR-0054 grouping of the candidates into a scope
``evidence_gate``       R-15 decision tier / deterministic RRF verdict (+ #19 topics)
``branch``              R-31 + R-1/R-2/R-9 — narrow to a named case or ask back
``conflict``            R-25 — an open ``kb_conflict`` on the basis ⇒ refuse
``compose``             R-31 table plan, then T2 (:func:`kb_answer_stages.compose`)
======================  ==========================================================
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from services.runtime.knowledge import conflict_gate

from . import kb_answer_prompt as copy
from . import kb_answer_stages as stages
from . import kb_branch
from . import kb_branch_family as family
from . import kb_clarify as clarify
from . import kb_clarify_terms as qterms
from . import kb_contact
from . import kb_evidence_admit as admit
from . import kb_evidence_gate as evidence_gate
from . import kb_followup_referral as referral
from . import kb_scope as scope_mod
from . import kb_table_detect
from . import kb_turn_trace as trace_mod
from .kb_answer_frames import (
    TIER_GATE,
    VERDICT_ABSTAINED,
    KbTurn,
    needs_clarify_frame,
    needs_scope_frame,
    refuse,
)

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

REASON_NO_HITS = "no_retrieval_hits"
REASON_WEAK_EVIDENCE = "evidence_below_threshold"
#: R-25 — the retrieved evidence is covered by an OPEN ``kb_conflict``.
REASON_OPEN_CONFLICT = conflict_gate.REASON_OPEN_CONFLICT
#: The user picked a section whose passages are not in the candidate pool (or an
#: id they cannot see) — refuse, never fall back to the whole scope.
REASON_SECTION_NO_EVIDENCE = "section_no_evidence"


#: Admitted passages read as "the top of the pool" by :func:`coverage` (the T2 prose
#: pool is 5; the composer reads the first few most closely).
COVERAGE_TOP_K = 3


def resolve_scope(
    hits: Sequence[dict[str, Any]], *, requested: Any, visible: Any,
) -> tuple[Any, list[dict[str, Any]]]:
    """Scope resolution + the ADR-0068 containment cut, on the NON-referred hits.

    #2894: a referred passage (:mod:`kb_followup_referral`) is the anchored
    document's continuation — it never elects a scope (a sibling scope would ask
    back) and a containment cut never leaves it as the only evidence. Retrieval
    already applied the ACL to it, so it is appended after the cut unchanged.
    """
    cases, referred = referral.own(hits)
    resolution = scope_mod.resolve_from_candidates(cases, requested=requested, visible=visible)
    return resolution, [*scope_mod.restrict_to_containing_scope(cases, resolution), *referred]

def _passage_words(hit: dict[str, Any]) -> set[str]:
    """Folded words a passage offers the question: its text, heading and title (the
    composer is shown all three). Through :func:`kb_clarify_terms.passage_words` —
    the one definition, shared with the ask-back's coverage rule (#2839)."""
    return qterms.passage_words(
        *(str(hit.get(k) or "") for k in ("text", "section_path", "title")))


def _table_like(hit: dict[str, Any]) -> bool:
    """A spreadsheet row (the producer's row heading) or a markdown pipe table."""
    if qterms.is_row(str(hit.get("section_path") or "")):
        return True
    lines = str(hit.get("text") or "").splitlines()
    return sum(1 for ln in lines if ln.lstrip().startswith("|")) >= 2


def coverage(question: str, admitted: Sequence[dict[str, Any]],
             pool: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """R-2 evidence-coverage features: COUNTS and RATIOS only, never a word.

    ``terms`` are the question's topic words (:func:`kb_clarify_terms.topic_terms`, folded,
    question words removed). ``topk_terms`` = how many occur in the first
    :data:`COVERAGE_TOP_K` admitted passages together; ``best_ratio`` = the best single
    admitted passage's share; ``pool_terms`` = how many occur anywhere in the
    retrieved pool (admitted or not) — "the words are in the KB but not at the top"
    vs "nowhere". Plus the pool's distinct documents, the top-1/top-2 score gap and
    whether the top passage is a table/sheet row. Pure; text never leaves here."""
    terms = set(qterms.topic_terms(question))
    admitted, pool = list(admitted or ()), list(pool or ())
    seen = [_passage_words(h) & terms for h in admitted]
    top = set().union(*seen[:COVERAGE_TOP_K]) if seen else set()
    anywhere = set().union(*(_passage_words(h) & terms for h in [*admitted, *pool]))
    scores = [float(h.get("score") or 0.0) for h in admitted[:2]]
    n = len(terms)
    return {
        "terms": n, "topk": COVERAGE_TOP_K, "topk_terms": len(top),
        "topk_ratio": round(len(top) / n, 4) if n else None,
        "best_ratio": round(max(len(s) for s in seen) / n, 4) if n and seen else None,
        "pool_terms": len(anywhere),
        "pool_ratio": round(len(anywhere) / n, 4) if n else None,
        "documents": len({h.get("document_id") for h in admitted
                          if h.get("document_id") is not None}),
        "score_gap": round(scores[0] - scores[1], 6) if len(scores) == 2 else None,
        "top_table": _table_like(admitted[0]) if admitted else None,
    }


def note_coverage(turn: KbTurn, admitted: Sequence[dict[str, Any]],
                  pool: Sequence[dict[str, Any]]) -> None:
    """Put :func:`coverage` on the turn's trace. Observability only: a malformed hit
    costs the feature (logged, the trace keeps ``coverage: null``), never the turn."""
    try:
        numbers = coverage(turn.search_question or turn.clean_question, admitted, pool)
    except (TypeError, ValueError, AttributeError) as exc:
        logger.warning("kb turn %s: coverage features skipped (%s)",
                       turn.turn_id, type(exc).__name__)
        return
    trace_mod.trace_of(turn).note_coverage(numbers)


def stop_refuse(turn: KbTurn, stage: str, *, reason: str, **kwargs: Any) -> dict[str, Any]:
    """Record the stop on the trace, THEN go through the one refusal door.

    The redaction census of the question is taken here (and only on this path): it is
    what the ``kb_unanswered`` row stores, so it is the question T-2's diagnosis must
    describe. ``turn.redacted_question`` is the value ``refuse`` itself writes, so the
    extra call adds no sentinel the turn would not have had."""
    trace = trace_mod.trace_of(turn)
    trace.stop(stage, reason)
    trace.note_redaction(turn.redacted_question)
    return refuse(turn, reason=reason, **kwargs)


def evidence_stages(
    turn: KbTurn, hits: list[dict[str, Any]], *, requested: scope_mod.RequestedScope,
    visible: list[scope_mod.ScopeRow], section_id: int | None, mock: bool,
    cache_scope: int | None, cache_eligible: bool,
    min_rrf: Callable[[], float] = admit.min_rrf_score,
) -> Iterator[dict[str, Any]]:
    """Everything after retrieval, in the cascade's order (see module docstring).

    ``min_rrf`` is the R-15 heuristic floor, passed in so ``kb_answer.min_rrf_score``
    stays the one patchable name (tests shut the gate through it)."""
    trace = trace_mod.trace_of(turn)
    # Evidence before scope (ADR-0050 gate ordering). ONE door decides what this
    # turn may answer from: R-2 admission + R-4 follow-up anchoring.
    with trace.stage(trace_mod.STAGE_ADMISSION):
        gated = admit.candidates(turn, hits, picked=section_id is not None)
        trace.note_admission(gated)
        note_coverage(turn, gated.hits, hits)
        if not gated.reason:
            hits = stages.annotate_sections(turn, gated.hits)
            trace.note_sections(hits)
    if gated.reason:
        yield stop_refuse(turn, trace_mod.STAGE_ADMISSION, tier=TIER_GATE,
                          verdict=VERDICT_ABSTAINED, body=copy.REFUSAL_NO_EVIDENCE,
                          reason=gated.reason, top_score=float(hits[0]["score"]))
        return

    if section_id is not None:
        # R-31 pick: that case's evidence only (a section; a family member's document)
        with trace.stage(trace_mod.STAGE_SECTION_PICK):
            hits = family.pick_evidence(turn, hits, section_id, requested=requested)
        if not hits:
            yield stop_refuse(turn, trace_mod.STAGE_SECTION_PICK, tier=TIER_GATE,
                              verdict=VERDICT_ABSTAINED, body=copy.REFUSAL_NO_EVIDENCE,
                              reason=REASON_SECTION_NO_EVIDENCE)
            return

    with trace.stage(trace_mod.STAGE_SCOPE_RESOLUTION):
        resolution, scoped = resolve_scope(hits, requested=requested, visible=visible)
        trace.note_resolution(resolution)
    if resolution.status == scope_mod.STATUS_NEEDS_SCOPE:
        trace.stop(trace_mod.STAGE_SCOPE_RESOLUTION, "needs_scope")
        yield needs_scope_frame(turn, resolution)
        return
    if resolution.status == scope_mod.STATUS_NO_EVIDENCE:
        yield stop_refuse(turn, trace_mod.STAGE_SCOPE_RESOLUTION, tier=TIER_GATE,
                          verdict=VERDICT_ABSTAINED, body=copy.REFUSAL_NO_EVIDENCE,
                          reason=REASON_NO_HITS)
        return
    hits = scoped  # ADR-0068 rule 2 cut, referred evidence kept after it
    top_score = float(hits[0]["score"])
    # R-15: the decision tier estimates P(these passages can answer) and the turn
    # refuses below τ. With the tier DISABLED (the default — spec T-13, OQ-12/13)
    # ``decide`` hands back the deterministic RRF-rank verdict computed right
    # here, so the branch below is bit-for-bit the pre-decision-tier behaviour.
    with trace.stage(trace_mod.STAGE_EVIDENCE_GATE):
        floor = min_rrf()
        gate = evidence_gate.decide(
            turn.search_question, hits, heuristic_weak=top_score < floor, red=turn.red)
        trace.note_gate(gate, top_score=top_score, min_rrf=floor, weak=top_score < floor)
        if gate.p is not None:
            logger.info("kb turn %s: evidence gate p=%.3f tau=%.3f path=%s",
                        turn.turn_id, gate.p, gate.threshold, gate.path)
        if gate.weak:
            # R-14: nothing is CITED on a refusal, so the contact may not be lifted
            # out of the pool — ``resolve_contact`` falls to category/general.
            contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id)
            # #19: candidates exist but span several subjects — offer them instead
            # of "chưa tìm thấy" (R-7: real options only).
            options = clarify.topics(referral.own(hits)[0], question=turn.search_question)
            asks = section_id is None and clarify.may_ask(options)
            trace.note_clarify("topics", options, may_ask=asks)
    if gate.weak:
        if asks:
            trace.stop(trace_mod.STAGE_EVIDENCE_GATE, "needs_clarify")
            yield needs_clarify_frame(turn, resolution, options, contact=contact)
            return
        yield stop_refuse(turn, trace_mod.STAGE_EVIDENCE_GATE, tier=TIER_GATE,
                          verdict=VERDICT_ABSTAINED, body=copy.REFUSAL_NO_EVIDENCE,
                          reason=REASON_WEAK_EVIDENCE, resolution=resolution,
                          contact=contact, top_score=top_score)
        return

    # ── R-31 + R-1/R-2/R-9: with every sibling case of the family in view, a NAMED
    # case narrows; unnamed cases ask back — before the conflict gate judges the rest ──
    if section_id is None:
        with trace.stage(trace_mod.STAGE_BRANCH):
            hits, branched = family.branch_step(
                turn, hits, requested=requested, resolution=resolution)
            options = branched.options
            asks = branched.narrowed is None and clarify.may_ask(options)
            trace.note_clarify("branch", options, may_ask=asks,
                               narrowed=branched.narrowed is not None)
            if branched.narrowed is not None:
                hits = list(branched.narrowed)
            elif not asks:
                # R-11: a VAGUE question whose evidence ties across documents asks
                # which policy (the #19 options) instead of composing to a refusal.
                options = clarify.vague_topics(referral.own(hits)[0],
                                               question=turn.search_question)
                asks = clarify.may_ask(options)
                if asks:
                    trace.note_clarify("vague", options, may_ask=True)
            if asks:  # R-7 — never an empty choice
                contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id)
        if asks:
            trace.stop(trace_mod.STAGE_BRANCH, "needs_clarify")
            yield needs_clarify_frame(turn, resolution, options, contact=contact)
            return

    # ── R-25: flagged self-contradictory evidence (``supersede`` / ``faq_publish``)
    # ⇒ refuse, never pick a side; R-4: only a document the turn is BASED on blocks ──
    with trace.stage(trace_mod.STAGE_CONFLICT):
        conflicts = conflict_gate.blocking_conflicts(
            turn.conn, turn.tenant_id, document_ids=[h.get("document_id") for h in hits],
            evidence_document_ids=kb_branch.evidence_document_ids(
                hits, question=turn.search_question))
        trace.note_conflicts(conflicts)
        if conflicts:
            # R-14 / TD-0560: contact from the documents IN CONFLICT — the explicit
            # basis the refusal names (order kept), never the un-cited pool.
            contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id,
                citations=[d for c in conflicts for d in (c.get("document_ids") or ())])
            logger.warning("kb turn %s: blocked by open conflict(s) %s",
                           turn.turn_id, [c["conflict_id"] for c in conflicts])
    if conflicts:
        yield stop_refuse(turn, trace_mod.STAGE_CONFLICT, tier=TIER_GATE,
                          verdict=VERDICT_ABSTAINED, body=copy.REFUSAL_CONFLICT,
                          reason=REASON_OPEN_CONFLICT, resolution=resolution,
                          contact=contact, top_score=top_score)
        return

    # ── R-31: deterministic table detector → bounded planner. BEFORE the composer
    # so ``setattr(turn, TURN_ATTR, plan)`` is in place when the verifier reads
    # ``from_turn`` (ADR-0074). No table in scope or no figure asked ⇒ no plan, 0
    # tokens; never raises into the cascade (degrades to the prose path).
    with trace.stage(trace_mod.STAGE_COMPOSE):
        kb_table_detect.wire_table_plan(
            turn, hits, scope_ids=resolution.scope_ids, mock=mock)
    yield from stages.compose(
        turn, hits, resolution=resolution, mock=mock,
        cache_scope_id=cache_scope, cache_eligible=cache_eligible)


__all__ = [
    "REASON_NO_HITS", "REASON_OPEN_CONFLICT", "REASON_SECTION_NO_EVIDENCE",
    "REASON_WEAK_EVIDENCE", "evidence_stages", "resolve_scope", "stop_refuse",
]
