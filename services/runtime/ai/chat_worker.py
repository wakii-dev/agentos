"""Agentic tool-use chat loop for teams/new — T-1.2b (teams-new-ai-native-redesign).

Spec: docs/specs/teams-new-ai-native-redesign.html — R-01 (streaming), R-02
(memory: last-12 window), R-03 (grounding via tool-use loop, D-2.3), R-08
(AC-8.1 tokens on the HTTP response / AC-8.2 streaming redaction).

:func:`run_chat_turn` is a SYNC generator (the route wraps iteration with
``asyncio.to_thread`` per D-2.1) yielding event dicts in the pinned FE↔BE
contract vocabulary::

    {"event": "delta",         "data": {"text": str}}
    {"event": "tool_call",     "data": {"name": str, "summary_vi": str}}
    {"event": "draft_updated", "data": {"fields": [str], "version": int}}
    {"event": "done",          "data": {"reply", "analysis_changed",
                                        "suggested_replies", "clarifying_questions",
                                        "mock", "turn_id", ...}}
    {"event": "error",         "data": {"error": str, "message_vi": str}}

``done.data`` additionally carries ``analysis`` + ``analysis_snapshot`` when the
turn refined the analysis — internal keys for the route's persistence/undo
plumbing (the SSE serializer keeps only the contract fields).

Redaction (gateway pattern, AC-8.2): ONE shared tenant-scoped TokenMap for the
whole turn — user message, history and PII-bearing payloads (current analysis,
``get_current_draft`` results) are redacted before the model sees them; model
text streams back through :func:`gateway.stream_unredact`; mutating tool inputs
are unredacted + leftover-gated (fail-closed) before they touch the store.
Executor wiring + the shared-map redaction live in ``chat_worker_tools`` (500-LOC
guardrail split — this module keeps the loop + public door).
"""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

from .chat_worker_tools import (
    BUILD_TEAM_TOOL,
    REFINE_ANALYSIS_TOOL,
    TOOL_SUMMARY_VI,
    TurnRedaction,
    TurnState,
    execute_tool,
)
from .chat_worker_guard import guard_input_frame, guard_output_reply
from .gateway import LeftoverSentinelError, capture_spec_policy, stream_unredact
from .injection_defense import sanitize_input
from .llm_service import LLMService, LLMUnavailableError
from ._chat_worker_prompt import build_system_prompt
from .platform_context import _SOURCE_ERRORS, CHAT_TOOLS
from .teach_rule_tool import RULE_TOOLS
from .redactor import TokenMap

logger = logging.getLogger("agentos.runtime.ai.chat_worker")

CHAT_FEATURE = "teams_chat"
# Hard cap on agentic tool rounds per turn (spec T-1.2b): after the 6th tool
# round the model is forced (tool_choice "none") to answer with what it has.
MAX_TOOL_TURNS = 6
# Working-memory window (D-2.2): last-12 messages go to the model.
MAX_HISTORY_MESSAGES = 12
_MAX_TOKENS = 4096


def _uploaded_sample_context(session_id: str, tenant_id: str) -> list[dict[str, Any]]:
    """The sample files already uploaded to this session — ``[{slot, filename, columns}]``.

    AD-5 (Context grounding): a taught job starts with the user dropping files, but the
    turn envelope never carried them, so the model invented source names ("Bank
    Statement") and column names ("mã giao dịch") that nothing downstream could resolve
    against the real header (``ref``, ``so_tien``). Reading the session here keeps the
    route contract unchanged and costs one read per turn.

    Never raises: the chat turn must still run when the sample store is unreachable (the
    model then simply has nothing to ground on, exactly as before).
    """
    try:
        from .chat_worker_tools import _get_session
        from .sample_source_binding import read_uploaded_samples

        _store, sess = _get_session(session_id, tenant_id)
        return [
            {"slot": s.slot_id, "filename": s.filename, "columns": list(s.columns)}
            for s in read_uploaded_samples(sess)
        ]
    except Exception as exc:  # noqa: BLE001 - grounding is best-effort, the turn is not
        logger.warning("uploaded-sample context unavailable for %s: %s", session_id, exc)
        return []


# ── History preparation (D-2.2 working memory) ───────────────────────────────


