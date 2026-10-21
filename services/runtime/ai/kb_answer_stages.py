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
:func:`t1_faq`              Stage T1 — published FAQ, verbatim, no LLM
:func:`retrieve`            hybrid retrieval through the ``knowledge.search``
                            TOOL (never the retriever directly)
:func:`annotate_sections`   adds ``section_id`` to the hits (R-31 needs a stable
                            section identity; the tool contract returns a path)
:func:`model_history`       redacted prior turns, as the model may see them
:func:`history_rows`        the turn's transcript (FRAME_LOOKBACK), read ONCE
                            and shared by every consumer
:func:`prior_assistant_replies`
                            what Tím already said this thread (persona frame, G1)
:func:`compose`             Stage T2 — stream, then verify deterministically
==========================  ===================================================
"""
from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_store as store
from . import kb_answer_cache as cache_mod
from . import kb_answer_progressive
from . import kb_persona
from . import kb_rewrite as rewrite_mod
from . import kb_scope as scope_mod
from .injection_defense import sanitize_input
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

    Deterministic and in-process (nothing reaches a model), so it runs on the
    sanitised but UNREDACTED text: the name regex masks "Còn Điện" as a person
    («NAME_1» máy), which hid the unit from the redacted path (2026-10-09).
    """
    from .kb_rewrite_switch import switch_unit_question

    question = turn.clean_question
    if len(question.split()) > rewrite_mod.SWITCH_MAX_WORDS:
        return None
    # The model window (not the wider frame-policy lookback): this deterministic
    # resolver has always looked at the last few turns, and widening its input
    # would change which prior question a bare "Còn X thì sao?" re-targets.
    rows = _model_window(turn)[:-1]
    candidate = switch_unit_question(question, rows, visible)
    if not candidate:
        return None
    history_text = "\n".join(str(r.get("content") or "") for r in rows)
    if rewrite_mod.validate_rewrite(candidate, question=question,
                                    history_text=history_text, scopes=visible):
        return None
    logger.info("kb turn %s: follow-up resolved by local unit switch", turn.turn_id)
    return rewrite_mod.Rewrite(question=candidate, standalone_question=candidate,
                               outcome=rewrite_mod.OUTCOME_APPLIED,
                               detail=(rewrite_mod.DETAIL_UNIT_SWITCH,))


def rewrite_phase(
    turn: KbTurn, *, visible: list[scope_mod.ScopeRow], mock: bool,
) -> rewrite_mod.Rewrite:
    """Resolve a follow-up against the thread, then VALIDATE the result (R-29).

    Mutates ``turn.search_question`` / ``turn.standalone_question`` so every later
    stage — retrieval, the scope dictionary, the composer prompt — works on the
    same question, and so every ``done`` frame of the turn reports it.

    The history handed over is the REDACTED model view (:func:`model_history`),
    i.e. exactly what the composer would get; raw user text never leaves the DB.
    """
    result = _local_unit_switch(turn, visible)
    if result is None:
        # TD-0315: read history, then PARK the pooled conn (commit) before the rewrite
        # model call — a turn must not hold a DB slot during the LLM wait (re-leases at
        # stage S). rewrite_question touches no DB; the user message is already committed.
        history = model_history(turn)
        turn.conn.commit()
        result = rewrite_mod.rewrite_question(
            question=turn.redacted_question, history=history, scopes=visible,
            tenant_id=turn.tenant_id, conversation_id=turn.conversation_id,
            turn_id=turn.turn_id, redaction_applied=bool(turn.red.token_map.items()),
            mock=mock, security_events=turn.security_events)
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
            return rewrite_mod.Rewrite(
                question=turn.clean_question, outcome=rewrite_mod.OUTCOME_INVALID,
                detail=(REASON_REWRITE_SENTINEL,),
            )
        turn.standalone_question = restored
        from .kb_query_norm import normalize_query

        turn.search_question = normalize_query(restored)
        logger.info("kb turn %s: rewrote follow-up (%s)", turn.turn_id, result.outcome)
    elif result.outcome != rewrite_mod.OUTCOME_SKIPPED:
        logger.info("kb turn %s: rewrite %s", turn.turn_id, result.outcome)
    return result


