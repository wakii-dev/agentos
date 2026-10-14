"""T-14 — progressive VERIFIED streaming for the T2 composer (OQ-9 b).

The pre-T-14 composer HELD the whole answer: it accumulated every token, ran the
deterministic verifier + the output guard once, and only then emitted a single
``delta``. Correct (R-5: never show unverified text) but the user stared at a
status line for the whole compose. B chose OQ-9 (b) — "làm hệ thống xịn xò, không
compromise": stream the answer **per verified sentence**, never a word that has
not already passed BOTH gates.

Harness mapping (``.kiro/steering/rules.md`` §0): this is an **Orchestration**
increment wrapped around the SAME **Validation** (the one verifier,
:func:`kb_answer_verify.verify_answer`) and **Security/Governance**
(:func:`guard.check_output`) components. Reliability still comes from the harness,
never from "a better prompt": a sentence is shown only once the deterministic
verifier proves its citations + numbers AND the output guard clears its batch.

The loop, per the spec:

* accumulate the unredacted model text (fail-closed on a leftover sentinel, as the
  held path did);
* whenever :func:`kb_answer_verify.stable_boundary` says a new complete unit is
  present (a finished sentence, or a closed list lead-in + its block), re-run the
  WHOLE-PREFIX verifier on it — cheap, no model — and advance the verified cut; a
  failure here is a real failure (open list blocks are held, never cut mid-way);
* once ``settings.stream_guard_batch_sentences`` verified sentences are pending
  (or at end of stream) run the output guard on that batch's display text; only
  after it allows do the ``delta`` frames go out — the persona opener (when the
  conversation's frame policy grants one, :func:`kb_persona.frame_for`) as its own
  first delta, then the batch, the closer at the very end; an EMPTY frame line is
  never emitted, so most answers start straight with content;
* any verifier failure or guard block STOPS emission and returns the terminal
  outcome; already-shown text was verified+guarded, so the caller's refusal
  ``done.reply`` safely replaces it (the FE swaps streamed text whenever
  ``verdict != answered``) — a shown sentence is never unverified.

Progress frames (``event: progress`` {stage, count?}) are emitted immediately so
the first byte reaches the browser in well under a second: ``found`` (hit count)
and ``composing`` before the model call, ``checking`` at the first verify/guard
pass. They are neutral UI chrome (labelled on the FE in ``kbLabels``), NOT the
persona's voice.

The terminal :class:`kb_answer_cache.ComposeOutcome` is produced only AFTER the
whole-answer verifier has run (cross-sentence checks, as today), so the cache
(R-1) still stores a fully-certified answer. Lives in its own module because
:mod:`kb_answer_stages` is at the 500-LOC guardrail.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from . import kb_answer_cache as cache_mod
from . import kb_answer_prompt as copy
from . import kb_answer_store as store
from . import kb_persona
from . import kb_tone
from .gateway import LeftoverSentinelError, stream_unredact
from .guard import SURFACE_KB_CHAT, check_output
from .injection_defense import defended_prompt
from .kb_answer_frames import citation_from_hit, mock_answer
from .kb_answer_verify import (
    REASON_LEFTOVER_SENTINEL,
    REASON_UNKNOWN_CITATION,
    count_content_sentences,
    stable_boundary,
    to_display_text,
    verify_answer,
)
from .llm_service import LLMService

logger = logging.getLogger("agentops.runtime.ai.kb_answer")

#: ``event: progress`` is UI chrome — a neutral status line, NOT the persona's
#: voice (labelled on the FE in ``kbLabels``). ``searching`` is carried by the
#: existing ``tool_call`` frame the cascade emits before retrieval; the T2 compute
#: emits the remaining three (``found`` with the hit count, ``composing`` before
#: the model call, ``checking`` at the first verify/guard pass).
PROGRESS = "progress"
STAGE_SEARCHING = "searching"
STAGE_FOUND = "found"
STAGE_COMPOSING = "composing"
STAGE_CHECKING = "checking"

#: ComposeOutcome reason for the composer's "no evidence" contract token — mirrors
#: ``kb_answer_stages.REASON_COMPOSER_NO_ANSWER`` (the emitter rebuilds the copy).
_REASON_NO_ANSWER = "composer_no_answer"


#: Prefix-verification failures that NO later text can repair ⇒ stop at once. Every
#: other reason (no marker yet, uncited lead-in, claim whose citing marker comes in
#: the next fragment) only HOLDS emission (golden 2026-10-12: treating them as
#: terminal raised verify_failed 49 → 188 on answers the full verifier accepts).
_TERMINAL_PREFIX_REASONS = frozenset({REASON_UNKNOWN_CITATION, REASON_LEFTOVER_SENTINEL})


def _batch_size() -> int:
    from services.api.config import settings

    return max(1, int(getattr(settings, "stream_guard_batch_sentences", 3)))


def _progress(stage: str, **extra: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"stage": stage}
    data.update(extra)
    return {"event": PROGRESS, "data": data}


def _delta(text: str) -> dict[str, Any]:
    return {"event": "delta", "data": {"text": text}}


def stream_compose(turn, hits, *, resolution, mock):
    """Progressive T2 compute: a generator of ``progress``/``delta`` frames that
    RETURNS the terminal :class:`kb_answer_cache.ComposeOutcome` (via ``yield from``).

    Builds the prompt, holds the model stream, and drives :func:`_emit_verified`.
    The caller (:func:`kb_answer_stages.compose`) turns the returned outcome into
    the authoritative ``done`` frame (and the R-1 cache write) through the one
    :func:`kb_answer_frames.emit_done` door — so persistence/metrics are unchanged.
    """
    from . import kb_answer_stages as stages  # lazy: avoid an import cycle

    yield _progress(STAGE_FOUND, count=len(hits))

    scope_label = (resolution.scope.label if resolution.scope
                   else ", ".join(s.label for s in resolution.options))
    user_prompt = copy.build_user_prompt(
        turn.red.redact_text(turn.search_question), hits, scope_label=scope_label)
    final_system, wrapped_user, events = defended_prompt(copy.SYSTEM_PROMPT, user_prompt)
    turn.security_events.extend(events)
    # Prior turns give the model the thread (R-09 bounded window), redacted.
    history = stages.model_history(turn)
    # TD-0315: park the pooled connection (commit) before the seconds-long model
    # stream, so the turn holds no DB slot during the LLM wait (re-leases lazily on
    # the output-guard writes). The user row is already committed by run_kb_turn.
    turn.conn.commit()
    stream = LLMService().complete_stream(
        feature=copy.KB_FEATURE,
        system_prompt=final_system,
        user_prompt=wrapped_user,
        metadata={
            "tenant_id": turn.tenant_id or "__default__",
            "dataset_kind": "synthetic",
            "turn_id": turn.turn_id,
            "conversation_id": turn.conversation_id,
            "redaction_applied": bool(turn.red.token_map.items()),
            "redaction_policy_key": "finance/p2_capture_spec_gen",
        },
        history=history or None,
        max_tokens=copy.MAX_TOKENS,
        mock=True if mock else None,
        mock_text=mock_answer(hits) if mock else None,
    )
    yield _progress(STAGE_COMPOSING)
    # G1: the persona frame is a function of the CONVERSATION (opener only on the
    # thread's first answered reply, closers sparse + never repeated), so the
    # prior assistant replies travel into BOTH the streamed frame and the final
    # ``wrap_reply`` — one list, read once (``history_rows`` memoizes it on the
    # turn), so the streamed preview stays byte-identical to ``done.reply``.
    prior_replies = stages.prior_assistant_replies(turn)
    outcome = yield from _emit_verified(
        turn, hits, stream, mock=mock, prior_replies=prior_replies)
    return outcome


def _emit_verified(turn, hits, stream, *, mock, prior_replies):
    """Core loop: accumulate → per-sentence verify → per-batch guard → emit.

    Yields ``progress``/``delta`` frames; RETURNS the terminal ComposeOutcome. The
    model's RAW text is accumulated (the verifier must see exactly what was
    written, incl. the ``[c:id]`` markers); the DISPLAY text (markers stripped,
    markdown flattened) is what ships, and only once verified AND guarded (R-5)."""
    question = turn.search_question
    batch_size = _batch_size()
    # ONE policy decides both frame lines (kb_persona.frame_for): usually there is
    # no opener at all, and an empty opener must never ship as a blank delta —
    # hence the ``and opener`` guard at the emission site below.
    opener, closer = kb_persona.frame_for(
        turn.turn_id, question=question, prior_replies=prior_replies)

    raw = ""
    verified_cut = 0          # raw verified up to here (per-sentence prefix verify)
    emitted_cut = 0           # raw whose DISPLAY has shipped (guarded)
    emitted_display = ""      # body display already shipped
    opener_sent = False
    checking_sent = False

    def _texts() -> Iterator[str]:
        for event in stream:
            if event.get("type") == "text":
                yield event.get("text") or ""

    pump = stream_unredact(_texts(), turn.red.token_map)
    done = False
    try:
        while not done:
            try:
                clean = next(pump)
            except StopIteration:
                clean, done = "", True
            if clean:
                raw += clean
                if copy.NO_ANSWER_TOKEN in raw:
                    # Evidence-based abstain (contract token) — no delta ever shipped.
                    return cache_mod.ComposeOutcome(
                        cache_mod.NO_ANSWER, reason=_REASON_NO_ANSWER)
            # Advance the verified cut over any newly-stable unit (R-6 per sentence).
            cut = stable_boundary(raw, final=done)
            if cut > verified_cut:
                res = verify_answer(raw[:cut], hits)
                if res.ok:
                    verified_cut = cut
                elif res.reason in _TERMINAL_PREFIX_REASONS:
                    # Cannot be repaired by text still to come (a marker naming a
                    # chunk outside this turn's evidence, an unrestorable sentinel).
                    logger.warning("kb turn %s: stream verify failed (%s) detail=%s",
                                   turn.turn_id, res.reason, res.detail)
                    return cache_mod.ComposeOutcome(
                        cache_mod.VERIFY_FAILED, reason=res.reason)
                # Otherwise HOLD: the prefix may still be completed by later text — a
                # list lead-in whose cited block has not arrived, or a sentence whose
                # marker opens the next fragment. Nothing ships until the prefix
                # verifies; the whole-answer verifier below is the terminal judge.
            # Ship a batch once enough verified sentences are pending (or at end).
            if verified_cut > emitted_cut:
                pending = count_content_sentences(raw[emitted_cut:verified_cut])
                if pending >= batch_size or done:
                    full_display = to_display_text(raw[:verified_cut])
                    batch_display = full_display[len(emitted_display):]
                    if batch_display.strip():
                        if not checking_sent:
                            yield _progress(STAGE_CHECKING)
                            checking_sent = True
                        # Output guard on the BATCH (R-4), skipped only in the
                        # deterministic mock dev path (no guard endpoint).
                        if not mock:
                            verdict = check_output(
                                question, batch_display, conn=turn.conn,
                                surface=SURFACE_KB_CHAT, tenant_id=turn.tenant_id,
                                turn_id=turn.turn_id)
                            if verdict.action != "allow":
                                logger.warning(
                                    "kb turn %s: output guard blocked a streamed "
                                    "batch (%s)", turn.turn_id, verdict.category)
                                return cache_mod.ComposeOutcome(cache_mod.GUARD_BLOCKED)
                        if not opener_sent and opener:
                            # ``opener`` is empty on all but a thread's first
                            # answered reply (G1) — then NO frame delta is sent at
                            # all, so the reply starts with its first content
                            # sentence instead of a blank line.
                            yield _delta(opener + ("\n\n" if batch_display else ""))
                            opener_sent = True
                        yield _delta(batch_display)
                        emitted_cut = verified_cut
                        emitted_display = full_display
    except LeftoverSentinelError as exc:
        # Fail-closed, gracefully: an unrestorable sentinel is a verification
        # failure of THIS answer, not an outage (same contract as the held path).
        logger.warning("kb turn %s: unresolved redaction sentinels %s",
                       turn.turn_id, exc.leftover)
        return cache_mod.ComposeOutcome(
            cache_mod.VERIFY_FAILED, reason=REASON_LEFTOVER_SENTINEL)

    answer = raw.strip()
    if not answer:
        return cache_mod.ComposeOutcome(cache_mod.NO_ANSWER, reason=_REASON_NO_ANSWER)
    # Whole-answer verifier (cross-sentence) runs at the end as today — and gives
    # the authoritative cited ids for the citations list + cache write.
    result = verify_answer(answer, hits)
    if not result.ok:
        logger.warning("kb turn %s: verify failed (%s) detail=%s",
                       turn.turn_id, result.reason, result.detail)
        return cache_mod.ComposeOutcome(cache_mod.VERIFY_FAILED, reason=result.reason)
    if closer:
        yield _delta("\n\n" + closer)

    # Persona frame added by CODE (closed list), never by the model (R-6/R-32); the
    # final display is byte-identical to the held path's, so done.reply == streamed.
    # Same ``prior_replies`` as the streamed frame above ⇒ the same frame decision.
    # ``body`` (pre-wrap) travels on the outcome because the CACHE may only store
    # the frame-less text — the frame belongs to this conversation, not to the
    # answer (G1, kb_answer_cache.cache_write). Not re-split from ``display``: one
    # value, computed once, so the two can never drift.
    body = to_display_text(answer)
    display = kb_persona.wrap_reply(
        body, turn_id=turn.turn_id, question=question, prior_replies=prior_replies)
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    citations = [citation_from_hit(by_id[cid]) for cid in result.cited_ids if cid in by_id]
    contact = store.owner_contact_for(
        turn.conn, turn.tenant_id, [c["document_id"] for c in citations])
    # R-32 persona observability: the answer is PROVEN grounded, so a stiff voice
    # must not withhold it — count + log only, never block (once per answer).
    kb_tone.post_check(display, turn_id=turn.turn_id)
    return cache_mod.ComposeOutcome(
        cache_mod.ANSWERED, reply=display, body=body,
        citations=tuple(citations), contact=contact,
        cited_chunk_ids=tuple(
            int(c["chunk_id"]) for c in citations if c.get("chunk_id") is not None),
    )


__all__ = [
    "PROGRESS", "STAGE_CHECKING", "STAGE_COMPOSING", "STAGE_FOUND", "STAGE_SEARCHING",
    "stream_compose",
]