def _prepare_history(
    history: list[dict[str, Any]] | None, red: TurnRedaction,
) -> list[dict[str, Any]]:
    """Last-12 user/assistant turns, injection-sanitized (user) + redacted with
    the shared map. Tool rows and empty contents are dropped; the window is
    trimmed so the first message is a user turn (Messages API requirement)."""
    msgs: list[dict[str, Any]] = []
    for m in history or []:
        role = (m or {}).get("role")
        content = (m or {}).get("content")
        if role not in ("user", "assistant") or not isinstance(content, str) or not content.strip():
            continue
        text = content
        if role == "user":
            text, _ = sanitize_input(text)
        msgs.append({"role": role, "content": red.redact_text(text)})
    msgs = msgs[-MAX_HISTORY_MESSAGES:]
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    return msgs


def _stream_text(
    events: Iterator[dict[str, Any]], token_map: TokenMap,
    final_holder: dict[str, Any],
) -> Iterator[str]:
    """Pipe the engine's text deltas through the tail-buffered unredactor
    (AC-8.2) while capturing the final event. tool_use partial_json deltas are
    intentionally ignored — execution uses the COMPLETE inputs from the final
    message, and the tool_call SSE event is emitted once per call."""
    def _texts() -> Iterator[str]:
        for evt in events:
            etype = evt.get("type")
            if etype == "text":
                yield evt.get("text") or ""
            elif etype == "final":
                final_holder["final"] = evt
    yield from stream_unredact(_texts(), token_map)


# ── Mock mode (AC-1.4) ───────────────────────────────────────────────────────


def _mock_reply_text(tenant_id: str) -> str:
    """Deterministic keyless reply grounded on the REAL catalog (spec T-1.2b §4):
    list actual skill_types so even the mock never invents capabilities."""
    del tenant_id  # catalog is global platform metadata today
    try:
        from .platform_context import _load_skill_types
        names = [t["display_name"] for t in _load_skill_types() if t.get("display_name")]
    except _SOURCE_ERRORS as exc:
        logger.warning("mock reply: skill-type catalog unavailable: %s", exc)
        names = []
    if names:
        listed = ", ".join(names[:6])
        return (
            "Chế độ AI chưa được bật nên đây là trả lời tự động. "
            f"Nền tảng hiện có {len(names)} loại kỹ năng (ví dụ: {listed}, …). "
            "Khi AI được bật, tôi có thể tư vấn chi tiết và chỉnh bản nháp đội giúp bạn."
        )
    return (
        "Chế độ AI chưa được bật nên đây là trả lời tự động. "
        "Vui lòng bật AI để được tư vấn chi tiết về đội kỹ năng."
    )


def _mock_turn(tenant_id: str, *, turn_id: str) -> Iterator[dict[str, Any]]:
    """Keyless path: SAME event envelope as the real stream, deterministic
    chunked deltas (llm_streaming.mock_stream), mock=True on done."""
    text = _mock_reply_text(tenant_id)
    parts: list[str] = []
    for evt in LLMService().complete_stream(
        feature=CHAT_FEATURE, system_prompt="", user_prompt="",
        mock=True, mock_text=text,
    ):
        if evt.get("type") == "text":
            parts.append(evt["text"])
            yield {"event": "delta", "data": {"text": evt["text"]}}
    yield {"event": "done", "data": {
        "reply": "".join(parts), "analysis_changed": False,
        "suggested_replies": [], "clarifying_questions": [],
        "mock": True, "turn_id": turn_id,
    }}


# ── The agentic loop ─────────────────────────────────────────────────────────


