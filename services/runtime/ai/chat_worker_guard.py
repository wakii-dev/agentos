"""Platform content-guard adapter for the team-building assistant surface.

Spec ``llm-guardrails`` R-1/R-3/R-4, OQ-3; rules.md §4.5. The guard itself is
the ONE shared layer (:mod:`services.runtime.ai.guard`); this thin adapter is only
the ``chat_worker`` (``teams_chat``) surface's call site — split out of
:mod:`services.runtime.ai.chat_worker` to keep that engine under the 500-LOC
guardrail. It is the module ``guard.CONVERSATIONAL_SURFACES["teams_chat"]`` points
at, so the contract test (``services/tests/test_guard_surfaces.py``) verifies the
builder surface really calls ``check_input`` / ``check_output`` here.

Two differences from the end-user KB surface (OQ-3):

* The builder is an INTERNAL tool, so it refuses in a NEUTRAL voice
  (:mod:`services.runtime.ai.guard.surface_copy`), not Tím's.
* The OUTPUT guard runs before finalize but the builder MAY keep streaming — so
  only the authoritative final reply is replaced on a block.

The ``chat_worker`` engine holds no DB connection, so each check borrows one from
the shared pool (``db_pool.pooled_connection`` — committed on clean exit, which is
how the engine's savepoint'd ``guard_event`` is persisted, R-10). A guard-INFRA
fault (DB/pool unreachable) fails OPEN for this internal tool — a broken audit DB
must not brick the builder — while the engine's own model-error verdict
(``source='error'``) still fails CLOSED per the surface's (fail-closed by default)
policy, into the neutral busy line.
"""
from __future__ import annotations

import logging
from typing import Any

from .chat_turn_redaction import TurnRedaction
from .gateway import capture_spec_policy
from .guard import SURFACE_TEAMS_CHAT, check_input, check_output
from .guard import surface_copy
from .guard.prompt import format_guard_context
from .injection_defense import sanitize_input

logger = logging.getLogger("agentos.runtime.ai.chat_worker_guard")


def _context_from_history(
    tenant_id: str, history: list[dict[str, Any]] | None,
) -> str | None:
    """Preceding (question, answer) from the chat history as REDACTED input-guard
    context (T-15). The builder's ``history`` is the raw chat-store projection; it
    is redacted the SAME way the model history is (sanitize user text, then the
    shared TokenMap) before any of it reaches the guard model, then assembled by
    the shared :func:`~services.runtime.ai.guard.prompt.format_guard_context`. So a
    bare follow-up on the builder surface is judged in context too (R-1 — one guard,
    both surfaces). Best-effort → ``None`` on any fault (judge the message
    standalone, the pre-T-15 behaviour)."""
    if not history:
        return None
    try:
        prev_user = prev_assistant = ""
        for m in reversed(history):
            role = (m or {}).get("role")
            content = (m or {}).get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if role == "assistant" and not prev_assistant:
                prev_assistant = content
            elif role == "user" and not prev_user:
                prev_user = content
            if prev_user and prev_assistant:
                break
        if not prev_user and not prev_assistant:
            return None
        red = TurnRedaction(capture_spec_policy(), tenant_id)
        if prev_user:
            prev_user, _ = sanitize_input(prev_user)
            prev_user = red.redact_text(prev_user)
        if prev_assistant:
            prev_assistant = red.redact_text(prev_assistant)
        return format_guard_context(prev_user or None, prev_assistant or None)
    except Exception:  # noqa: BLE001 — context is best-effort, never break the guard
        logger.debug("chat: guard context unavailable", exc_info=True)
        return None


def guard_input_frame(
    tenant_id: str, user_message: str, turn_id: str,
    *, history: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """Input guard for the builder surface (R-1/R-3). ``None`` ⇒ allow; a dict ⇒
    the terminal ``done`` frame (teams_chat contract) that ends the turn with a
    neutral builder refusal (``self_harm`` still gets the caring copy + contact).

    T-15: ``history`` (the chat-store projection, passed by ``chat_worker``) lets the
    guard judge a follow-up IN CONTEXT via :func:`_context_from_history` — the same
    treatment the KB surface gives, since both call the ONE shared guard (R-1)."""
    from services.api.config import get_db_url
    from services.runtime.db_pool import pooled_connection

    context = _context_from_history(tenant_id, history)
    try:
        with pooled_connection(get_db_url()) as conn:
            verdict = check_input(
                user_message or "", conn=conn, surface=SURFACE_TEAMS_CHAT,
                tenant_id=tenant_id, turn_id=turn_id, context=context)
    except Exception as exc:  # noqa: BLE001 — guard infra fault → don't brick the builder
        logger.warning("chat turn %s: input guard unavailable, allowing: %s", turn_id, exc)
        return None
    if verdict.action == "allow":
        return None
    reply = (surface_copy.builder_busy() if verdict.source == "error"
             else surface_copy.builder_refusal(verdict.category))
    logger.info("chat turn %s: input guard %s (%s)", turn_id, verdict.action, verdict.category)
    return {"event": "done", "data": {
        "reply": reply, "analysis_changed": False, "suggested_replies": [],
        "clarifying_questions": [], "mock": False, "turn_id": turn_id,
    }}


def guard_output_reply(
    tenant_id: str, question: str, reply: str, turn_id: str,
) -> str:
    """Output guard on the builder's FINAL ``reply`` (R-4, OQ-3). Returns the reply
    unchanged on allow (and for an empty reply or a guard-infra fault), else a
    neutral "held it back" line. The builder may already have streamed the deltas;
    this replaces the authoritative final text that lands in the transcript."""
    if not reply.strip():
        return reply
    from services.api.config import get_db_url
    from services.runtime.db_pool import pooled_connection

    try:
        with pooled_connection(get_db_url()) as conn:
            verdict = check_output(
                question or "", reply, conn=conn, surface=SURFACE_TEAMS_CHAT,
                tenant_id=tenant_id, turn_id=turn_id)
    except Exception as exc:  # noqa: BLE001 — guard infra fault → keep the answer (internal tool)
        logger.warning("chat turn %s: output guard unavailable, allowing: %s", turn_id, exc)
        return reply
    if verdict.action == "allow":
        return reply
    logger.warning("chat turn %s: output guard blocked (%s)", turn_id, verdict.category)
    return surface_copy.builder_output_blocked()


__all__ = ["guard_input_frame", "guard_output_reply"]
