"""KB answer cascade R → S → T0 → T1 → T2 (ADR-0048/0050/0054; spec T-5, R-06..R-08).

A SYNC generator (the SSE route drives it with ``asyncio.to_thread``, exactly like
``chat_worker``) yielding the SAME pinned event vocabulary::

    {"event": "rewrite",   "data": {"standalone_question": str}}
    {"event": "delta",     "data": {"text": str}}
    {"event": "tool_call", "data": {"name": str, "summary_vi": str}}
    {"event": "done",      "data": {reply, verdict, tier, intent, scope,
                                    scope_options, citations, contact, turn_id,
                                    conversation_id, message_id,
                                    standalone_question, clarify_options}}
    {"event": "error",     "data": {"error": str, "message_vi": str}}

Deliberately NOT a fork of the wizard's chat skill (D-7): the two share the
cross-cutting tiers (``gateway.stream_unredact``, ``injection_defense``,
``TurnRedaction``, ``LLMService``) and nothing else — redaction and
injection-defence are never re-implemented here.

This module is the ORDER of the cascade; the work lives in
:mod:`kb_answer_stages`. The cascade stops as early as it can, and the LAST stage
is the only one that generates prose:

==========  =====================================================================
``R``       follow-up → standalone question (``kb_rewrite``). One small LLM call,
            deterministically validated; unresolvable ⇒ ask the user to restate.
``S``       scope resolver (``kb_scope``). >1 applicability scope ⇒ ask back.
``T0``      kNN intent router (``kb_answer_router``). No LLM.
``T1``      published FAQ answered VERBATIM, the R-31 section ask-back, or the
            evidence gate refusing. No LLM.
``T2``      composer through ``LLMService`` + the deterministic verifier.
==========  =====================================================================

Every outcome is recorded as ``kb_answer_tier_total{tier,verdict}`` + a per-tier
latency observation, because ADR-0048 requires the cost saving to be a measured
fact rather than an estimate. Refusals additionally land in ``kb_unanswered``
with the REDACTED question (ADR-0050 §5).

Streaming + verification (ADR-0050 §4, OQ-8): deltas go out immediately, the ``done``
frame carries the verdict; not ``answered`` ⇒ the FE MUST show ``done.data.reply``.

Frames/persistence: :mod:`kb_answer_frames`; copy: :mod:`kb_answer_prompt`; verifier:
:mod:`kb_answer_verify`; R-31 ask-back: :mod:`kb_clarify` (cases: :mod:`kb_branch`,
families: :mod:`kb_branch_family`); R-31 table detector + planner: :mod:`kb_table_detect`.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

from services.runtime.knowledge import conflict_gate

from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_cache as cache_mod
from . import kb_answer_stages as stages
from . import kb_answer_store as store
from . import kb_branch
from . import kb_branch_family as family
from . import kb_clarify as clarify
from . import kb_contact
from . import kb_evidence_admit as admit
from . import kb_evidence_gate as evidence_gate
from . import kb_followup_topic as followup
from . import kb_persona
from . import kb_scope as scope_mod
from . import kb_table_detect
from . import kb_turn_outcome as outcome
from .chat_turn_redaction import TurnRedaction
from .gateway import capture_spec_policy
from .guard import SURFACE_KB_CHAT, check_input
from .guard.prompt import format_guard_context
from .injection_defense import sanitize_input
from .kb_answer_frames import (
    REASON_ASK_BACK_LIMIT,
    TIER_ACTION,
    TIER_ASK_LIMIT,
    TIER_CACHE,
    TIER_CLARIFY,
    TIER_COMPOSER,
    TIER_FAQ,
    TIER_GATE,
    TIER_GUARD_INPUT,
    TIER_OUT_OF_SCOPE,
    TIER_SCOPE,
    TIER_SMALLTALK,
    VERDICT_ABSTAINED,
    VERDICT_ANSWERED,
    VERDICT_NEEDS_CLARIFY,
    VERDICT_NEEDS_SCOPE,
    VERDICT_VERIFY_FAILED,
    KbTurn,
    emit_done,
    needs_clarify_frame,
    needs_scope_frame,
    refuse,
    rewrite_unclear_frame,
)

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: What hybrid retrieval returns after RRF; ``top_k`` is the per-leg candidate pool.
RETRIEVAL_TOP_N = 5

#: Candidate pool when the user picked a section (R-31): wide enough that that
#: section's hits survive the cut; narrowing afterwards keeps the ACL in SQL (D-6).
SECTION_TOP_N = 20

#: Evidence ADMISSION (R-2 + the R-15 threshold) lives in :mod:`kb_evidence_admit`;
#: re-exported because ``kb_evidence_gate`` and three tests name it HERE.
MAX_EVIDENCE_RANK = admit.MAX_EVIDENCE_RANK
min_rrf_score = admit.min_rrf_score

REASON_NO_HITS = "no_retrieval_hits"
REASON_WEAK_EVIDENCE = "evidence_below_threshold"
REASON_OUT_OF_SCOPE = "router_out_of_scope"
REASON_COMPOSER_NO_ANSWER = stages.REASON_COMPOSER_NO_ANSWER
REASON_NO_LEXICAL_SUPPORT = admit.REASON_NO_LEXICAL_SUPPORT
#: R-4 — a topic-less follow-up whose thread's subject is not in the pool.
REASON_OFF_TOPIC_FOLLOWUP = admit.REASON_OFF_TOPIC_FOLLOWUP
#: R-25 — the retrieved evidence is covered by an OPEN ``kb_conflict``: two
#: sources in force disagree, so the turn refuses instead of electing one.
REASON_OPEN_CONFLICT = conflict_gate.REASON_OPEN_CONFLICT
#: The user picked a section whose passages are not in the candidate pool (or an
#: id they cannot see) — refuse, never fall back to the whole scope.
REASON_SECTION_NO_EVIDENCE = "section_no_evidence"


def _guard_context(turn: KbTurn) -> str | None:
    """The preceding (question, answer) as REDACTED context for the input guard (T-15).

    A follow-up ("thế còn ngành kia thì sao") is meaningless alone. The preceding turn
    is redacted like ``model_history`` (current question dropped) and formatted by
    ``guard.prompt.format_guard_context``; the guard still judges ONLY the new message.
    Best-effort: any failure ⇒ ``None`` (judge standalone).
    """
    try:
        rows = store.trim_history_window(stages.history_rows(turn))[:-1]  # TD-0332
    except Exception:  # noqa: BLE001 — context is best-effort; fall back to standalone
        logger.debug("kb turn %s: guard context unavailable", turn.turn_id, exc_info=True)
        return None
    if not rows:
        return None
    prev_user = next((str(r.get("content") or "")
                      for r in reversed(rows) if r.get("role") == "user"), "")
    prev_asst = next((str(r.get("content") or "")
                      for r in reversed(rows) if r.get("role") == "assistant"), "")
    return format_guard_context(
        turn.red.redact_text(prev_user) if prev_user else None,
        turn.red.redact_text(prev_asst) if prev_asst else None,
    )


def _guard_input(turn: KbTurn) -> dict[str, Any] | None:
    """Platform content guard for the end-user KB surface (R-1/R-3).

    ``None`` ⇒ allow (the cascade continues). A dict ⇒ the terminal ``done`` frame
    to yield: the turn is OVER, with no rewrite, no retrieval, no composer call and
    NO ``kb_unanswered`` row — a disallowed topic is not a documentation gap.

    A ``block``/``escalate`` shows the persona's refusal for the category
    (``refusal_for`` routes ``self_harm`` / an ``escalate`` action to the caring,
    emoji-free copy that always carries the AIX contact, R-8); a fail-closed guard
    ERROR shows the neutral "Tím đang bận" line (R-11). Either way verdict is
    ``abstained`` at tier ``G_input``, and the turn is COMMITTED so the
    ``guard_event`` the engine wrote under its savepoint persists (R-10). ``contact``
    stays "" because the refusal copy already embeds its own (no duplicate bubble).
    """
    # TD-0315 × T-15: PARK ``turn.conn`` (commit) BEFORE the guard model call, as
    # ``rewrite_phase``/``_compose_once`` do, so no pool slot is held while waiting;
    # ``check_input`` re-leases lazily only to write a non-allow ``guard_event``.
    context = _guard_context(turn)
    turn.conn.commit()
    verdict = check_input(
        turn.clean_question, conn=turn.conn, surface=SURFACE_KB_CHAT,
        tenant_id=turn.tenant_id, turn_id=turn.turn_id,
        context=context)
    if verdict.action == "allow":
        return None
    reply = (kb_persona.GUARD_BUSY_REPLY if verdict.source == "error"
             else kb_persona.refusal_for(verdict.category, turn.turn_id))
    logger.info("kb turn %s: input guard %s (%s)", turn.turn_id,
                verdict.action, f"guard_blocked:{verdict.category}")
    frame = emit_done(turn, reply=reply, verdict=VERDICT_ABSTAINED,
                      tier=TIER_GUARD_INPUT, contact="")
    turn.conn.commit()  # persist the savepoint'd guard_event + assistant row (R-10)
    return frame


def _turn_body(
    turn: KbTurn, *, chosen_scope_id: int | None, kept_scope_id: int | None,
    section_id: int | None, mock: bool,
) -> Iterator[dict[str, Any]]:
    # ── Platform content guard (R-1/R-3): the user message is judged FIRST —
    # before the closing-turn smalltalk check, the rewrite, retrieval and any LLM
    # call — so a disallowed topic never pays for (or reaches) the cascade. Skipped
    # in mock mode: keyless dev has no guard-tier endpoint (a deterministic dev path).
    if not mock:
        guard_frame = _guard_input(turn)
        if guard_frame is not None:
            yield guard_frame
            return

    visible = scope_mod.list_visible_scopes(turn.conn, turn.tenant_id)

    # ── T0 (closing turn) BEFORE R: a "cảm ơn nha" late in a thread is a complete
    # message, not a follow-up (rewriter said "unsure": golden 2026-10-10 360/5075).
    # SAME deterministic kNN as T0 below, raw question; it can only END the turn with
    # the canned smalltalk reply — real questions still go through the rewrite (R-29).
    raw_vector = router.embed_question(turn.search_question)
    if router.route_intent(turn.conn, turn.tenant_id, raw_vector,
                           question=turn.search_question).intent == \
            router.INTENT_SMALLTALK:
        turn.intent = router.INTENT_SMALLTALK
        yield emit_done(turn, reply=kb_persona.smalltalk_reply(turn.search_question),
                        verdict=VERDICT_ABSTAINED, tier=TIER_SMALLTALK)
        return

    # ── R: follow-up → standalone question (R-29), BEFORE retrieval/scope ──
    # R-9: replay this thread's own resolution of this question instead of asking
    # the model again — the growing history is what made a repeat drift (E-16).
    rewritten = followup.pinned(turn) or stages.rewrite_phase(
        turn, visible=visible, mock=mock)
    if rewritten.needs_clarify:
        yield rewrite_unclear_frame(turn)
        return
    if turn.standalone_question:
        yield {"event": "rewrite",
               "data": {"standalone_question": turn.standalone_question}}

    # ── S: applicability ──
    requested = stages.scope_phase(
        turn, visible=visible, chosen_scope_id=chosen_scope_id,
        kept_scope_id=kept_scope_id)
    if requested.ambiguous:
        yield needs_scope_frame(turn, scope_mod.ScopeResolution(
            scope_mod.STATUS_NEEDS_SCOPE, options=requested.ambiguous))
        return

    # ── T0: intent ──
    # Reuse the raw embedding when the rewrite left the question as it was.
    query_vector = (raw_vector if not turn.standalone_question
                    else router.embed_question(turn.search_question))
    decision = router.route_intent(turn.conn, turn.tenant_id, query_vector,
                                   question=turn.search_question)
    turn.intent = decision.intent
    logger.info("kb turn %s: intent=%s score=%.3f path=%s",
                turn.turn_id, decision.intent, decision.score, decision.path)

    if decision.intent == router.INTENT_SMALLTALK:
        yield emit_done(turn, reply=kb_persona.smalltalk_reply(turn.search_question),
                        verdict=VERDICT_ABSTAINED, tier=TIER_SMALLTALK)
        return
    if decision.intent.startswith("action:"):
        # Phase 2 (R-21 / ADR-0053) — no write tool exists yet; never imply one ran.
        yield emit_done(turn, reply=copy.ACTION_NOT_SUPPORTED_REPLY,
                        verdict=VERDICT_ABSTAINED, tier=TIER_ACTION)
        return
    if decision.intent == router.INTENT_OUT_OF_SCOPE:
        yield refuse(turn, tier=TIER_OUT_OF_SCOPE, verdict=VERDICT_ABSTAINED,
                     body=copy.OUT_OF_SCOPE_REPLY, reason=REASON_OUT_OF_SCOPE)
        return

    # ── T1: published FAQ (a picked section means the user wants THAT section's
    # text, so the FAQ shortcut is skipped — it answers from a different source) ──
    if section_id is None:
        faq_frame = stages.t1_faq(
            turn, query_vector, requested=requested, visible=visible)
        if faq_frame is not None:
            yield faq_frame
            return

    # ── Verified-answer cache (R-1): read AFTER the LLM-free tiers (guard, rewrite,
    # scope, T0, T1 FAQ) and BEFORE retrieval/T2 — it only has to catch the T2
    # (composer) share. ONE function decides eligibility (``cache_mod.cache_eligible``:
    # not section-pinned, not mock, not a follow-up on an established topic — R-2).
    # The per-asker ACL re-check (R-2) + source-version revalidation (R-3) run INSIDE
    # ``cache_read``; a hit emits the SAME frames a T2 answer emits (one delta + done,
    # tier T2_cache, answered) at 0 GPU tokens — with THIS thread's frame (G1). The
    # miss path carries ``cache_*`` into T2 for singleflight + write-back.
    cache_eligible = cache_mod.cache_eligible(turn, section_id=section_id, mock=mock)
    cache_scope = cache_mod.cache_scope_id(requested) if cache_eligible else None
    if cache_eligible:
        cached = cache_mod.cache_read(turn, scope_id=cache_scope)
        if cached is not None:
            yield from cache_mod.emit_hit(
                turn, cached, scope_id=cache_scope,
                prior_replies=stages.prior_assistant_replies(turn))  # G1: own frame
            return

    yield {"event": "tool_call", "data": {
        "name": "knowledge.search", "summary_vi": "Tìm trong kho văn bản"}}
    hits = stages.retrieve(
        turn, requested, top_n=SECTION_TOP_N if section_id else RETRIEVAL_TOP_N)
    # Evidence before scope (ADR-0050 gate ordering). ONE door decides what this
    # turn may answer from: R-2 admission + R-4 follow-up anchoring.
    gated = admit.candidates(turn, hits)
    if gated.reason:
        yield refuse(turn, tier=TIER_GATE, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_NO_EVIDENCE, reason=gated.reason,
                     top_score=float(hits[0]["score"]))
        return
    hits = stages.annotate_sections(turn, gated.hits)

    if section_id is not None:
        # R-31 pick: that case's evidence only (a section; a family member's document)
        hits = family.pick_evidence(turn, hits, section_id, requested=requested)
        if not hits:
            yield refuse(turn, tier=TIER_GATE, verdict=VERDICT_ABSTAINED,
                         body=copy.REFUSAL_NO_EVIDENCE,
                         reason=REASON_SECTION_NO_EVIDENCE)
            return

    resolution = scope_mod.resolve_from_candidates(
        hits, requested=requested, visible=visible)
    if resolution.status == scope_mod.STATUS_NEEDS_SCOPE:
        yield needs_scope_frame(turn, resolution)
        return
    if resolution.status == scope_mod.STATUS_NO_EVIDENCE:
        yield refuse(turn, tier=TIER_GATE, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_NO_EVIDENCE, reason=REASON_NO_HITS)
        return
    hits = scope_mod.restrict_to_containing_scope(hits, resolution)  # ADR-0068 rule 2
    top_score = float(hits[0]["score"])
    # R-15: the decision tier estimates P(these passages can answer) and the turn
    # refuses below τ. With the tier DISABLED (the default — spec T-13, OQ-12/13)
    # ``decide`` hands back the deterministic RRF-rank verdict computed right
    # here, so the branch below is bit-for-bit the pre-decision-tier behaviour.
    gate = evidence_gate.decide(
        turn.search_question, hits,
        heuristic_weak=top_score < min_rrf_score(), red=turn.red)
    if gate.p is not None:
        logger.info("kb turn %s: evidence gate p=%.3f tau=%.3f path=%s",
                    turn.turn_id, gate.p, gate.threshold, gate.path)
    if gate.weak:
        # R-14: nothing is CITED on a refusal, so the contact may not be lifted out
        # of the pool — ``resolve_contact`` falls to category/general and SAYS so.
        contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id)
        # #19: candidates exist but span several subjects — offer them instead of
        # "chưa tìm thấy" (R-7: real options only).
        options = clarify.topics(hits, question=turn.search_question)
        if section_id is None and clarify.may_ask(options):
            yield needs_clarify_frame(turn, resolution, options, contact=contact)
            return
        yield refuse(turn, tier=TIER_GATE, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_NO_EVIDENCE, reason=REASON_WEAK_EVIDENCE,
                     resolution=resolution, contact=contact, top_score=top_score)
        return

    # ── R-31 + R-1/R-2/R-9: with every sibling case of the family in view, a NAMED
    # case narrows; unnamed cases ask back — before the conflict gate judges the rest ──
    if section_id is None:
        hits, branched = family.branch_step(
            turn, hits, requested=requested, resolution=resolution)
        if branched.narrowed is not None:
            hits = list(branched.narrowed)
        elif clarify.may_ask(branched.options):  # R-7 — never an empty choice
            contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id)
            yield needs_clarify_frame(turn, resolution, branched.options, contact=contact)
            return

    # ── R-25: flagged self-contradictory evidence (``supersede`` / ``faq_publish``)
    # ⇒ refuse, never pick a side; R-4: only a document the turn is BASED on blocks ──
    conflicts = conflict_gate.blocking_conflicts(
        turn.conn, turn.tenant_id, document_ids=[h.get("document_id") for h in hits],
        evidence_document_ids=kb_branch.evidence_document_ids(
            hits, question=turn.search_question))
    if conflicts:
        # R-14 / TD-0560: contact from the documents IN CONFLICT — the explicit
        # basis the refusal names (order kept), never the un-cited retrieval pool.
        contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id,
            citations=[d for c in conflicts for d in (c.get("document_ids") or ())])
        logger.warning("kb turn %s: blocked by open conflict(s) %s",
                       turn.turn_id, [c["conflict_id"] for c in conflicts])
        yield refuse(turn, tier=TIER_GATE, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_CONFLICT, reason=REASON_OPEN_CONFLICT,
                     resolution=resolution, contact=contact, top_score=top_score)
        return

    # ── R-31: deterministic table detector → bounded planner. BEFORE the composer
    # so ``setattr(turn, TURN_ATTR, plan)`` is in place when the verifier reads
    # ``from_turn`` (ADR-0074). No table in scope or no figure asked ⇒ no plan, 0
    # tokens; never raises into the cascade (degrades to the prose path).
    kb_table_detect.wire_table_plan(
        turn, hits, scope_ids=resolution.scope_ids, mock=mock)
    yield from stages.compose(
        turn, hits, resolution=resolution, mock=mock,
        cache_scope_id=cache_scope, cache_eligible=cache_eligible)


# ── public door ──────────────────────────────────────────────────────────────


def run_kb_turn(
    conn: Any,
    *,
    tenant_id: str,
    user_sub: str,
    conversation_id: str,
    question: str,
    groups: list[str] | None = None,
    roles: list[str] | None = None,
    department_codes: list[str] | None = None,
    chosen_scope_id: int | None = None,
    section_id: int | None = None,
    clear_scope: bool = False,
    turn_id: str | None = None,
    locale: str = "vi",
    mock: bool | None = None,
    surface: str = "portal",
) -> Iterator[dict[str, Any]]:
    """One KB question → generator of contract events (see module docstring).

    ``tenant_id`` / ``groups`` / ``roles`` / ``department_codes`` MUST come from
    the verified principal: they drive visibility and applicability, so accepting
    them from the message body would let a caller widen its own access.

    ``chosen_scope_id`` / ``section_id`` are the user's answers to the two
    ask-backs. The conversation's standing scope is read HERE (not sent by the
    client) — R-30: the server keeps it, so a follow-up needs no repetition;
    ``clear_scope`` is how the user drops it again.

    The user message is persisted BEFORE any model call, so the transcript
    survives a mid-stream failure (same posture as the wizard chat route). A failed
    HARNESS LEG ends the turn as a complete ``done`` frame carrying the surface's
    "đang bận" copy (R-1, ``kb_turn_outcome.shielding``); a stale scope choice is
    still yielded as ``event: error``, and anything else propagates to the route,
    which turns it into the contract error frame. R-40: the kill switch is the FIRST
    step (``stages.kill_switch_gate``); ``surface`` only labels its paused metric.
    """
    from services.api.config import llm_mock_enabled
    from services.runtime.knowledge import metrics as kb_metrics

    tid = turn_id or store.new_id("kbt")
    clean_question, events = sanitize_input(question or "")
    turn = KbTurn(
        conn=conn, tenant_id=tenant_id, user_sub=user_sub,
        conversation_id=conversation_id, question=question or "",
        clean_question=clean_question.strip(),
        groups=list(groups or []), roles=list(roles or []),
        turn_id=tid, locale=locale or "vi",
        red=TurnRedaction(capture_spec_policy(), tenant_id),
        started=time.perf_counter(),
        department_codes=tuple(department_codes or ()),
        security_events=list(events),
    )
    if not turn.clean_question:
        raise ValueError("kb_answer requires a non-empty question")

    conversation = store.get_conversation(conn, tenant_id, conversation_id) or {}
    kept_scope_id = conversation.get("scope_id")
    if clear_scope and kept_scope_id is not None:
        # The user deliberately dropped the scope — persist it so the NEXT turn
        # does not inherit it either (ADR-0054 §2 "đổi được bất kỳ lúc nào").
        store.set_conversation_scope(conn, tenant_id, conversation_id, None)
        kept_scope_id = None
    user_message_id = store.insert_message(
        conn, tenant_id, conversation_id, role="user", content=turn.question)
    store.touch_conversation(conn, tenant_id, conversation_id, title=turn.question)
    conn.commit()  # transcript durable before any model call; no long-lived txn

    try:
        # R-6: the wrapper records the outcome on THIS user row, even on abort.
        # R-1: ``shielding`` sits INSIDE it, so a failed harness leg (retrieval,
        # embedding, DB, the LLM out of retries) ends the turn with the surface's
        # "đang bận" frame, verdict ``infra_error`` and NO ``kb_unanswered`` row — a
        # complete ``done`` frame instead of the former ``LLM_UNAVAILABLE`` torn stream.
        yield from outcome.recording(turn, outcome.shielding(turn, stages.kill_switch_gate(
            turn, _turn_body(turn, chosen_scope_id=chosen_scope_id,
                             kept_scope_id=int(kept_scope_id) if kept_scope_id else None,
                             section_id=section_id, mock=llm_mock_enabled(mock)),
            surface=surface)), message_id=user_message_id)
    except scope_mod.UnknownScopeError as exc:
        kb_metrics.record_answer_error("KB_SCOPE_UNKNOWN")
        logger.warning("kb turn %s: %s", tid, exc)
        yield {"event": "error", "data": {
            "error": "KB_SCOPE_UNKNOWN",
            "message_vi": "Phạm vi bạn chọn không còn hợp lệ — vui lòng chọn lại.",
        }}
    finally:
        # R-08 observability: injection-defence / sanitiser detections on the
        # question, the history and the prompt wrapper. COUNT only — the content is
        # user text, which must not reach a log line (and would be unbounded).
        if turn.security_events:
            logger.warning("kb turn %s: %d injection-defence event(s) on tenant %s",
                           tid, len(turn.security_events), tenant_id)


__all__ = [
    "MAX_EVIDENCE_RANK", "RETRIEVAL_TOP_N", "SECTION_TOP_N", "REASON_ASK_BACK_LIMIT",
    "REASON_COMPOSER_NO_ANSWER", "REASON_NO_HITS", "REASON_NO_LEXICAL_SUPPORT",
    "REASON_OFF_TOPIC_FOLLOWUP", "REASON_OPEN_CONFLICT", "REASON_OUT_OF_SCOPE",
    "REASON_SECTION_NO_EVIDENCE", "REASON_WEAK_EVIDENCE",
    "TIER_ACTION", "TIER_ASK_LIMIT", "TIER_CACHE", "TIER_CLARIFY", "TIER_COMPOSER",
    "TIER_FAQ", "TIER_GATE", "TIER_OUT_OF_SCOPE", "TIER_SCOPE", "TIER_SMALLTALK",
    "VERDICT_ABSTAINED", "VERDICT_ANSWERED", "VERDICT_NEEDS_CLARIFY",
    "VERDICT_NEEDS_SCOPE", "VERDICT_VERIFY_FAILED", "min_rrf_score", "run_kb_turn",
]
