"""Stages of the KB answer cascade — the work, one function per step (T-22/23/24).

Split out of :mod:`services.runtime.ai.kb_answer` so the orchestrator there stays
a readable, size-bounded sequence of decisions and so each stage can be read (and
monkeypatched in a test) on its own. Nothing here decides the ORDER of the
cascade — that is the one thing :mod:`kb_answer` owns.

==========================  ===================================================
:func:`rewrite_phase`       R-29 — follow-up → standalone question (1 small LLM
                            call, deterministic validation). Before stage S,
                            because retrieval AND the scope dictionary are both
                            lexical and must see the full question.
:func:`scope_phase`         Stage S — which applicability is KNOWN (R-30 bases),
                            and remembers a deliberate choice on the conversation
:func:`t1_faq`              Stage T1 — a NEAR-EXACT published FAQ, verbatim, no
                            LLM; a merely related one is parked as T2 evidence
:func:`retrieve`            hybrid retrieval through the ``knowledge.search``
                            TOOL (never the retriever directly), over the asker's
                            scope CHAIN (R-3), plus any FAQ-pinned section
:func:`annotate_sections`   adds ``section_id`` to the hits (R-31 needs a stable
                            section identity; the tool contract returns a path)
:func:`model_history`       redacted prior turns, as the model may see them
:func:`history_rows`        the turn's transcript (FRAME_LOOKBACK), read ONCE
                            and shared by every consumer
:func:`prior_assistant_replies`
                            what Tím already said this thread (persona frame, G1)
:func:`compose`             Stage T2 — close the pool over its sections (R-2),
                            stream, verify deterministically
:func:`kill_switch_gate`    R-40 — the tenant's kill switch, BEFORE every other
                            stage (no model, no cache, no backlog row)
==========================  ===================================================
"""
from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from typing import Any

from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_store as store
from . import kb_answer_cache as cache_mod
from . import kb_answer_progressive
from . import kb_anaphora as anaphora
from . import kb_branch_family as branch_family
from . import kb_contact
from . import kb_conversation_state as conversation_state
from . import kb_display
from . import kb_faq_evidence as faq_evidence
from . import kb_faq_grounding as faq_grounding
from . import kb_formulations as formulations_mod
from . import kb_persona
from . import kb_rewrite as rewrite_mod
from . import kb_rewrite_carry as carry_mod
from . import kb_scope as scope_mod
from . import kb_topic_closure as closure
from . import kb_turn_trace as trace_mod
from .guard.guard_plane_kb import scan_hits
from .kb_answer_frames import (
    TIER_COMPOSER,
    TIER_FAQ,
    VERDICT_ABSTAINED,
    VERDICT_ANSWERED,
    VERDICT_VERIFY_FAILED,
    KbTurn,
    citation_from_faq,
    emit_done,
    needs_scope_frame,
    refuse,
    verify_failed_frame,
)

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

REASON_COMPOSER_NO_ANSWER = "composer_no_answer"
#: A rewrite that echoed a redaction sentinel we cannot restore (fail-closed).
REASON_REWRITE_SENTINEL = "rewrite_sentinel_leftover"


# ── R-29 rewrite ─────────────────────────────────────────────────────────────


def _local_unit_switch(
    turn: KbTurn, visible: list[scope_mod.ScopeRow],
) -> rewrite_mod.Rewrite | None:
    """Bare "Còn <ngành khác> thì sao?" resolved on the employee's OWN words.

    Deterministic and in-process (no model), so it runs on sanitised but
    UNREDACTED text: the name regex masks "Còn Điện" as a person (2026-10-09).
    """
    from .kb_rewrite_switch import switch_unit_question

    question = turn.clean_question
    if len(question.split()) > rewrite_mod.SWITCH_MAX_WORDS:
        return None
    # The model window, not the wider frame-policy lookback (widening it would
    # change which prior question "Còn X thì sao?" re-targets).
    rows = _model_window(turn)[:-1]
    candidate = switch_unit_question(question, rows, visible)
    if not candidate:
        return None
    history_text = "\n".join(str(r.get("content") or "") for r in rows)
    if rewrite_mod.validate_rewrite(
            candidate, question=question, history_text=history_text,
            scopes=visible, prior_user_turns=anaphora.prior_user_questions(rows)):
        return None
    logger.info("kb turn %s: follow-up resolved by local unit switch", turn.turn_id)
    return rewrite_mod.Rewrite(question=candidate, standalone_question=candidate,
                               outcome=rewrite_mod.OUTCOME_APPLIED,
                               detail=(rewrite_mod.DETAIL_UNIT_SWITCH,))