# ── stage S ──────────────────────────────────────────────────────────────────


def scope_phase(
    turn: KbTurn, *, visible: list[scope_mod.ScopeRow],
    chosen_scope_id: int | None, kept_scope_id: int | None,
) -> scope_mod.RequestedScope:
    """Stage S. Resolve what is KNOWN about the question's applicability (R-30).

    Bases in order: named in the question > chosen this turn > kept on the
    conversation > the asker's account. A DELIBERATE basis (named/chosen) is
    written back to ``kb_conversation.scope_id``, which is how naming another
    unit switches the thread for good and how the next turn inherits it without
    the client resending anything.
    """
    asker = scope_mod.AskerScope(turn.tenant_id, turn.department_codes)
    requested = scope_mod.resolve_requested_scope(
        asker, question=turn.search_question, visible=visible,
        chosen_scope_id=chosen_scope_id, kept_scope_id=kept_scope_id,
    )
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
    (R-17).

    R-32: the persona only WRAPS the answer (``kb_persona.faq_reply`` adds a
    deterministic opener/closer around it) — the curated text stays byte-for-byte
    a contiguous part of the reply, because a reviewed FAQ answer is the one place
    where no model and no tone rule may edit a word. Which frame lines appear is
    decided from what Tím already said in THIS conversation
    (:func:`prior_assistant_replies`, G1), so a thread never opens with the same
    canned greeting twice.

    On a REWRITTEN follow-up the stage offers the gate two formulations — the
    employee's own words first, then the rewrite (:func:`router.find_faq_for_turn`)
    — because the rewrite can graft the previous turn's premise onto a follow-up
    that already carried its own subject. The gate itself is unchanged, so this can
    only add recall. With no rewrite the two fold to one question and the caller's
    ``query_vector`` is reused, i.e. exactly one query as before.
    """
    from .kb_query_norm import normalize_query

    asked = normalize_query(turn.clean_question)
    faq = router.find_faq_for_turn(
        turn.conn, turn.tenant_id,
        formulations=(((asked, None), (turn.search_question, query_vector))
                      if asked != turn.search_question else ((asked, query_vector),)),
        groups=turn.groups, roles=turn.roles,
        scope_ids=[requested.scope.id] if requested.scope else None,
    )
    if faq is None or not faq.answer.strip():
        return None
    own_wording = bool(turn.standalone_question) and faq.matched_question != turn.search_question
    if own_wording:
        logger.info("kb turn %s: T1 answered from the employee's own wording, "
                    "not the rewrite", turn.turn_id)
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
    if own_wording:  # TD-0342: "Mình hiểu câu hỏi là …" must show what was ANSWERED
        turn.standalone_question = turn.clean_question
    return emit_done(
        turn,
        reply=copy.faq_reply(
            faq.answer, turn_id=turn.turn_id, question=turn.search_question,
            prior_replies=prior_assistant_replies(turn)),
        verdict=VERDICT_ANSWERED, tier=TIER_FAQ,
        resolution=resolution, citations=[citation_from_faq(faq)],
        contact=faq.owner_contact,
    )


# ── retrieval ────────────────────────────────────────────────────────────────


def retrieve(
    turn: KbTurn, requested: scope_mod.RequestedScope, *, top_n: int,
) -> list[dict[str, Any]]:
    """Hybrid retrieval through the ``knowledge.search`` TOOL (R-11), not the
    retriever directly — one function serves the chatbot and MCP, so the ACL and
    lifecycle guarantees cannot diverge between the two surfaces."""
    from services.runtime.knowledge.search_tool import KbPrincipal, knowledge_search

    principal = KbPrincipal(
        tenant_id=turn.tenant_id, groups=tuple(turn.groups), roles=tuple(turn.roles),
    )

    def search(query: str) -> list[dict[str, Any]]:
        return knowledge_search(
            principal=principal, conn=turn.conn, query=query,
            scope_ids=[requested.scope.id] if requested.scope else None, top_n=top_n)

    hits = search(turn.search_question)
    asked = (turn.clean_question or "").strip()
    if not turn.standalone_question or not asked or asked == turn.search_question:
        return hits
    # TD-0341: a rewrite can graft the previous turn's premise onto a follow-up that
    # already named its own subject — search the employee's own words too (as T1 does).
    return merge_formulation_hits(hits, search(asked), top_n=top_n)


def merge_formulation_hits(
    *legs: list[dict[str, Any]], top_n: int,
) -> list[dict[str, Any]]:
    """One hit list from several wordings of the same question: per chunk the
    best-scoring hit (scores stay on the retriever's scale, so the evidence floor still
    applies), lexical support kept if ANY wording had it; best score first."""
    best: dict[Any, dict[str, Any]] = {}
    for leg in legs:
        for hit in leg:
            cid, held = hit.get("chunk_id"), best.get(hit.get("chunk_id"))
            if held is None or float(hit["score"]) > float(held["score"]):
                keep = dict(hit)
                if held is not None and keep.get("fts_rank") is None:
                    keep["fts_rank"], keep["fts_score"] = held.get("fts_rank"), held.get("fts_score")
                best[cid] = keep
            elif held.get("fts_rank") is None and hit.get("fts_rank") is not None:
                held["fts_rank"], held["fts_score"] = hit["fts_rank"], hit.get("fts_score")
    ordered = sorted(best.values(), key=lambda h: (-float(h["score"]), str(h.get("chunk_id"))))
    return ordered[: max(1, int(top_n))]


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


# ── history for the model ────────────────────────────────────────────────────

#: Where :func:`history_rows` memoizes the turn's transcript rows. A private
#: attribute on the turn instance (``KbTurn`` is a plain dataclass, so this is a
#: normal attribute) rather than a declared field, because the field belongs on
#: ``KbTurn`` in :mod:`kb_answer_frames` — out of this change's file scope, logged
#: as tech debt. The lifetime is exactly the turn's, so nothing leaks.
_HISTORY_ATTR = "_kb_history_rows"


def history_rows(turn: KbTurn) -> list[dict[str, Any]]:
    """The turn's transcript — read ONCE per turn, at :data:`store.FRAME_LOOKBACK`.

    Several stages need the thread (the rewrite, the model prompt, and the
    persona's frame policy). They all go through here so one turn costs ONE
    ``kb_message`` read instead of one per consumer. Safe to memoize: the rows
    cannot change during a turn — the user row is written (and committed) by
    ``run_kb_turn`` before the cascade starts, and the assistant row is written at
    ``emit_done``, i.e. after every consumer has read it.

    WIDTH: the CONVERSATION's rows, not the model's last-6 window. The frame policy
    asks a conversation-wide question ("has Tím greeted in this thread yet?"), and
    the narrow window answered it wrong from the 4th turn on — the greeting had
    scrolled out, so the policy concluded "first answer" and greeted again
    (kb-dialog-quality G1). The model's window is derived from these same rows by
    :func:`_model_window`, so widening the read added no query and changed nothing
    about what the model sees.
    """
    rows = getattr(turn, _HISTORY_ATTR, None)
    if rows is None:
        rows = store.list_messages(
            turn.conn, turn.tenant_id, turn.conversation_id,
            limit=store.FRAME_LOOKBACK, newest=True)
        setattr(turn, _HISTORY_ATTR, rows)
    return rows


def _model_window(turn: KbTurn) -> list[dict[str, str]]:
    """The model's bounded window ``[{role, content}]``, trimmed from the rows
    :func:`history_rows` already holds — :func:`store.trim_history_window`, the
    SAME three steps ``store.history_for_model`` applies, so what the model sees is
    unchanged. The last row is this turn's own question."""
    return store.trim_history_window(history_rows(turn))


def prior_assistant_replies(turn: KbTurn) -> list[str]:
    """What Tím already SAID in this conversation (oldest → newest), raw text.

    Feeds the persona's frame policy (:func:`kb_persona.frame_for`, G1): an opener
    only on the thread's first answered reply, and never a closer this thread has
    already used. Read from the FULL :func:`history_rows` lookback rather than the
    model window, so a thread is greeted once however long it runs.

    Raw (not redacted) on purpose — these strings never leave the process; they are
    only matched against the closed frame list, and a redaction sentinel in the
    middle of a body would not change that match.
    """
    return [
        str(row.get("content") or "")
        for row in history_rows(turn)
        if row.get("role") == "assistant"
    ]


def model_history(turn: KbTurn) -> list[dict[str, str]]:
    """Prior turns as the MODEL may see them: injection-sanitised + redacted.

    R-08 / ADR-0050 §6 require the question **and the history** to be redacted
    before any LLM call — the stored transcript keeps the employee's own raw words,
    but a name or phone number they typed two turns ago must not travel to the
    provider either. Redaction uses THIS turn's shared ``TurnRedaction`` map, so
    ``stream_unredact`` can still restore a sentinel the model echoes back.

    The last row is the question of this very turn (persisted before streaming);
    it is dropped here because it rides in the per-turn envelope instead.
    """
    rows = _model_window(turn)
    out: list[dict[str, str]] = []
    for row in rows[:-1]:
        text = str(row.get("content") or "")
        if row.get("role") == "user":
            text, events = sanitize_input(text)
            turn.security_events.extend(events)
        clean = turn.red.redact_text(text).strip()
        if clean:
            out.append({"role": str(row.get("role") or "user"), "content": clean})
    # Messages API requires the first history row to be a user turn.
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


# ── stage T2 ─────────────────────────────────────────────────────────────────


def compose(
    turn: KbTurn, hits: list[dict[str, Any]], *,
    resolution: scope_mod.ScopeResolution, mock: bool,
    cache_scope_id: int | None = None, cache_eligible: bool = False,
) -> Iterator[dict[str, Any]]:
    """Stage T2. Progressive VERIFIED streaming (T-14 / OQ-9 b).

    Drives :func:`kb_answer_progressive.stream_compose`, which emits ``progress``
    + per-verified-sentence ``delta`` frames and RETURNS the terminal
    :class:`kb_answer_cache.ComposeOutcome`. Every shipped word has already passed
    BOTH the deterministic verifier AND the output guard (R-5), so a later
    failure's refusal ``done.reply`` safely replaces what the FE previewed (it
    swaps streamed text whenever ``verdict != answered``) — a shown sentence is
    never unverified. On ``ANSWERED`` and when eligible, the certified answer is
    written to the cache (R-1) so a repeat skips the composer (served buffered by
    :func:`kb_answer_cache.emit_hit`). ``cache_eligible`` is false for
    section-pinned turns and mock mode; the key scope is the pre-retrieval
    ``cache_scope_id``.

    T-14 note: live per-sentence streaming is a generator the caller iterates, so
    this path no longer wraps the compute in ``compose_singleflight`` (a generator
    cannot be shared through singleflight's value-returning ``compute``).
    Cross-TIME dedup — the dominant win — is unchanged via the verified-answer
    cache; concurrent-identical-miss dedup within the compose window is left as
    tech-debt (restore via a generator-aware singleflight; ``compose_singleflight``
    stays intact + unit-tested for that).
    """
    outcome = yield from kb_answer_progressive.stream_compose(
        turn, hits, resolution=resolution, mock=mock)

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
        contact = store.owner_contact_for(
            turn.conn, turn.tenant_id, [h.get("document_id") for h in hits])
        yield refuse(turn, tier=TIER_COMPOSER, verdict=VERDICT_ABSTAINED,
                     body=copy.REFUSAL_NO_EVIDENCE, reason=REASON_COMPOSER_NO_ANSWER,
                     resolution=resolution, contact=contact)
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


__all__ = [
    "REASON_COMPOSER_NO_ANSWER", "REASON_REWRITE_SENTINEL", "annotate_sections",
    "compose", "history_rows", "model_history", "prior_assistant_replies",
    "retrieve", "rewrite_phase", "scope_phase", "t1_faq",
]
