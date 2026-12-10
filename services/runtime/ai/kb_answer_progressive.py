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
(R-1) still stores a fully-certified answer. Between the two, the R-10
missing-condition audit (:mod:`kb_condition_audit`) may append one cited sentence
the answer left out — it re-runs this same verifier and the same output guard
before returning, so the invariant above is unchanged and a failed audit leaves
the certified answer byte-for-byte as it was. Lives in its own module because
:mod:`kb_answer_stages` is at the 500-LOC guardrail.
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from . import kb_answer_cache as cache_mod
from . import kb_answer_calc as calc_mod
from . import kb_answer_partial as partial_mod
from . import kb_answer_prompt as copy
from . import kb_answer_store as store
from . import kb_cell_coords as cell_coords
from . import kb_condition_audit as condition_audit
from . import kb_display
from . import kb_number_grounding as number_grounding
from . import kb_persona
from . import kb_tone
from . import kb_turn_outcome as turn_outcome
from . import kb_verify_salvage as salvage
from .gateway import LeftoverSentinelError, stream_unredact
from .guard import SURFACE_KB_CHAT, check_output
from .injection_defense import defended_prompt
from .kb_answer_frames import citation_from_hit, mock_answer
from .kb_answer_verify import (
    REASON_LEFTOVER_SENTINEL,
    REASON_UNKNOWN_CITATION,
    count_content_sentences,
    stable_boundary,
    verify_answer,
)
from .kb_llm_metadata import turn_llm_metadata
from .llm_service import LLMService

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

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
    from . import kb_answer_stages as stages, kb_turn_trace as trace_mod  # lazy: avoid an import cycle

    yield _progress(STAGE_FOUND, count=len(hits))

    scope_label = (resolution.scope.label if resolution.scope
                   else ", ".join(s.label for s in resolution.options))
    user_prompt = copy.build_user_prompt(
        turn.redacted_search_question, hits, scope_label=scope_label,
        calc_note=calc_mod.has_proven_calc(turn), cuts=trace_mod.trace_of(turn).cut_chunks)  # #2835 Q1 (b); R-7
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
        metadata=turn_llm_metadata(turn),  # #2859: the one per-turn metadata builder
        history=history or None,
        max_tokens=copy.MAX_TOKENS,
        temperature=copy.TEMPERATURE,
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
    # R-8: the figures the R-6 tools grounded for THIS turn, read ONCE so the
    # streamed prefix verifier, the whole-answer verifier, the salvage's re-verify
    # and the audit's re-verify all judge against the SAME evidence — a later pass
    # seeing fewer tool numbers would refuse an answer an earlier one certified.
    # ``()`` until the planner has a production call site (then one ``setattr`` on
    # ``kb_number_grounding.TURN_ATTR`` feeds it), which is why R-8 changed no
    # existing verdict.
    tool_numbers = number_grounding.from_turn(turn)
    # R-3 backstop: a legacy workbook passage still carries "### <sheet> · dòng 12",
    # so a grounded answer may copy that coordinate. The row LABELS of this turn's
    # evidence are known before the first token, which is what lets the scrub run
    # on every streamed prefix as well as on the final body.
    coord_labels = cell_coords.labels_from_hits(hits)
    # Both display-production sites below call the ONE gate
    # (:func:`kb_display.display_body`, R-10): markers/markdown out, coordinates
    # named (R-3), reader addressed as "anh chị" (R-9), punctuation normalised. It
    # is pure, idempotent and prefix-stable at a sentence boundary — which is
    # exactly what the preview/``done.reply`` byte-identity needs, and why the batch
    # slice off ``emitted_display`` holds.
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
                    # Evidence-based abstain (contract token). #2835 Q1 (a): with a
                    # proven computed total and nothing shown yet, code answers.
                    if emitted_display:
                        return cache_mod.ComposeOutcome(
                            cache_mod.NO_ANSWER, reason=_REASON_NO_ANSWER)
                    return (yield from _calc_fallback(
                        turn, hits, tool_numbers=tool_numbers, coord_labels=coord_labels,
                        mock=mock, frame=(opener, closer), prior_replies=prior_replies))
            # R-10: the partial-answer gap marker is never verified nor shown as
            # model text — the body without it is what every check below judges.
            body = partial_mod.body_of(raw, final=done)
            # Advance the verified cut over any newly-stable unit (R-6 per sentence).
            cut = stable_boundary(body, final=done)
            if cut > verified_cut:
                res = verify_answer(body[:cut], hits, question=question,
                                    tool_numbers=tool_numbers)
                if res.ok:
                    verified_cut = cut
                elif res.reason in _TERMINAL_PREFIX_REASONS:
                    # Cannot be repaired by text still to come (a marker naming a
                    # chunk outside this turn's evidence, an unrestorable sentinel).
                    turn_outcome.park_verification(
                        turn, reason=res.reason, offences=res.offending)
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
                pending = count_content_sentences(body[emitted_cut:verified_cut])
                if pending >= batch_size or done:
                    full_display = kb_display.display_body(
                        body[:verified_cut], coord_labels=coord_labels)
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
                                turn_id=turn.turn_id, shown=emitted_display)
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

    part = partial_mod.split(raw, question=question)
    answer = part.body
    if not answer or (part.gap is not None and not count_content_sentences(answer)):
        # A gap marker with nothing answered is the binary abstain (backlog row kept)
        # — unless a proven computed total lets code answer (#2835 Q1 (a)).
        if emitted_display:
            return cache_mod.ComposeOutcome(cache_mod.NO_ANSWER, reason=_REASON_NO_ANSWER)
        return (yield from _calc_fallback(
            turn, hits, tool_numbers=tool_numbers, coord_labels=coord_labels,
            mock=mock, frame=(opener, closer), prior_replies=prior_replies))
    # Whole-answer verifier (cross-sentence) runs at the end as today — and gives
    # the authoritative cited ids for the citations list + cache write.
    result = verify_answer(answer, hits, question=question, tool_numbers=tool_numbers)
    derived = 0   # #2884: sentences of a computed tail the salvage cut ⇒ say the gap
    if not result.ok:
        # R-7: one unprovable claim must not discard an answer whose OTHER
        # sentences are each proven (E-17: 10 of 17 verify_failed turns; wave 3:
        # 14 of 25 unsalvageable). The verifier is NOT relaxed — the offending
        # sentence is dropped only when the claim graph says nothing survives that
        # depends on it, and the SAME verifier re-runs on the remainder, which is
        # shown only if it passes in full. ``question`` is rule (e) ("does the
        # remainder still answer what was asked?") and ``tool_numbers`` keeps the
        # re-verify on the same evidence. Everything already streamed is a verified
        # prefix, so a salvaged body can only be SHORTER than what the user has
        # seen; the ``done`` frame is authoritative and the FE replaces streamed
        # text from it whenever the body differs (OQ-11 (a)).
        rescue = salvage.salvage(answer, hits, result, question=question,
                                 tool_numbers=tool_numbers)
        if not rescue.ok:
            # R-7 (4): the refusal and its ``kb_unanswered`` backlog row are
            # unchanged; what is NEW is that the turn records WHY in structure, so
            # the conjunction set can finally be measured on real turns
            # (:func:`kb_turn_outcome.park_verification` — no answer text, no PII).
            turn_outcome.park_verification(
                turn, reason=result.reason, offences=result.offending,
                outcome=rescue.outcome, shadow=rescue.shadow_outcome)
            logger.warning("kb turn %s: verify failed (%s) detail=%s salvage=%s",
                           turn.turn_id, result.reason, result.detail,
                           rescue.outcome)
            return cache_mod.ComposeOutcome(
                cache_mod.VERIFY_FAILED, reason=result.reason)
        logger.info("kb turn %s: pruned answer, dropped %d sentence(s) (%s)",
                    turn.turn_id, len(rescue.dropped), rescue.outcome)
        answer, result = rescue.text, rescue.result
        derived = len(rescue.dropped) if rescue.derived else 0
        # G6/#2884: text that changed after a prune is guarded before it can ship.
        body = kb_display.display_body(answer, coord_labels=coord_labels)
        seen = emitted_display if body.startswith(emitted_display) else ""
        if not mock and body[len(seen):].strip() and check_output(
                question, body[len(seen):], conn=turn.conn, surface=SURFACE_KB_CHAT,
                tenant_id=turn.tenant_id, turn_id=turn.turn_id, shown=seen).action != "allow":
            logger.warning("kb turn %s: output guard blocked a pruned body", turn.turn_id)
            return cache_mod.ComposeOutcome(cache_mod.GUARD_BLOCKED)
    # R-10: the frame is CODE's to write, not the model's. When this thread is
    # getting an opener and the model wrote its own frame-shaped line in front of
    # the answer, the reply would greet twice (the dialog gate's
    # ``conversations_with_multiple_openers``). The line is removed and the SAME
    # verifier re-proves what is left — it cannot pass a reduced check — and a
    # failure keeps the certified text byte-for-byte (:func:`kb_display.frame_strip`).
    # Done HERE and not in the stream: the heuristic needs to see that a body
    # follows the line, which an early prefix cannot show, and ``display_body``
    # must stay prefix-stable. So ``done.reply`` can be SHORTER than the preview on
    # an answered turn — sanctioned by OQ-11 (a), and the FE replaces the whole
    # bubble from ``done.reply`` (``useKbChat``), never patches it.
    unframed = kb_display.frame_strip(
        answer, adding_opener=bool(opener),
        verify=lambda text: verify_answer(text, hits, tool_numbers=tool_numbers))
    if unframed.line:
        logger.info("kb turn %s: dropped a model-written frame line (%r)",
                    turn.turn_id, unframed.line[:60])
        answer, result = unframed.text, unframed.result or result
    # R-10: the answer is now PROVEN grounded — which says nothing about what it
    # left OUT. One bounded audit over its own cited passages may append a missing
    # condition, but only as an ordinary cited sentence that has passed this same
    # verifier AND the output guard (:mod:`kb_condition_audit` does both before it
    # returns), so §4.6 holds: ``delta`` is text already cleared for release. Any
    # failure returns ``None`` and the certified answer ships untouched.
    audit = condition_audit.augment(
        turn, hits, answer=answer, result=result,
        coord_labels=coord_labels, mock=mock)
    if audit is not None:
        yield _delta(audit.delta)
        answer, result = audit.answer, audit.result
    # #2835: part (2) — the code-built calculation block, guarded like every batch
    # BEFORE it ships; or, when a calculation was attempted and no proven total
    # ships, the R-10 gap line + reason ``calc_not_computed`` (never silent).
    # #2878: the block is judged IN the answer it is appended to (``shown``) — alone,
    # a bare arithmetic block reads to the guard model as noise and is false-blocked.
    calc = calc_mod.calc_part(turn, hits, cited_ids=result.cited_ids, question=question,
                              derived=bool(derived))
    if calc.block is not None and not mock and check_output(
            question, calc.block, conn=turn.conn, surface=SURFACE_KB_CHAT,
            tenant_id=turn.tenant_id, turn_id=turn.turn_id,
            shown=kb_display.display_body(answer, coord_labels=coord_labels),
    ).action != "allow":
        logger.warning("kb turn %s: output guard held the calculation block", turn.turn_id)
        calc = calc_mod.CalcPart(gap=True)
        turn_outcome.park_calc_gap(turn, stage=calc_mod.STAGE_BLOCK_GUARDED)
    elif (calc.gap or calc.suspected) and not derived:
        turn_outcome.park_calc_gap(turn, said=calc.gap, stage=(
            calc_mod.STAGE_NO_TOTAL if calc.gap else calc_mod.STAGE_INTENT_ONLY))
    if calc.doubts:        # #2871: a formula left in doubt is withheld; the row says why
        turn_outcome.park_calc_doubt(turn, calc.doubts)
    turn_outcome.park_calc_withheld(turn, calc.withheld)
    if derived:  # #2884: parked last, so the row names the cut tail in any case
        turn_outcome.park_calc_gap(turn, said=calc.gap, stage=calc_mod.STAGE_DERIVED_CUT,
                                   detail=f"{salvage.OUTCOME_PRUNED_DERIVED};cut={derived}")
    if calc.block is not None:
        yield _delta("\n\n" + calc.block)
    # R-10: a PARTIAL answer says plainly what the passages do not cover — persona
    # copy appended by code AFTER verification (the phrase was proven fact-free).
    gap_line = part.gap_line() or calc.gap_line()
    if gap_line:
        yield _delta("\n\n" + gap_line)
    if closer:
        yield _delta("\n\n" + closer)

    # The persona frame is added by CODE (closed list), never by the model
    # (R-6/R-32), through the ONE display door (R-10) — which also drops a curated
    # line the model echoed before the frame goes on. Same ``prior_replies`` as the
    # streamed frame above ⇒ the same frame decision. ``body`` (pre-wrap) travels on
    # the outcome because the CACHE may only store the frame-less text — the frame
    # belongs to this conversation, not to the answer (G1,
    # kb_answer_cache.cache_write). Not re-split from ``display``: one value,
    # computed once, so the two can never drift.
    body = kb_display.display_body(answer, coord_labels=coord_labels)
    body = "\n\n".join(p for p in (body, calc.block, gap_line) if p)
    return _answered(turn, hits, body=body, result=result, prior_replies=prior_replies)