def rewrite_phase(
    turn: KbTurn, *, visible: list[scope_mod.ScopeRow], mock: bool,
) -> rewrite_mod.Rewrite:
    """Resolve a follow-up against the thread, then VALIDATE the result (R-29).

    The resolved wording goes to :func:`kb_formulations.adopt` — the ONE writer
    since R-9 (3), so no stage mutates the question itself any more and later
    stages read a FORMULATION instead of an overwritten field. The history handed
    over is the REDACTED model view (:func:`model_history`), i.e. exactly what the
    composer would get; raw user text never leaves the DB.
    """
    result = _local_unit_switch(turn, visible)
    if result is None:
        # TD-0315: read history, then PARK the pooled conn (commit) before the rewrite
        # model call — a turn must not hold a DB slot during the LLM wait (re-leases at
        # stage S). rewrite_question touches no DB; the user message is already committed.
        history = model_history(turn)
        settled, passages = conversation_state.rewrite_inputs(turn)  # D-8/D-10 (#2817)
        turn.conn.commit()
        result = rewrite_mod.rewrite_question(
            question=turn.redacted_question, history=history, scopes=visible,
            tenant_id=turn.tenant_id, conversation_id=turn.conversation_id,
            turn_id=turn.turn_id, redaction_applied=bool(turn.red.token_map.items()),
            mock=mock, security_events=turn.security_events,
            state=settled, passages=passages)
        if not mock:  # #2967 B08/B09: deterministic settlement of a short follow-up
            result = carry_mod.settle(result, question=turn.redacted_question, history=history)
    if result.standalone_question:
        # The rewrite is built from REDACTED text, so it may echo sentinels. The
        # RESTORED form is what retrieval and the user must see; a sentinel the
        # model mangled cannot be restored, and showing «NAME_1» (or searching
        # for it) would be worse than asking the user to restate — so that is a
        # rejected rewrite, exactly like an invented number.
        restored = turn.red.unredact_obj(result.standalone_question)
        leftover = turn.red.leftover(restored)
        if leftover:
            logger.warning("kb turn %s: rewrite had %d unrestorable sentinel(s)",
                           turn.turn_id, len(leftover))
            result = rewrite_mod.Rewrite(
                question=turn.clean_question, outcome=rewrite_mod.OUTCOME_INVALID,
                detail=(REASON_REWRITE_SENTINEL,))
            conversation_state.record_rewrite(turn, result)
            return result
        formulations_mod.adopt(turn, restored)
        logger.info("kb turn %s: rewrote follow-up (%s)", turn.turn_id, result.outcome)
    elif result.outcome != rewrite_mod.OUTCOME_SKIPPED:
        logger.info("kb turn %s: rewrite %s", turn.turn_id, result.outcome)
    conversation_state.record_rewrite(turn, result)
    return result


# ── stage S ──────────────────────────────────────────────────────────────────


