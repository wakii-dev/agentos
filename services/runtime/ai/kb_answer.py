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

T-1 (``kb-learning-loop``): every stage runs inside ``trace.stage(NAME)`` and every
exit records ``trace.stop`` BEFORE its frame door, so the turn's ONE
:class:`kb_turn_trace.TurnTrace` (``turn.trace``) says where and why it ended; the
post-retrieval stages live in :mod:`kb_answer_evidence`.

Frames/persistence: :mod:`kb_answer_frames`; copy: :mod:`kb_answer_prompt`; verifier:
:mod:`kb_answer_verify`; R-31 ask-back: :mod:`kb_clarify` (cases: :mod:`kb_branch`,
families: :mod:`kb_branch_family`); R-31 table detector + planner: :mod:`kb_table_detect`.
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

# ``kb_answer.conflict_gate`` is a test seam (the gate now runs in kb_answer_evidence).
from services.runtime.knowledge import conflict_gate  # noqa: F401

from . import kb_answer_evidence as evidence
from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_cache as cache_mod
from . import kb_answer_stages as stages
from . import kb_answer_store as store
from . import kb_clarify as clarify
from . import kb_clarify_pick as pick_mod
from . import kb_evidence_admit as admit
from . import kb_followup_topic as followup
from . import kb_persona
from . import kb_scope as scope_mod
from . import kb_turn_outcome as outcome
from . import kb_turn_trace as trace_mod
from .chat_turn_redaction import TurnRedaction
from .gateway import capture_spec_policy
from .guard import SURFACE_KB_CHAT, check_input, guard_plane_input
from .guard.prompt import format_guard_context
from .guard.shadow import shadow_check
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
    needs_scope_frame,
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

REASON_NO_HITS = evidence.REASON_NO_HITS
REASON_WEAK_EVIDENCE = evidence.REASON_WEAK_EVIDENCE
REASON_OUT_OF_SCOPE = "router_out_of_scope"
REASON_COMPOSER_NO_ANSWER = stages.REASON_COMPOSER_NO_ANSWER
REASON_NO_LEXICAL_SUPPORT = admit.REASON_NO_LEXICAL_SUPPORT
#: R-4 — a topic-less follow-up whose thread's subject is not in the pool.
REASON_OFF_TOPIC_FOLLOWUP = admit.REASON_OFF_TOPIC_FOLLOWUP
#: R-25 (open ``kb_conflict`` ⇒ refuse) and the R-31 picked-section miss — both
#: owned by :mod:`kb_answer_evidence`, re-exported under their historical names.
REASON_OPEN_CONFLICT = evidence.REASON_OPEN_CONFLICT
REASON_SECTION_NO_EVIDENCE = evidence.REASON_SECTION_NO_EVIDENCE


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
    raw = {}
    if guard_plane_input.input_mode() == "enforce":
        raw["raw_text"] = turn.question
    verdict = check_input(
        turn.clean_question, conn=turn.conn, surface=SURFACE_KB_CHAT,
        tenant_id=turn.tenant_id, turn_id=turn.turn_id,
        context=context, **raw)
    shadow_check(f"{turn.turn_id}:input", "input", turn.clean_question, context, verdict)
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


def _in_thread(turn: KbTurn) -> bool:
    """Has Tím already replied in this conversation? (#2967 B12 — smalltalk class)."""
    from .kb_answer_history import prior_assistant_replies

    return bool(prior_assistant_replies(turn))


