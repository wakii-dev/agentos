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

from . import kb_answer_prompt as copy
from . import kb_answer_router as router
from . import kb_answer_store as store
from . import kb_clarify as clarify
from . import kb_scope as scope_mod
from .chat_turn_redaction import TurnRedaction

logger = logging.getLogger("agentops.runtime.ai.kb_answer")

#: Cascade tiers — mirrored in ``knowledge.metrics.ANSWER_TIERS`` (bounded labels).
TIER_SCOPE = "S_scope"
TIER_SMALLTALK = "T0_smalltalk"
TIER_OUT_OF_SCOPE = "T0_out_of_scope"
TIER_ACTION = "T0_action"
TIER_FAQ = "T1_faq"
TIER_GATE = "T1_gate"
TIER_COMPOSER = "T2"
#: Verified-answer cache replay (spec ``llm-cache-and-serving`` R-1): a prior T2
#: answer re-served from Redis after a per-asker ACL re-check + source-version
#: revalidation. A SEPARATE tier from ``T2`` so the cost saving is a MEASURED fact
#: (listed in ``knowledge.metrics.ANSWER_TIERS``), but the verdict stays
#: ``answered`` and the ``done`` frame is byte-identical to a fresh T2 answer — the
#: FE renders by ``verdict``/``reply``/``citations`` and does NOT branch on ``tier``.
TIER_CACHE = "T2_cache"
#: Platform content guard blocked the INPUT (R-1/R-3): the turn ends before any
#: rewrite/retrieval/LLM, with the surface persona's refusal copy and verdict
#: ``abstained``. Not in ``ANSWER_TIERS`` yet, so ``record_answer`` folds it into
#: ``tier="other"`` (same as TIER_CLARIFY below) — the guard's OWN metric
#: (``agentops_guard_decision_total{surface,direction,category,action}``) carries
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
    #: The question retrieval + the scope protocol actually ran on (the rewrite
    #: when there is one, else the sanitised question).
    search_question: str = ""

    def __post_init__(self) -> None:
        if not self.search_question:
            from .kb_query_norm import normalize_query

            self.search_question = normalize_query(self.clean_question)

    @property
    def redacted_question(self) -> str:
        """The question as the model (and the unanswered backlog) may see it."""
        return self.red.redact_text(self.clean_question)

    def elapsed(self) -> float:
        return time.perf_counter() - self.started


# ── citations ────────────────────────────────────────────────────────────────


def citation_from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    """The ONE citation shape (spec §API ``done.data.citations[]``)."""
    return {
        "chunk_id": int(hit["chunk_id"]),
        "document_id": int(hit["document_id"]),
        "doc_code": hit.get("doc_code"),
        "title": hit.get("title") or "",
        "section_path": hit.get("section_path") or "",
        "page_from": hit.get("page_from"),
        "effective_from": hit.get("effective_from"),
        "snippet": str(hit.get("text") or "")[: copy.SNIPPET_CHARS],
    }


def citation_from_faq(faq: router.FaqHit) -> dict[str, Any]:
    """Same shape for a T1 answer. ``chunk_id`` is ``None``: an FAQ is sourced
    from a document SECTION, not a retrieved chunk — the key stays present so the
    FE reads one shape only."""
    return {
        "chunk_id": None,
        # Exact FAQ attribution for 👎 auto-retract (R-25) — see faq_lifecycle.
        "faq_id": faq.id,
        "document_id": faq.document_id,
        "doc_code": faq.doc_code,
        "title": faq.title,
        "section_path": faq.section_path,
        "page_from": None,
        "effective_from": faq.effective_from,
        "snippet": faq.answer[: copy.SNIPPET_CHARS],
    }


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

    The transcript write is best-effort AT THIS POINT: the reply has already
    streamed to the user, so failing the turn over a row write would discard a
    delivered answer. It is logged at ERROR because a lost row breaks history.
    ``message_id`` is then ``None`` — the FE must treat feedback as unavailable
    rather than posting against an id that does not exist.
    """
    from services.runtime.knowledge import metrics as kb_metrics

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
        "turn_id": turn.turn_id,
        "conversation_id": turn.conversation_id,
        "message_id": None,
        "standalone_question": turn.standalone_question or None,
        "clarify_options": clarify_data,
    }
    try:
        data["message_id"] = store.insert_message(
            turn.conn, turn.tenant_id, turn.conversation_id, role="assistant",
            content=reply, citations=data["citations"], verdict=verdict, tier=tier,
            intent=turn.intent, scope_id=scope.id if scope else None,
            standalone_question=turn.standalone_question,
            clarify_options=clarify_data,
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
    that forgets this flag still cannot file a vent as a documentation gap.
    """
    if log_backlog:
        store.log_unanswered(
            turn.conn, turn.tenant_id, question_redacted=turn.redacted_question,
            reason=reason, stopped_at_tier=tier, top_score=top_score,
            intent=turn.intent,
        )
    return emit_done(
        turn, reply=body + copy.contact_line(contact), verdict=verdict, tier=tier,
        resolution=resolution, contact=contact,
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
    return emit_done(
        turn, reply=copy.REWRITE_UNCLEAR_REPLY, verdict=VERDICT_NEEDS_CLARIFY,
        tier=TIER_CLARIFY,
    )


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
    section headings are the question.
    """
    if _ask_back_spent(turn):
        return _ask_limit_frame(turn, resolution, contact=contact)
    return emit_done(
        turn,
        reply=copy.NEEDS_CLARIFY_REPLY + copy.clarify_options_line(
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
    contact = store.owner_contact_for(
        turn.conn, turn.tenant_id, [h.get("document_id") for h in hits])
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
    "MOCK_EXCERPT_CHARS", "REASON_ASK_BACK_LIMIT",
    "TIER_ACTION", "TIER_ASK_LIMIT", "TIER_CACHE", "TIER_CLARIFY", "TIER_COMPOSER",
    "TIER_FAQ", "TIER_GATE", "TIER_GUARD_INPUT", "TIER_OUT_OF_SCOPE", "TIER_SCOPE",
    "TIER_SMALLTALK",
    "VERDICT_ABSTAINED", "VERDICT_ANSWERED", "VERDICT_NEEDS_CLARIFY",
    "VERDICT_NEEDS_SCOPE", "VERDICT_VERIFY_FAILED",
    "KbTurn", "citation_from_faq", "citation_from_hit", "emit_done",
    "mock_answer", "needs_clarify_frame", "needs_scope_frame", "refuse",
    "rewrite_unclear_frame", "verify_failed_frame",
]