def _agentic_turn(
    session_id: str, tenant_id: str, user_message: str,
    history: list[dict[str, Any]] | None, current_analysis: dict[str, Any] | None,
    phase: str, locale: str, actor: str, turn_id: str, actor_email: str = "",
) -> Iterator[dict[str, Any]]:
    policy = capture_spec_policy()
    red = TurnRedaction(policy, tenant_id)
    state = TurnState(phase=phase or "", actor=actor, actor_email=actor_email)

    system_prompt = build_system_prompt(tenant_id, locale)
    base_history = _prepare_history(history, red)

    clean_message, _ = sanitize_input(user_message or "")
    state.user_message = clean_message
    # Per-turn dynamic state rides in the USER envelope (never the cached system
    # block): phase + redacted current analysis + redacted message + the REAL
    # uploaded-sample inventory (AD-5 grounding: the model must describe the files the
    # user actually dropped — slot id, filename, header — instead of inventing source
    # names and column names nobody can resolve later. The deterministic binder +
    # column gate still VERIFY the result; this only removes the need to guess).
    envelope = {
        "phase": phase or "",
        "current_analysis": red.redact_obj(current_analysis) if current_analysis else None,
        "uploaded_samples": red.redact_obj(_uploaded_sample_context(session_id, tenant_id)),
        "user_message": red.redact_text(clean_message),
    }
    pending_content: Any = json.dumps(envelope, ensure_ascii=False)

    llm = LLMService()
    # teams-unified-flow (R-11): the persistent chat assistant always exposes
    # build_team (compose + orchestrate) so it can stand up the proposed team live
    # on the canvas after interviewing — no entry-mode gate.
    from .chat_worker_v2 import build_team_tool  # v1 session ⇒ BUILD_TEAM_TOOL unchanged
    tools = list(CHAT_TOOLS) + [REFINE_ANALYSIS_TOOL, build_team_tool(session_id, tenant_id),
                                *RULE_TOOLS]
    reply_parts: list[str] = []
    clarifying_questions: list[str] = []
    suggested_replies: list[str] = []
    # R-3: where the reply stops being trustworthy — the start of the round whose
    # build_team succeeded. Prose from there on is replaced by state.build_summary.
    build_mark: int | None = None

    for round_idx in range(MAX_TOOL_TURNS + 1):
        round_start = len(reply_parts)
        # Budget exhausted → force a text answer from what was gathered so far.
        force_text = round_idx == MAX_TOOL_TURNS
        events = llm.complete_stream(
            feature=CHAT_FEATURE,
            system_prompt=system_prompt,
            user_prompt=pending_content,
            tools=tools,
            tool_choice={"type": "none"} if force_text else None,
            metadata={
                "tenant_id": tenant_id or "__default__",
                "dataset_kind": "synthetic",
                "session_id": session_id,
                "turn_id": turn_id,
                "redaction_applied": bool(red.token_map.items()),
                "redaction_policy_key": f"{policy.domain}/{policy.feature}",
            },
            history=base_history,
            max_tokens=_MAX_TOKENS,
        )
        final_holder: dict[str, Any] = {}
        for clean in _stream_text(events, red.token_map, final_holder):
            if clean:
                reply_parts.append(clean)
                yield {"event": "delta", "data": {"text": clean}}

        final = final_holder.get("final") or {}
        message = final.get("message")
        if final.get("stop_reason") != "tool_use" or message is None:
            break
        tool_blocks = [
            b for b in (getattr(message, "content", None) or [])
            if getattr(b, "type", "") == "tool_use"
        ]
        if not tool_blocks:
            break

        # ask_user is TURN-ENDING: intercept BEFORE execution (D-2.5) — the
        # question + chips surface on done AND on a dedicated ask_user SSE event
        # (W2.5 contract: {question, options?, turn_id}); nothing runs server-side.
        # The conversational entry leans on this to interview before building.
        ask = next((b for b in tool_blocks if getattr(b, "name", "") == "ask_user"), None)
        if ask is not None:
            payload = red.unredact_obj(dict(getattr(ask, "input", None) or {}))
            leftover = red.leftover(payload)
            if leftover:
                raise LeftoverSentinelError(leftover)
            question = str(payload.get("question") or "").strip()
            if question:
                clarifying_questions.append(question)
                # The question MUST survive into done.reply (and thus the assistant
                # transcript row): the FE treats ask_user as turn-ending and may
                # abort the stream, so the NEXT turn's model history is rebuilt
                # from the transcript — without the question text there, the model
                # loses its own interview thread and resume drops the bubble.
                reply_parts.append(("\n\n" if reply_parts else "") + question)
            # Accept either the tool's `suggested_replies` (legacy) or `options`
            # (contract alias) — surface as chips + the SSE `options` field.
            raw_options = payload.get("suggested_replies") or payload.get("options") or []
            if not isinstance(raw_options, list):
                # Defensive: a model may emit a bare string — treat as one chip.
                raw_options = [raw_options]
            suggested_replies = [
                str(s).strip() for s in raw_options[:4] if str(s).strip()
            ]
            if question:
                ask_data: dict[str, Any] = {"question": question, "turn_id": turn_id}
                if suggested_replies:
                    ask_data["options"] = suggested_replies
                yield {"event": "ask_user", "data": ask_data}
            break

        # Extend the transcript exactly as the Messages API requires: prior user
        # content, the assistant tool_use message, then ONE user message holding
        # every tool_result of this round.
        base_history = base_history + [
            {"role": "user", "content": pending_content},
            {"role": "assistant", "content": getattr(message, "content", []) or []},
        ]
        tool_results: list[dict[str, Any]] = []
        for block in tool_blocks:
            name = getattr(block, "name", "") or ""
            tool_use_id = getattr(block, "id", "") or ""
            tool_input = red.unredact_obj(dict(getattr(block, "input", None) or {}))
            summary_vi = ""
            if name == "apply_draft_operations":
                summary_vi = str(tool_input.get("summary_vi") or "").strip()
            summary_vi = summary_vi or TOOL_SUMMARY_VI.get(name, name)
            yield {"event": "tool_call", "data": {"name": name, "summary_vi": summary_vi}}

            result, is_error = execute_tool(
                name, tool_input, red,
                session_id=session_id, tenant_id=tenant_id, state=state,
            )
            if build_mark is None and state.build_summary:
                build_mark = round_start
            for draft_event in state.draft_events:
                yield {"event": "draft_updated", "data": draft_event}
            state.draft_events.clear()

            entry: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": tool_use_id,
                "content": json.dumps(result, ensure_ascii=False, default=str),
            }
            if is_error:
                entry["is_error"] = True
            tool_results.append(entry)
        pending_content = tool_results

    reply = "".join(reply_parts).strip()
    if build_mark is not None:
        # R-3 (OQ-2): the team description is PLATFORM copy from the persisted team; the
        # model's prose after the build round (its belief of what it built) is dropped.
        before = "".join(reply_parts[:build_mark]).strip()
        reply = f"{before}\n\n{state.build_summary}" if before else state.build_summary
    if state.mutation_outcomes and not all(state.mutation_outcomes.values()):
        # Deterministic completion guard: a successful mutation must not mask ANY
        # OTHER requested mutation failing/no-op — the ledger is keyed by
        # (action, target) with last-outcome-wins, so an unrecovered failure on any
        # target (whether requested before OR after a success) forces this caveat.
        # The prompt is advisory; this server-authored completion is the durable
        # transcript authority.
        reply = (
            "Mình chưa thực hiện được một số thay đổi được yêu cầu nên bản nháp chưa được "
            "cập nhật đầy đủ. Vui lòng xem lỗi công cụ ở trên hoặc bổ sung thông tin còn thiếu."
        )
        if state.build_summary:  # the team that WAS stored is still a fact worth stating
            reply = f"{reply}\n\n{state.build_summary}"
    if not reply and state.tool_reply:
        # submit_refined_analysis carries its own user reply — fall back to it
        # when the model produced no further prose after the tool round.
        reply = state.tool_reply
    # R-6 (G-5): deterministic completion for a BLOCKING activation verdict. O-1b already
    # handed the gate's verdict to the model in the same turn, but the user only ever saw it
    # if the model chose to relay it — "the model behaves" is the wrong layer (rules §0
    # invariant 2). The caveat is PLATFORM copy appended to (never replacing) the model's
    # prose, from the ONE verdict the tool round already computed, so a draft the gate will
    # refuse can no longer be presented as ready.
    caveat = str((state.contract_verdict or {}).get("user_message_vi") or "")
    if caveat and reply and caveat not in reply:
        reply = f"{reply}\n\n{caveat}"
    # Output guard (R-4, OQ-3): judge the FINAL reply before it is persisted /
    # returned. The builder streamed its deltas already (internal surface), but the
    # authoritative done.reply — the text that lands in the transcript and the next
    # turn's history — is still replaced on a block. A no-op for an empty reply
    # (pure tool / ask_user turn).
    reply = guard_output_reply(tenant_id, clean_message, reply, turn_id)
    done: dict[str, Any] = {
        "reply": reply,
        "analysis_changed": state.analysis_changed,
        "suggested_replies": suggested_replies,
        "clarifying_questions": clarifying_questions,
        "mock": False,
        "turn_id": turn_id,
    }
    if state.analysis_changed:
        # Internal keys for the route's persistence + per-turn undo (snapshot
        # is what /chat/undo restores) — stripped from the SSE contract fields.
        done["analysis"] = state.analysis
        done["analysis_snapshot"] = state.analysis_snapshot
    if state.mutation_receipts:
        done["mutation_receipts"] = state.mutation_receipts
    yield {"event": "done", "data": done}