def _turn_body(
    turn: KbTurn, *, chosen_scope_id: int | None, kept_scope_id: int | None,
    section_id: int | None, mock: bool,
) -> Iterator[dict[str, Any]]:
    trace = trace_mod.trace_of(turn)  # T-1: ONE TurnTrace, filled stage by stage
    # ── Platform content guard (R-1/R-3): the user message is judged FIRST —
    # before the closing-turn smalltalk check, the rewrite, retrieval and any LLM
    # call — so a disallowed topic never pays for (or reaches) the cascade. Skipped
    # in mock mode: keyless dev has no guard-tier endpoint (a deterministic dev path).
    if not mock:
        with trace.stage(trace_mod.STAGE_GUARD):
            guard_frame = _guard_input(turn)
        if guard_frame is not None:
            trace.stop(trace_mod.STAGE_GUARD, "guard_blocked")
            yield guard_frame
            return

    # ── T0 (closing turn) BEFORE R: a "cảm ơn nha" late in a thread is a complete
    # message, not a follow-up (rewriter said "unsure": golden 2026-10-10 360/5075).
    # SAME deterministic kNN as T0 below, raw question; it can only END the turn with
    # the canned smalltalk reply — real questions still go through the rewrite (R-29).
    with trace.stage(trace_mod.STAGE_CLOSING):
        visible = scope_mod.list_visible_scopes(turn.conn, turn.tenant_id)
        raw_vector = router.embed_question(turn.search_question)
        closing = router.route_intent(turn.conn, turn.tenant_id, raw_vector,
                                      question=turn.search_question)
    if closing.intent == router.INTENT_SMALLTALK:
        turn.intent = router.INTENT_SMALLTALK
        trace.note_intent(closing)
        trace.stop(trace_mod.STAGE_CLOSING, router.INTENT_SMALLTALK)
        yield emit_done(turn, reply=kb_persona.smalltalk_reply(
                            turn.search_question, in_thread=_in_thread(turn)),
                        verdict=VERDICT_ABSTAINED, tier=TIER_SMALLTALK)
        return

    # ── R: follow-up → standalone question (R-29), BEFORE retrieval/scope ──
    # R-9: replay this thread's own resolution of this question instead of asking
    # the model again — the growing history is what made a repeat drift (E-16).
    with trace.stage(trace_mod.STAGE_REWRITE):
        if section_id is not None:
            # #3003: a button press answers the ask-back; the thread's memory (pin,
            # model rewrite) must not retarget it to an EARLIER press.
            pinned = None
            rewritten = pick_mod.picked(turn, section_id)
        else:
            pinned = followup.pinned(turn)
            rewritten = pinned or stages.rewrite_phase(turn, visible=visible, mock=mock)
        trace.note_query(turn, rewritten, pinned=pinned is not None)
    if rewritten.needs_clarify:
        trace.stop(trace_mod.STAGE_REWRITE, f"rewrite_{rewritten.outcome}")
        yield rewrite_unclear_frame(turn)
        return
    if turn.standalone_question:
        yield {"event": "rewrite",
               "data": {"standalone_question": turn.standalone_question}}

    # ── S: applicability ──
    with trace.stage(trace_mod.STAGE_SCOPE):
        requested = stages.scope_phase(
            turn, visible=visible, chosen_scope_id=chosen_scope_id,
            kept_scope_id=kept_scope_id)
        trace.note_scope(requested)
    if requested.ambiguous:
        trace.stop(trace_mod.STAGE_SCOPE, "needs_scope")
        yield needs_scope_frame(turn, scope_mod.ScopeResolution(
            scope_mod.STATUS_NEEDS_SCOPE, options=requested.ambiguous))
        return

    # ── T0: intent ── (reuse the raw embedding when the rewrite left the question as it was)
    with trace.stage(trace_mod.STAGE_INTENT):
        query_vector = (raw_vector if not turn.standalone_question
                        else router.embed_question(turn.search_question))
        decision = router.route_intent(turn.conn, turn.tenant_id, query_vector,
                                       question=turn.search_question)
        turn.intent = decision.intent
        trace.note_intent(decision)
    logger.info("kb turn %s: intent=%s score=%.3f path=%s",
                turn.turn_id, decision.intent, decision.score, decision.path)

    if decision.intent == router.INTENT_SMALLTALK:
        trace.stop(trace_mod.STAGE_INTENT, decision.intent)
        yield emit_done(turn, reply=kb_persona.smalltalk_reply(
                            turn.search_question, in_thread=_in_thread(turn)),
                        verdict=VERDICT_ABSTAINED, tier=TIER_SMALLTALK)
        return
    if decision.intent.startswith("action:"):
        # Phase 2 (R-21 / ADR-0053) — no write tool exists yet; never imply one ran.
        trace.stop(trace_mod.STAGE_INTENT, "action_not_supported")
        yield emit_done(turn, reply=copy.ACTION_NOT_SUPPORTED_REPLY,
                        verdict=VERDICT_ABSTAINED, tier=TIER_ACTION)
        return
    if decision.intent == router.INTENT_OUT_OF_SCOPE:
        yield evidence.stop_refuse(
            turn, trace_mod.STAGE_INTENT, tier=TIER_OUT_OF_SCOPE, verdict=VERDICT_ABSTAINED,
            body=copy.OUT_OF_SCOPE_REPLY, reason=REASON_OUT_OF_SCOPE)
        return

    # ── T1: published FAQ (a picked section means the user wants THAT section's
    # text, so the FAQ shortcut is skipped — it answers from a different source) ──
    if section_id is None:
        with trace.stage(trace_mod.STAGE_FAQ):
            faq_frame = stages.t1_faq(
                turn, query_vector, requested=requested, visible=visible)
        if faq_frame is not None:
            trace.stop(trace_mod.STAGE_FAQ, "faq_verbatim"
                       if (trace.faq or {}).get("served") else "needs_scope")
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
    with trace.stage(trace_mod.STAGE_CACHE):
        cache_eligible = cache_mod.cache_eligible(turn, section_id=section_id, mock=mock)
        cache_scope = cache_mod.cache_scope_id(requested) if cache_eligible else None
        cached = cache_mod.cache_read(turn, scope_id=cache_scope) if cache_eligible else None
        trace.cache = {"eligible": cache_eligible, "hit": cached is not None}
    if cached is not None:
        trace.stop(trace_mod.STAGE_CACHE, "cache_hit")
        yield from cache_mod.emit_hit(
            turn, cached, scope_id=cache_scope,
            prior_replies=stages.prior_assistant_replies(turn))  # G1: own frame
        return

    yield {"event": "tool_call", "data": {
        "name": "knowledge.search", "summary_vi": "Tìm trong kho văn bản"}}
    top_n = SECTION_TOP_N if section_id else RETRIEVAL_TOP_N
    with trace.stage(trace_mod.STAGE_RETRIEVAL):
        hits = stages.retrieve(turn, requested, top_n=top_n)
        trace.note_retrieval(hits, top_n=top_n)
    yield from evidence.evidence_stages(
        turn, hits, requested=requested, visible=visible, section_id=section_id,
        mock=mock, cache_scope=cache_scope, cache_eligible=cache_eligible,
        min_rrf=min_rrf_score)  # looked up HERE: ``kb_answer.min_rrf_score`` is a seam