def scope_phase(
    turn: KbTurn, *, visible: list[scope_mod.ScopeRow],
    chosen_scope_id: int | None, kept_scope_id: int | None,
) -> scope_mod.RequestedScope:
    """Stage S. Resolve what is KNOWN about the question's applicability (R-30).

    Bases in order: named in the question > chosen this turn > kept on the
    conversation > the asker's account. A DELIBERATE basis (named/chosen) is written
    back to ``kb_conversation.scope_id``, which is how naming another unit switches
    the thread for good and how the next turn inherits it with no client resend.
    """
    asker = scope_mod.AskerScope(turn.tenant_id, turn.department_codes)
    requested = scope_mod.resolve_requested_scope(
        asker, question=formulations_mod.resolved_question(turn), visible=visible,
        chosen_scope_id=chosen_scope_id, kept_scope_id=kept_scope_id,
    )
    closure.remember_visible(turn, visible)  # R-3: chain filter costs no 2nd query
    logger.info(
        "kb turn %s: scope basis=%s scope=%s kept=%s account_scopes=%s",
        turn.turn_id, requested.basis or "open",
        requested.scope.id if requested.scope else None, kept_scope_id,
        scope_mod.scope_ids_for_departments(visible, asker.department_codes),
    )
    sticky = (
        requested.basis in scope_mod.STICKY_BASES
        and requested.scope is not None
        and requested.scope.id != kept_scope_id
    )
    if sticky and requested.scope is not None:
        store.set_conversation_scope(
            turn.conn, turn.tenant_id, turn.conversation_id, requested.scope.id)
    return requested


# ── stage T1 ─────────────────────────────────────────────────────────────────


def t1_faq(
    turn: KbTurn, query_vector: list[float], *,
    requested: scope_mod.RequestedScope, visible: list[scope_mod.ScopeRow],
) -> dict[str, Any] | None:
    """Stage T1. A published FAQ answers VERBATIM with no LLM call (R-14).

    Returns ``None`` to fall through to retrieval — including when the FAQ carries
    no visible applicability scope, since unlabelled content must never be served
    (R-17). R-3: the lookup runs over the asker's ANCESTOR CHAIN, so their tenant's
    whole-company FAQ reaches them (TD-0476) and a sibling unit's never can.

    R-32: the persona only WRAPS the answer — the ONE display door
    (:func:`kb_display.display_reply`, R-10) adds the opener/closer, so the curated
    text stays CONTIGUOUS and no model may edit it; R-9 (``kb_address``) rewrites
    the reader-address words alone. Which frame lines appear comes from what Tím
    already said in THIS conversation (:func:`prior_assistant_replies`, G1).

    On a REWRITTEN follow-up the stage offers the gate two formulations, the
    employee's own words first (:func:`kb_faq_grounding.turn_formulations`, which
    carries the measurement). The gate is unchanged, so this only adds recall.
    Near-exactness is then judged against the FAQ's OWN matching formulation
    (``FaqHit.matched_text``, R-5 — :func:`kb_faq_evidence.is_near_exact`).
    """
    resolved = formulations_mod.resolved_question(turn)
    scope_ids = closure.retrieval_scope_ids(turn, requested, visible=visible)
    trace = trace_mod.trace_of(turn)  # T-1: what T1 saw, ids/scores only
    if trace.scope is not None:
        trace.scope["retrieval_scope_ids"] = list(scope_ids) if scope_ids else None
    faq = faq_grounding.faq_for_turn(turn, query_vector, scope_ids=scope_ids)
    trace.note_faq(faq, tau=router.TAU_FAQ)
    trace.faq["pinned_ids"] = [f.id for f in faq_evidence.pinned_faqs(turn)]
    if faq is None or not faq.answer.strip():
        return None
    # TD-0342: T1 matched the employee's OWN wording, not the rewrite.
    own_wording = bool(turn.standalone_question) and faq.matched_question != resolved
    if own_wording:
        logger.info("kb turn %s: T1 answered from the employee's own wording, "
                    "not the rewrite", turn.turn_id)
    near_exact = faq_evidence.is_near_exact(
        faq.matched_question or resolved, faq.matched_text or faq.question)
    trace.note_faq(faq, tau=router.TAU_FAQ, near_exact=near_exact, own_wording=own_wording)
    if not near_exact:
        # D-4: the FAQ is RELATED, not the question that was asked, and there is no
        # verifier after T1 (the silent-wrong risk of TD-0323). So it stops being
        # the answer and becomes the GROUNDS for one — ``remember`` parks it (with
        # up to MAX_PINNED_FAQ-1 others) for :func:`retrieve` to pin.
        faq_evidence.remember(turn, faq)
        trace.faq["pinned_ids"] = [f.id for f in faq_evidence.pinned_faqs(turn)]
        return None
    # R-8 (spec kb-role-clarify Rev 3): an FAQ of ONE case of a split rule answers only
    # a question naming that case; otherwise retrieval + the branch step decide (U1).
    if not branch_family.faq_case_ok(turn, faq, scope_ids=scope_ids):
        return None
    # Reuse the SAME grouping protocol as retrieval candidates: the FAQ is one
    # pseudo-candidate carrying its applicability scopes.
    resolution = scope_mod.resolve_from_candidates(
        [{"document_id": faq.id, "scope_ids": list(faq.scope_ids)}],
        requested=requested, visible=visible,
    )
    if resolution.status == scope_mod.STATUS_NO_EVIDENCE:
        return None
    if resolution.status == scope_mod.STATUS_NEEDS_SCOPE:
        return needs_scope_frame(turn, resolution)
    turn.intent = router.INTENT_FAQ
    trace.faq["served"] = True
    if own_wording:  # TD-0342: "Mình hiểu câu hỏi là …" must show what was ANSWERED
        turn.standalone_question = turn.clean_question
    return emit_done(
        turn,
        reply=kb_display.display_reply(
            faq.answer, turn_id=turn.turn_id, question=resolved,
            prior_replies=prior_assistant_replies(turn)),
        verdict=VERDICT_ANSWERED, tier=TIER_FAQ,
        resolution=resolution,
        citations=[citation_from_faq(faq, query=resolved)],
        contact=faq.owner_contact,
    )