# ── Public door ──────────────────────────────────────────────────────────────


def run_chat_turn(
    session_id: str,
    tenant_id: str,
    user_message: str,
    history: list[dict[str, Any]] | None = None,
    current_analysis: dict[str, Any] | None = None,
    phase: str = "",
    locale: str = "vi",
    *,
    actor: str = "",
    actor_email: str = "",
    turn_id: str | None = None,
    mock: bool | None = None,
) -> Iterator[dict[str, Any]]:
    """One chat turn → sync generator of contract events (module docstring).

    ``history`` is the chat-store projection (``{role, content, ts, phase,
    turn_id}`` rows); only the last-12 user/assistant rows reach the model.
    ``actor`` (route passes ``p.username``) stamps the audit trail of any
    mutation; ``actor_email`` (the person's address) joins the tenant recipient policy
    of a refine, like the analyze door (review CMP-17); ``turn_id`` is generated when the
    route does not supply one.
    teams-unified-flow (R-11): chat is a persistent assistant — the
    interview-then-build behaviour + the build_team tool are always available,
    not gated by an entry mode.
    Known terminal failures (LLM unavailable, unresolved redaction sentinel)
    are yielded as ``event:error`` — anything else propagates to the route.
    """
    from services.api.config import llm_mock_enabled

    tid = turn_id or f"trn_{uuid.uuid4().hex[:12]}"
    if llm_mock_enabled(mock):
        yield from _mock_turn(tenant_id, turn_id=tid)
        return
    # Platform content guard (R-1/R-3): the input is judged BEFORE the agentic loop
    # and any LLM call. OQ-3 applies the input guard to EVERY conversational
    # surface, builder included; a block ends the turn with a neutral refusal.
    # T-15: hand the guard the chat history so a follow-up is judged IN CONTEXT.
    guard_frame = guard_input_frame(tenant_id, user_message, tid, history=history)
    if guard_frame is not None:
        yield guard_frame
        return
    try:
        # teach-compose-v2 D-29/D-36: a v3 lesson past its plan phase is taught one skill at
        # a time — its turns go through the topic router + skill loop, never the agentic loop.
        from .chat_worker_v2 import lesson_turn

        lesson = lesson_turn(session_id, tenant_id, user_message, actor=actor, turn_id=tid)
        if lesson is not None:
            yield from lesson
            return
        yield from _agentic_turn(
            session_id, tenant_id, user_message, history, current_analysis,
            phase, locale, actor, tid, actor_email,
        )
    except LLMUnavailableError as exc:
        logger.warning("chat turn %s: LLM unavailable: %s", tid, exc)
        yield {"event": "error", "data": {
            "error": "LLM_UNAVAILABLE",
            "message_vi": "Trợ lý AI hiện không phản hồi được — vui lòng thử lại sau.",
        }}
    except LeftoverSentinelError as exc:
        logger.warning("chat turn %s: unresolved redaction sentinels: %s", tid, exc.leftover)
        yield {"event": "error", "data": {
            "error": "REDACTION_LEFTOVER",
            "message_vi": "Câu trả lời chứa dữ liệu ẩn danh không khôi phục được "
                          "nên đã bị chặn để bảo vệ thông tin.",
        }}


__all__ = [
    "BUILD_TEAM_TOOL",
    "CHAT_FEATURE",
    "MAX_HISTORY_MESSAGES",
    "MAX_TOOL_TURNS",
    "REFINE_ANALYSIS_TOOL",
    "run_chat_turn",
]