# ── public door ──────────────────────────────────────────────────────────────


def _picked_option(
    conn: Any, tenant_id: str, conversation_id: str, section_id: int | None,
) -> dict[str, Any] | None:
    """#2966 B02 — the ask-back option a section-pinned turn answers, as ``done`` /
    transcript shape, or ``None``. Read from the conversation's OWN last ask-back
    (never from client text), so the user row's bubble reads as the choice ("cho cấp
    quản lý") while ``content`` keeps the question the cascade and rewrite read."""
    if section_id is None:
        return None
    rows = store.list_messages(
        conn, tenant_id, conversation_id, limit=store.FRAME_LOOKBACK, newest=True)
    asked = pick_mod.ask_back_row(rows, section_id)  # #3003: not only the newest reply
    if asked is None:
        return None
    return next((o.as_option() for o in clarify.options_from_rows(
        asked.get("clarify_options")) if o.section_id == int(section_id)), None)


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
    trace_mod.trace_of(turn).note_query(turn)  # re-noted after the rewrite stage
    if not turn.clean_question:
        raise ValueError("kb_answer requires a non-empty question")

    conversation = store.get_conversation(conn, tenant_id, conversation_id) or {}
    kept_scope_id = conversation.get("scope_id")
    if clear_scope and kept_scope_id is not None:
        # The user deliberately dropped the scope — persist it so the NEXT turn
        # does not inherit it either (ADR-0054 §2 "đổi được bất kỳ lúc nào").
        store.set_conversation_scope(conn, tenant_id, conversation_id, None)
        kept_scope_id = None
    picked = _picked_option(conn, tenant_id, conversation_id, section_id)
    user_message_id = store.insert_message(
        conn, tenant_id, conversation_id, role="user", content=turn.question,
        clarify_options=[picked] if picked else None)
    store.touch_conversation(conn, tenant_id, conversation_id, title=turn.question)
    conn.commit()  # transcript durable before any model call; no long-lived txn

    try:
        # R-6: the wrapper records the outcome on THIS user row, even on abort.
        # R-1: ``shielding`` sits INSIDE it, so a failed harness leg (retrieval,
        # embedding, DB, the LLM out of retries) ends the turn with the surface's
        # "đang bận" frame, verdict ``infra_error`` and NO ``kb_unanswered`` row — a
        # complete ``done`` frame instead of the former ``LLM_UNAVAILABLE`` torn stream.
        # T-1: ``tracing`` copies the terminal tier/verdict onto ``turn.trace``.
        yield from outcome.recording(turn, trace_mod.tracing(turn, outcome.shielding(
            turn, stages.kill_switch_gate(
                turn, _turn_body(turn, chosen_scope_id=chosen_scope_id,
                                 kept_scope_id=int(kept_scope_id) if kept_scope_id else None,
                                 section_id=section_id, mock=llm_mock_enabled(mock)),
                surface=surface))), message_id=user_message_id)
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