# ── retrieval ────────────────────────────────────────────────────────────────


def retrieve(
    turn: KbTurn, requested: scope_mod.RequestedScope, *, top_n: int,
) -> list[dict[str, Any]]:
    """Hybrid retrieval through the ``knowledge.search`` TOOL (R-11), never the
    retriever directly: one door for the chatbot and MCP, so the ACL and lifecycle
    guarantees cannot diverge between the two surfaces.

    R-7 (``kb-harness-hardening``): the question travels AS ASKED — the synonym /
    shorthand dictionary widens the LEXICAL leg only, one tier down
    (``knowledge.retrieve.lexical_expansion_for`` → ``hybrid``'s ``exp_qtext``).

    Two things are then APPENDED — never interleaved, never reordered, so the
    evidence gate's ``hits[0]["score"]`` is bit-identical to today's: the passages
    the EMPLOYEE's own wording finds when the rewrite replaced it
    (:func:`kb_formulations.widen`), and the source sections of the FAQs T1 parked
    as GROUNDS (D-4, ≤:data:`kb_faq_evidence.MAX_PINNED_FAQ` since R-2, sharing one
    chunk budget in ``kb_topic_closure.pinned_pool``).

    R-3: the scope filter is the asker's ANCESTOR CHAIN
    (:func:`kb_topic_closure.retrieval_scope_ids`), not their single scope, so
    whole-tenant content reaches an employee inside a unit (TD-0476) — pool only:
    ranking, the evidence gate and the cache key are untouched.
    """
    from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

    principal = KbPrincipal(
        tenant_id=turn.tenant_id, groups=tuple(turn.groups), roles=tuple(turn.roles),
    )
    hits = knowledge_search(
        # ``turn.search_question`` literally: two contract tests outside this file
        # set read this very expression to prove the cascade hands retrieval the
        # question AS ASKED (test_kb_expansion_lexical_only, test_kb_synonyms).
        # OQ-T13-1 retires it with the field.
        principal=principal, conn=turn.conn, query=turn.search_question,
        scope_ids=closure.retrieval_scope_ids(turn, requested),
        top_n=top_n,
    )
    hits = formulations_mod.widen(turn, requested, hits, top_n=top_n)
    faqs = faq_evidence.pinned_faqs(turn)
    if not faqs:
        return hits
    return faq_evidence.merge(
        hits, closure.pinned_pool(turn.conn, turn.tenant_id, faqs))