def _answered(turn, hits, *, body, result, prior_replies):
    """The ONE answered tail: frame, citations, contact, tone — for the composed
    answer and for the #2835 code-built fallback alike."""
    question = turn.search_question
    display = kb_display.display_reply(
        body, turn_id=turn.turn_id, question=question, prior_replies=prior_replies)
    by_id = {int(h["chunk_id"]): h for h in hits if h.get("chunk_id") is not None}
    citations = [citation_from_hit(by_id[cid], query=question)
                 for cid in result.cited_ids if cid in by_id]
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


def _calc_fallback(turn, hits, *, tool_numbers, coord_labels, mock, frame, prior_replies):
    """#2835 Q1 (a): the composer refused, yet a CHECKED ``kb_calc`` total exists.

    Part (1) is built by code (:func:`kb_answer_calc.fallback_text` — each passage
    operand quoted with its ``[c:id]``) and certified by the SAME verifier; part (2)
    is the calculation block — or, while showing is switched off (#2871), the gap
    line. The whole display passes the output guard before any delta ships.
    Anything missing ⇒ the refusal stands (``NO_ANSWER``)."""
    question = turn.search_question
    no_answer = cache_mod.ComposeOutcome(cache_mod.NO_ANSWER, reason=_REASON_NO_ANSWER)
    raw = calc_mod.fallback_text(turn)
    if not raw:
        return no_answer
    result = verify_answer(raw, hits, question=question, tool_numbers=tool_numbers)
    calc = calc_mod.calc_part(turn, hits, cited_ids=result.cited_ids, question=question) \
        if result.ok else calc_mod.CalcPart()
    part_two = calc.block or calc.gap_line()
    if not part_two:
        logger.info("kb turn %s: calc fallback not shippable (%s)", turn.turn_id,
                    result.reason)
        return no_answer
    body = kb_display.display_body(raw, coord_labels=coord_labels) + "\n\n" + part_two
    if not mock and check_output(question, body, conn=turn.conn, surface=SURFACE_KB_CHAT,
                                 tenant_id=turn.tenant_id,
                                 turn_id=turn.turn_id).action != "allow":
        return cache_mod.ComposeOutcome(cache_mod.GUARD_BLOCKED)
    if calc.gap:
        turn_outcome.park_calc_gap(turn, stage=calc_mod.STAGE_NO_TOTAL)
    if calc.doubts:
        turn_outcome.park_calc_doubt(turn, calc.doubts)
    turn_outcome.park_calc_withheld(turn, calc.withheld)
    logger.info("kb turn %s: composer declined; code-built calculation answer",
                turn.turn_id)
    opener, closer = frame
    if opener:
        yield _delta(opener + "\n\n")
    yield _delta(body)
    if closer:
        yield _delta("\n\n" + closer)
    return _answered(turn, hits, body=body, result=result, prior_replies=prior_replies)


__all__ = [
    "PROGRESS", "STAGE_CHECKING", "STAGE_COMPOSING", "STAGE_FOUND", "STAGE_SEARCHING",
    "stream_compose",
]
