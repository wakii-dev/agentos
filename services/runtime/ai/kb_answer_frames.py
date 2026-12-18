"""Turn state + ``done``-frame assembly for the KB answer cascade.

Split out of :mod:`services.runtime.ai.kb_answer` so the cascade file stays inside
the 500-LOC guardrail and so the **SSE contract shape** lives in exactly one
place: every tier (T1 FAQ, evidence gate, needs_scope, T2) emits its ``done``
frame through :func:`emit_done`, which is also the single site that persists the
assistant ``kb_message`` row and records the tier metric. A new tier therefore
cannot forget persistence or produce a different field set.

``done.data`` (pinned, spec §API):

    {reply, verdict, tier, intent, scope|null, scope_options[], citations[],
     contact, turn_id, conversation_id, message_id|null, standalone_question|null,
     clarify_options[]}

``conversation_id`` + ``message_id`` are what let the FE attach feedback and keep
the URL (``/kb-chat/:conversationId``) without re-reading the transcript (T-23).

The resolved scope is ALSO persisted on the ``kb_message`` row, so reopening a
conversation shows each answer's own "Áp dụng cho" label (R-17) instead of the
conversation's current standing choice, which changes over time. The same holds
for the R-29 rewrite and the R-31 option list: both ride on the row, so a
reopened transcript shows what THAT turn actually did.

Both ask-backs (``needs_scope``, ``needs_clarify``) go through this module too,
which is where the R-31 budget is enforced — one door, so a new ask-back cannot
forget the limit.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from services.runtime.knowledge import conflict_gate
from services.runtime.knowledge.kb_regression_identity import is_replay_actor
from . import kb_answer_calc as calc_mod
from . import kb_answer_citations as citation_gate
from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_store as store
from . import kb_cell_coords as cell_coords
from . import kb_clarify as clarify
from . import kb_contact
from . import kb_intent_guards as guards
from . import kb_persona
from . import kb_rewrite_carry as carry_mod
from . import kb_scope as scope_mod
from . import kb_turn_outcome as outcome_mod
from . import kb_unanswered_diagnosis as unanswered_diagnosis
from .chat_turn_redaction import TurnRedaction

logger = logging.getLogger("agentos.runtime.ai.kb_answer")

#: Cascade tiers — mirrored in ``knowledge.metrics.ANSWER_TIERS`` (bounded labels).
TIER_SCOPE = "S_scope"
TIER_SMALLTALK = "T0_smalltalk"
TIER_OUT_OF_SCOPE = "T0_out_of_scope"
TIER_ACTION = guards.ACTION_TIER
TIER_FAQ = "T1_faq"
TIER_GATE = "T1_gate"
TIER_COMPOSER = "T2"
#: Verified-answer cache replay (spec ``llm-cache-and-serving`` R-1): a prior T2
#: answer re-served from Redis after a per-asker ACL re-check + source-version
#: revalidation. A SEPARATE tier from ``T2`` so the cost saving is a MEASURED fact
#: (listed in ``knowledge.metrics.ANSWER_TIERS``), but the verdict stays ``answered``
#: and the ``done`` frame is byte-identical to a fresh T2 answer — the FE renders by
#: ``verdict``/``reply``/``citations``, never ``tier``.
TIER_CACHE = "T2_cache"
#: Platform content guard blocked the INPUT (R-1/R-3): the turn ends before any
#: rewrite/retrieval/LLM, with the surface persona's refusal copy and verdict
#: ``abstained``. Not in ``ANSWER_TIERS`` yet, so ``record_answer`` folds it into
#: ``tier="other"`` (same as TIER_CLARIFY below) — the guard's OWN metric
#: (``agentos_guard_decision_total{surface,direction,category,action}``) carries
#: the per-category observability, so the answer-tier series stays low-cardinality.
TIER_GUARD_INPUT = "G_input"
#: R-31: ask back inside ONE scope (section ambiguity) / ask-back budget spent.
#: NOTE for the metrics owner: ``ANSWER_TIERS`` does not list these two yet, so
#: ``record_answer`` folds them into ``tier="other"`` (the verdict label still
#: separates them). Adding them there restores per-tier latency.
TIER_CLARIFY = "T1_clarify"
TIER_ASK_LIMIT = "S_ask_limit"

#: Verdicts — mirrored in the ``kb_message.verdict`` CHECK constraint.
VERDICT_ANSWERED = "answered"
VERDICT_ABSTAINED = "abstained"
VERDICT_VERIFY_FAILED = "verify_failed"
VERDICT_NEEDS_SCOPE = "needs_scope"
VERDICT_NEEDS_CLARIFY = "needs_clarify"

#: Backlog reason when the ask-back budget stops a turn (R-31) — a question the
#: assistant asked about 5 times and never answered IS a documentation gap.
REASON_ASK_BACK_LIMIT = "ask_back_limit"

#: R-15 — the two classes that are NOT a documentation hole: "giá cổ phiếu hôm
#: nay" (the KB will never hold it) and "em còn bao nhiêu ngày phép" (a TOOL
#: answers it — spec D-4). Both used to leave through the gap door: measured on
#: the retrieval bench 2026-10-16, 8/8 ``out_of_scope`` and 7/9 ``transactional``
#: turns filed a hole while the per-kind pass-rate sat at 1.0.
REASON_OFF_CORPUS = "off_corpus_question"
REASON_OWN_RECORD = "own_record_question"

#: Reasons that PROVE the turn is in-domain, so :func:`_not_a_gap` must not touch
#: them: an open conflict means two documents DO answer and disagree, the ask-back
#: budget means we asked five times. ``verify_failed`` is excluded by its VERDICT.
#: The literal is imported from the owning module so it cannot drift.
_IN_DOMAIN_REASONS = frozenset({
    REASON_ASK_BACK_LIMIT, conflict_gate.REASON_OPEN_CONFLICT,
})

#: Mock-mode excerpt budget. Trimmed on a whitespace boundary so a grouped number
#: ("450.000") is never cut in half — a half number would be an UNGROUNDED claim
#: and the verifier would (correctly) reject the keyless answer.
MOCK_EXCERPT_CHARS = 280


@dataclass
class KbTurn:
    """Everything one turn needs. Identity fields come from the verified
    principal — never from the message body."""

    conn: Any
    tenant_id: str
    user_sub: str
    conversation_id: str
    question: str
    clean_question: str
    groups: list[str]
    roles: list[str]
    turn_id: str
    locale: str
    red: TurnRedaction
    started: float
    department_codes: tuple[str, ...] = ()
    intent: str = router.INTENT_POLICY
    security_events: list[str] = field(default_factory=list)
    #: R-29 — the standalone rewrite used for retrieval, ``""`` when the raw
    #: question needed none. Set by the rewrite stage before stage S, so every
    #: ``done`` frame of the turn carries it.
    standalone_question: str = ""
    #: D-8 — how the rewrite stage resolved this turn (``kb_message.turn_state``,
    #: :func:`kb_conversation_state.turn_state_payload`); ``{}`` = not recorded.
    turn_state: dict[str, Any] = field(default_factory=dict)
    #: The question retrieval + the scope protocol actually ran on (the rewrite
    #: when there is one, else the sanitised question).
    search_question: str = ""
    #: True once the turn read external or unscanned text (Guard Plane).
    tainted: bool = False

    def __post_init__(self) -> None:
        if not self.search_question:
            from .kb_query_norm import normalize_query

            self.search_question = normalize_query(self.clean_question,
                                                   tenant_id=self.tenant_id or None)

    @property
    def redacted_question(self) -> str:
        """The question as the model (and the unanswered backlog) may see it."""
        return self.red.redact_text(self.clean_question)

    @property
    def redacted_search_question(self) -> str:
        """``search_question`` through the turn's ONE redactor (#2822): the only
        text a frame may echo back to the employee (refusal topic, ask-back)."""
        return self.red.redact_text(self.search_question)

    def elapsed(self) -> float:
        return time.perf_counter() - self.started


# ── citations (builders + the answered-turn gate live in kb_answer_citations) ──
from .kb_answer_citations import citation_from_faq, citation_from_hit  # noqa: E402, F401


# ── frames ───────────────────────────────────────────────────────────────────


def emit_done(
    turn: KbTurn,
    *,
    reply: str,
    verdict: str,
    tier: str,
    resolution: scope_mod.ScopeResolution | None = None,
    citations: list[dict[str, Any]] | None = None,
    contact: str = "",
    clarify_options: tuple[clarify.ClarifyOption, ...] = (),
) -> dict[str, Any]:
    """Persist the assistant row, record the tier metric, build the ``done`` frame.

    The transcript write is best-effort AT THIS POINT: the reply has already streamed to
    the user, so failing the turn over a row write would discard a delivered answer. It is
    logged at ERROR because a lost row breaks history. ``message_id`` is then ``None`` —
    the FE must treat feedback as unavailable rather than posting against an id that does
    not exist.

    R-5 (spec ``kb-quality-wave-2``): also the FRAME BOUNDARY enforcing the cell-coordinate
    invariant (:func:`kb_cell_coords.scrub_frame`) BEFORE the row is written, so the chip,
    excerpt, buttons, scope labels, stored transcript and every later reader are clean from
    ONE place (metric action ``frame``). R-13 (``kb-harness-hardening``): the turn's
    statistics dimensions ride on the same row (:func:`kb_turn_outcome.dimensions`), so no
    tier can forget them either. T-11: and the citation gate — :mod:`kb_answer_citations`.
    """
    from services.runtime.knowledge import metrics as kb_metrics

    if verdict == VERDICT_ANSWERED:  # no answered turn without a source (B 2026-10-21)
        citations = citation_gate.valid_citations(citations)
        if not citations:
            return citation_gate.held_frame(turn, resolution, tier=tier)
    scope = resolution.scope if resolution else None
    options = resolution.options if resolution else ()
    clarify_data = [o.as_option() for o in clarify_options]
    data: dict[str, Any] = {
        "reply": reply,
        "verdict": verdict,
        "tier": tier,
        "intent": turn.intent,
        "scope": scope.as_option() if scope else None,
        "scope_options": [s.as_option() for s in options],
        "citations": list(citations or []),
        "contact": contact,
        "turn_id": turn.turn_id, "conversation_id": turn.conversation_id,
        "message_id": None,
        "next_step": guards.leave_next_step(tier, turn),
        "standalone_question": turn.standalone_question or None,
        "clarify_options": clarify_data,
        # #2863: the proven kb_calc runs behind a code-built calculation block, so
        # the golden scorer re-judges the block instead of reading it as prose.
        "calc_runs": calc_mod.calc_runs(turn) if verdict == VERDICT_ANSWERED else [],
    }
    # R-5 frame boundary — before persistence, so the stored row is clean too.
    cell_coords.scrub_frame(data, cell_coords.labels_from_hits(data["citations"]))
    category_id, codes = outcome_mod.dimensions(turn, data["citations"])
    try:
        data["message_id"] = store.insert_message(
            turn.conn, turn.tenant_id, turn.conversation_id, role="assistant",
            content=data["reply"], citations=data["citations"], verdict=verdict,
            tier=tier, intent=turn.intent, scope_id=scope.id if scope else None,
            standalone_question=turn.standalone_question, next_step=data["next_step"],
            clarify_options=data["clarify_options"],
            category_id=category_id, department_codes=codes,
            turn_state=getattr(turn, "turn_state", None),
        )
    except Exception as exc:  # noqa: BLE001 — see docstring; never retract a delivered turn
        logger.error("kb turn %s: assistant row lost (turn delivered): %s",
                     turn.turn_id, exc)
        try:
            turn.conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb turn %s: rollback failed", turn.turn_id, exc_info=True)
    kb_metrics.record_answer(tier, verdict, turn.elapsed())
    return {"event": "done", "data": data}


def _not_a_gap(turn: KbTurn, verdict: str, reason: str) -> tuple[str, str, str] | None:
    """R-15: ``(tier, body, reason)`` when this refusal is NOT a documentation gap.

    Read ONLY on the already-failed path, and only for a plain ``abstained``
    refusal whose reason does not itself prove the question is in-domain — so it
    can never cost an answer, only a refusal's wording and a backlog row (cost
    argument in :mod:`kb_intent_guards`). ``turn.intent`` is NOT rewritten (the
    metric reads it); the outcome rides on the TIER, which already separates
    "outside my scope" from "no evidence".
    """
    if verdict != VERDICT_ABSTAINED or reason in _IN_DOMAIN_REASONS:
        return None
    question = turn.search_question or turn.clean_question
    if guards.asks_about_own_record(question):
        # Spec D-4: replaced by the leave tools' own "chưa kết nối, đi đâu tiếp"
        # once 2-G registers them — never a policy figure as the asker's balance.
        return TIER_ACTION, copy.ACTION_NOT_SUPPORTED_REPLY, REASON_OWN_RECORD
    kind = guards.off_corpus_class(question)
    if not kind:
        return None
    logger.info("kb turn %s: off-corpus (%s) — not a documentation gap",
                turn.turn_id, kind)
    return TIER_OUT_OF_SCOPE, copy.OUT_OF_SCOPE_REPLY, f"{REASON_OFF_CORPUS}:{kind}"


def refuse(
    turn: KbTurn,
    *,
    tier: str,
    verdict: str,
    body: str,
    reason: str,
    resolution: scope_mod.ScopeResolution | None = None,
    contact: str = "",
    top_score: float | None = None,
    log_backlog: bool = True,
) -> dict[str, Any]:
    """Standard refusal (R-07): reply + contact hint, backlog row, ``done`` frame.

    ``log_backlog=False`` is for refusals that are NOT a knowledge gap (greeting,
    unsupported action) — the backlog drives "add a document", so polluting it
    would hide the real gaps. The turn's INTENT enforces the same rule generically
    inside :func:`~services.runtime.ai.kb_answer_store.log_unanswered`, so a tier
    that forgets this flag still cannot file a vent as a documentation gap. R-15
    adds the two classes that gate cannot see (:func:`_not_a_gap`), and tells the
    employee which of the two it was.

    R-5 (spec ``kb-clarify-intent-first``): the "no evidence" body is re-rendered
    to NAME what the employee asked about — "chưa thấy chỗ nào nói rõ **về nghỉ
    phép năm**" instead of "về việc này" — because a generic refusal after a
    4-button ask-back reads like the assistant did not even understand the
    question. Also HERE, so no tier can emit a topic-less version; the topic is a
    VERBATIM phrase of the user's own sentence (:func:`kb_clarify.topic_phrase`,
    which returns ``""`` rather than anything it cannot vouch for).
    """
    reclassified = _not_a_gap(turn, verdict, reason)
    if reclassified is not None:
        tier, body, reason = reclassified
    elif log_backlog and not is_replay_actor(turn.user_sub):  # R-3: replay ≠ an employee
        row_id = store.log_unanswered(
            turn.conn, turn.tenant_id, question_redacted=turn.redacted_question,
            reason=reason, stopped_at_tier=tier, top_score=top_score,
            intent=turn.intent,
        )
        # kb-learning-loop R-1/R-2: the turn's trace + cause group onto that row.
        unanswered_diagnosis.record(turn, row_id, reason=reason, tier=tier, verdict=verdict)
    said = kb_persona.with_topic(body, carry_mod.quoted_topic(turn.redacted_search_question))
    return emit_done(
        turn, reply=said + kb_contact.note_for(contact) + copy.contact_line(contact),
        verdict=verdict, tier=tier, resolution=resolution, contact=contact,
    )


def _ask_back_spent(turn: KbTurn) -> bool:
    """Has this question already been asked back :data:`clarify.MAX_CLARIFY` times?

    Counts BOTH ask-back verdicts: from the employee's side "which unit?" and
    "which case?" are the same experience, and R-31 caps the experience, not one
    particular branch. A read failure is treated as "budget left" — losing an
    answer because a count could not be read would be worse than one extra
    question.
    """
    try:
        count = store.count_ask_backs(
            turn.conn, turn.tenant_id, turn.conversation_id,
            verdicts=clarify.ASK_BACK_VERDICTS,
        )
    except Exception as exc:  # noqa: BLE001 — observe + fail OPEN (see docstring)
        logger.warning("kb turn %s: ask-back count unavailable: %s", turn.turn_id, exc)
        return False
    return clarify.exhausted(count)


def _ask_limit_frame(
    turn: KbTurn, resolution: scope_mod.ScopeResolution | None, contact: str,
) -> dict[str, Any]:
    """R-31 "quá ngưỡng ⇒ dừng, chỉ đầu mối liên hệ": stop asking, hand over.

    Logged in the backlog: a question the assistant asked about five times and
    never answered is a real documentation/UX gap, not just a chat dead end.
    """
    return refuse(
        turn, tier=TIER_ASK_LIMIT, verdict=VERDICT_ABSTAINED,
        body=copy.ASK_BACK_LIMIT_REPLY, reason=REASON_ASK_BACK_LIMIT,
        resolution=resolution, contact=contact,
    )


def _echoable(turn: KbTurn, span: Any) -> str:
    """``span`` when the turn's redactor leaves it unchanged, else ``""`` (#2822).

    A span holding personal data is never quoted back — not even as a sentinel —
    so :func:`kb_persona.slot_ask_reply` falls back to the generic copy. "Holding"
    = a value this turn's map already masked IN CONTEXT (the span alone may lack
    the context that made it a name), or one the redactor masks in the span."""
    text = " ".join(str(span or "").split())
    masked = any(original and original in text
                 for _token, original in turn.red.token_map.items())
    return text if text and not masked and turn.red.redact_text(text) == text else ""


def rewrite_unclear_frame(turn: KbTurn) -> dict[str, Any]:
    """R-29 fallback: the follow-up could not be resolved against the thread.

    Deliberately the SAME verdict as a section ask-back (``needs_clarify``) and
    therefore the same budget: from the user's side it is one more "the bot asked
    again", and the fix is the same — say it in full. No options, because there is
    nothing to choose between; no backlog row, because nothing is missing from the
    KB. Never a guessed question (R-29 "vi phạm … ⇒ hỏi lại, không đoán").
    """
    if _ask_back_spent(turn):
        return _ask_limit_frame(turn, None, contact="")
    # D-12 (#2817): a slot the data could not decide is asked back in the thread's
    # own words; anything else keeps the generic "say it in full" copy.
    slot = (getattr(turn, "turn_state", None) or {}).get("slot") or {}
    reply = (kb_persona.slot_ask_reply(_echoable(turn, slot.get("subject")),
                                       _echoable(turn, slot.get("condition")))
             if slot.get("decision") == "ask" else copy.REWRITE_UNCLEAR_REPLY)
    return emit_done(turn, reply=reply, verdict=VERDICT_NEEDS_CLARIFY, tier=TIER_CLARIFY)


def needs_scope_frame(
    turn: KbTurn, resolution: scope_mod.ScopeResolution,
) -> dict[str, Any]:
    """ADR-0054 §2: ask back with a CLOSED option list, never pick a scope.

    No ``kb_unanswered`` row: the KB does have an answer, it only needs the
    applicability — that is a clarification, not a documentation gap.
    """
    if _ask_back_spent(turn):
        return _ask_limit_frame(turn, resolution, contact="")
    options = [s.as_option() for s in resolution.options]
    return emit_done(
        turn, reply=copy.NEEDS_SCOPE_REPLY + copy.scope_options_line(options),
        verdict=VERDICT_NEEDS_SCOPE, tier=TIER_SCOPE, resolution=resolution,
    )


def needs_clarify_frame(
    turn: KbTurn,
    resolution: scope_mod.ScopeResolution,
    options: tuple[clarify.ClarifyOption, ...],
    *,
    contact: str = "",
) -> dict[str, Any]:
    """R-31: within one scope the evidence covers several CASES — ask which one.

    Same posture as :func:`needs_scope_frame`: a closed list, no backlog row (the
    documents exist and answer; only the case is open), and no LLM call — the
    option labels are the question.

    R-3 (spec ``kb-clarify-intent-first``): the ask-back NAMES the subject ("Về
    nghỉ phép năm thì …") and the buttons are the cases' distinguishing words, not
    raw section headings — :func:`kb_clarify.detect` builds those, this frame only
    renders them. The list already ENDS with the R-4 escape option, so the closed
    list can never corner the user.
    """
    if _ask_back_spent(turn):
        return _ask_limit_frame(turn, resolution, contact)
    asked = kb_persona.with_topic(
        copy.NEEDS_CLARIFY_REPLY, carry_mod.quoted_topic(turn.redacted_search_question))
    return emit_done(
        turn,
        reply=asked + copy.clarify_options_line(
            [o.as_option() for o in options]),
        verdict=VERDICT_NEEDS_CLARIFY, tier=TIER_CLARIFY, resolution=resolution,
        contact=contact, clarify_options=options,
    )


def verify_failed_frame(
    turn: KbTurn,
    resolution: scope_mod.ScopeResolution | None,
    hits: list[dict[str, Any]],
    *,
    reason: str,
) -> dict[str, Any]:
    """ADR-0050 §3/§4: discard the composed text, show the standard refusal."""
    contact = kb_contact.resolve_contact(turn.conn, turn.tenant_id)
    return refuse(
        turn, tier=TIER_COMPOSER, verdict=VERDICT_VERIFY_FAILED,
        body=copy.REFUSAL_VERIFY_FAILED, reason=reason, resolution=resolution,
        contact=contact, top_score=float(hits[0]["score"]) if hits else None,
    )


def mock_answer(hits: list[dict[str, Any]]) -> str:
    """Deterministic keyless reply (``llm_mock_enabled``) that is GENUINELY
    grounded: it quotes the top passage verbatim and cites it, so the verifier
    passes for the right reason instead of being bypassed in mock mode."""
    if not hits:
        return copy.REFUSAL_NO_EVIDENCE
    top = hits[0]
    excerpt = " ".join(str(top.get("text") or "").split())
    if len(excerpt) > MOCK_EXCERPT_CHARS:
        excerpt = excerpt[:MOCK_EXCERPT_CHARS].rsplit(" ", 1)[0]
    marker = f"[c:{int(top['chunk_id'])}]"
    # T-5/R-6: EVERY content sentence must carry the marker, not only the last.
    # Cite each sentence of the verbatim excerpt (grouped-number dots are not
    # sentence boundaries, so a figure like 1.500.000 is never split) — this keeps
    # the double honest against the per-sentence verifier instead of relaxing it.
    from .kb_answer_verify import split_sentences

    sentences = split_sentences(excerpt)
    if not sentences:
        return f"{excerpt} {marker}".strip()
    return " ".join(f"{s} {marker}" for s in sentences).strip()


__all__ = [
    "MOCK_EXCERPT_CHARS", "REASON_ASK_BACK_LIMIT", "REASON_OFF_CORPUS", "REASON_OWN_RECORD",
    "TIER_ACTION", "TIER_ASK_LIMIT", "TIER_CACHE", "TIER_CLARIFY", "TIER_COMPOSER",
    "TIER_FAQ", "TIER_GATE", "TIER_GUARD_INPUT", "TIER_OUT_OF_SCOPE", "TIER_SCOPE",
    "TIER_SMALLTALK",
    "VERDICT_ABSTAINED", "VERDICT_ANSWERED", "VERDICT_NEEDS_CLARIFY",
    "VERDICT_NEEDS_SCOPE", "VERDICT_VERIFY_FAILED",
    "KbTurn", "citation_from_faq", "citation_from_hit", "emit_done",
    "mock_answer", "needs_clarify_frame", "needs_scope_frame", "refuse",
    "rewrite_unclear_frame", "verify_failed_frame",
]