def annotate_sections(
    turn: KbTurn, hits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Add ``section_id`` to each hit (R-31), in place, from ``kb_chunk``.

    The ``knowledge.search`` contract returns a human ``section_path`` but no
    section id, and an option the user clicks must be addressable across turns.
    The lookup is tenant-scoped and read-only; a chunk with no section (legacy
    ingest) is simply left without the key, which makes the clarify rule skip the
    whole turn rather than guess.
    """
    if not hits:
        return hits
    mapping = store.sections_for_chunks(
        turn.conn, turn.tenant_id, [h.get("chunk_id") for h in hits])
    for hit in hits:
        try:
            chunk_id = int(hit.get("chunk_id"))
        except (TypeError, ValueError):
            continue
        found = mapping.get(chunk_id)
        if found is not None:
            hit["section_id"] = found
    return hits


# ── history for the model (kb_answer_history; re-exported, one name per seam) ──
from .kb_answer_history import (  # noqa: E402, F401
    _HISTORY_ATTR, _model_window, history_rows, model_history, prior_assistant_replies,
)


# ── stage T2 ─────────────────────────────────────────────────────────────────


def compose(
    turn: KbTurn, hits: list[dict[str, Any]], *,
    resolution: scope_mod.ScopeResolution, mock: bool,
    cache_scope_id: int | None = None, cache_eligible: bool = False,
) -> Iterator[dict[str, Any]]:
    """Stage T2. Progressive VERIFIED streaming (T-14 / OQ-9 b).

    Drives :func:`kb_answer_progressive.stream_compose`, which emits ``progress`` +
    per-verified-sentence ``delta`` frames and RETURNS the terminal
    :class:`kb_answer_cache.ComposeOutcome`. Every shipped word has already passed
    BOTH the deterministic verifier AND the output guard (R-5), so a shown sentence
    is never unverified and a later failure's ``done.reply`` safely replaces the
    preview. An ANSWERED + eligible turn is written to the cache (R-1), which owns
    its own eligibility and key rules.

    T-14 note: live per-sentence streaming is a generator the caller iterates, so
    this path no longer wraps the compute in ``compose_singleflight`` (a generator
    cannot be shared through a value-returning ``compute``). Cross-TIME dedup — the
    dominant win — is unchanged via the verified-answer cache; the concurrent-miss
    leg stays tech debt, with ``compose_singleflight`` intact and unit-tested.

    R-2 topic closure runs HERE, on the admitted pool, with only evidence consumers
    left after it (prompt, verifier, condition audit): every DECIDING gate above has
    already run on the UN-closed pool, which is what makes "chỉ thêm · không
    reorder · không nới downstream" provable rather than asserted.
    """
    trace = trace_mod.trace_of(turn)
    with trace.stage(trace_mod.STAGE_COMPOSE):
        hits = closure.close(turn.conn, turn.tenant_id, hits)
        hits = scan_hits(turn, hits)
    started = time.perf_counter()
    outcome = yield from kb_answer_progressive.stream_compose(
        turn, hits, resolution=resolution, mock=mock)
    # Wall time of the streamed compose (model + verify + guard; includes frame reads).
    trace.timings_ms["compose_stream"] = round((time.perf_counter() - started) * 1e3, 2)
    trace.note_compose(outcome)
    trace.stop(trace_mod.STAGE_COMPOSE, outcome.reason or outcome.kind)
    if outcome.kind in (cache_mod.NO_ANSWER, cache_mod.VERIFY_FAILED):  # → kb_unanswered
        trace.note_redaction(turn.redacted_question)

    if outcome.kind == cache_mod.ANSWERED:
        if cache_eligible:
            cache_mod.cache_write(turn, outcome, scope_id=cache_scope_id,
                                  resolution=resolution)
        yield emit_done(
            turn, reply=outcome.reply, verdict=VERDICT_ANSWERED, tier=TIER_COMPOSER,
            resolution=resolution, citations=list(outcome.citations),
            contact=outcome.contact)
        return
    if outcome.kind == cache_mod.NO_ANSWER:
        # R-14: nothing composed ⇒ nothing cited ⇒ never the pool's owner.
        yield refuse(turn, tier=TIER_COMPOSER, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_NO_EVIDENCE, reason=REASON_COMPOSER_NO_ANSWER,
                     resolution=resolution,
                     contact=kb_contact.resolve_contact(turn.conn, turn.tenant_id))
        return
    if outcome.kind == cache_mod.GUARD_BLOCKED:
        yield _output_block_frame(turn)
        return
    # VERIFY_FAILED (incl. an unrestorable redaction sentinel).
    yield verify_failed_frame(turn, resolution, hits, reason=outcome.reason)


def _output_block_frame(turn: KbTurn) -> dict[str, Any]:
    """Terminal frame for an output-guard block (R-4): replace the whole answer with
    the persona's "lỡ lan man" line. The drafted text never went on the wire (R-5),
    so there is nothing to retract. Verdict ``verify_failed`` — the one non-answered
    verdict the FE already renders safely (preview replaced by ``done.reply`` + the
    "Không xác minh được" badge); a brand-new ``guard_blocked`` verdict was NOT added
    (it would need a ``kb_message`` CHECK migration + an FE enum change for no
    user-visible gain). NO ``kb_unanswered`` row — the answer was grounded, it only
    drifted off-topic. The turn is COMMITTED so the engine's savepoint'd
    ``guard_event`` persists (R-10); ``contact`` stays "" because
    ``output_blocked_reply`` already embeds the AIX contact.
    """
    frame = emit_done(turn, reply=kb_persona.output_blocked_reply(),
                      verdict=VERDICT_VERIFY_FAILED, tier=TIER_COMPOSER, contact="")
    turn.conn.commit()  # persist the savepoint'd guard_event + assistant row (R-10)
    return frame


# ── R-40 kill switch ─────────────────────────────────────────────────────────

#: ``done.tier`` / ``kb_message.tier`` of a turn the kill switch stopped (R-40).
TIER_PAUSED = "paused"


def kill_switch_gate(
    turn: KbTurn, cascade: Iterator[dict[str, Any]], *, surface: str,
) -> Iterator[dict[str, Any]]:
    """The ONE enforcement point of the kill switch (R-40, D-18): read the tenant's
    switch (every turn, from the DB, fail-closed) and either run ``cascade`` untouched
    or end the turn with the editable notice + contact.

    A paused turn calls no model and touches no cache; it is not a refusal (no
    ``kb_unanswered`` row) and not an answer: the ``done`` verdict is ``paused``
    (``kb_message.outcome`` via ``kb_turn_outcome.recording``), the assistant row keeps
    the notice for the transcript with ``verdict`` NULL (outside every verdict
    statistic) and ``message_id`` is withheld so no 👍/👎 can be posted on it.
    """
    from services.runtime.knowledge import kb_chat_switch as switch
    from services.runtime.migrations._kb_vocab import TURN_PAUSED

    state = switch.answering_state(turn.conn, turn.tenant_id)
    if state.answering:
        yield from cascade
        return
    cascade.close()  # never started: closing it runs nothing
    switch.record_paused(surface)
    logger.info("kb turn %s: paused by the kill switch (tenant %s, seeded=%s)",
                turn.turn_id, turn.tenant_id, state.seeded)
    try:
        store.insert_message(
            turn.conn, turn.tenant_id, turn.conversation_id, role="assistant",
            content=state.message, verdict=None, tier=TIER_PAUSED, intent=None)
    except Exception as exc:  # noqa: BLE001 — the notice is delivered either way
        logger.error("kb turn %s: paused-turn transcript row lost: %s", turn.turn_id, exc)
        try:
            turn.conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb turn %s: rollback failed", turn.turn_id, exc_info=True)
    yield {"event": "done", "data": {
        "reply": state.message, "verdict": TURN_PAUSED, "tier": TIER_PAUSED,
        "intent": None, "scope": None, "scope_options": [], "citations": [],
        "contact": state.contact, "turn_id": turn.turn_id,
        "conversation_id": turn.conversation_id, "message_id": None, "next_step": None,
        "standalone_question": None, "clarify_options": []}}


__all__ = [
    "REASON_COMPOSER_NO_ANSWER", "REASON_REWRITE_SENTINEL", "TIER_PAUSED",
    "annotate_sections", "compose", "history_rows", "kill_switch_gate", "model_history",
    "prior_assistant_replies", "retrieve", "rewrite_phase", "scope_phase", "t1_faq",
]
