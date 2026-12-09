"""The ``cowork`` conversational surface: guard calls + gateway entry (G-20).

Harness component: **Security** (guard in / guard out) + **Orchestration** (one
door into the Intent Gateway).

This is the module ``guard.CONVERSATIONAL_SURFACES["cowork"]`` points at
(INTEGRATION REQUEST — ``ai/guard/__init__.py`` belongs to the integration
stage), so the contract test ``services/tests/test_guard_surfaces.py`` can prove
by AST walk that the Cowork surface really runs the platform guard on BOTH
directions. One module owns every guard call this surface makes:

* :func:`route_turn` — the message text goes through the gateway, whose S0 stage
  already calls the ONE shared ``guard.check_input`` before anything else
  (``intent/gateway.py::_guard_and_redact``). It is NOT re-guarded here: judging
  the same string twice would double the latency and double-count
  ``agentos_guard_decision_total`` while adding no safety.
* :func:`guard_form_values` — free text the surface collects OUTSIDE a message
  (a form field such as "lý do") never passes through S0, so it is guarded
  HERE. That is the gap this module closes: without it, a person could put
  anything into a form field and it would travel into a workflow input, an
  external ticket and the audit trail unjudged.
* :func:`guard_answer` — the composed answer, before any ``text-delta`` leaves
  the server (rules.md §4.6: hold the text until the verifier AND the output
  guard have passed).

**Fail-closed** (R-11): Cowork is an end-user surface, so a guard endpoint fault
or an unparseable verdict blocks. The guard engine already returns
``action='block', source='error'`` under a fail-closed policy; this module adds
the second half — an EXCEPTION from the guard layer (pool down, import error) is
also a block here, instead of the "allow and log" an internal tool can afford.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Mapping, Sequence

from prometheus_client import Counter

from . import chat_cards as cards
from .chat_answered_turn import answered_turn_text, prior_turn_text  # noqa: F401 — re-export
from .chat_card_samples import with_samples
from .guard import check_input, check_output
from services.runtime.migrations._kb_vocab import TURN_PAUSED

logger = logging.getLogger("agentos.runtime.ai.surface_cowork")

#: Surface id — the same string in ``intent.gateway.INTENT_SURFACES``, in the
#: guard policy table and in ``guard_event.surface``. Spelled once.
SURFACE_COWORK = "cowork"

#: Copy for a refusal. Tím's voice (the platform persona, ``kb_persona``) — this
#: is an end-user surface, not the internal builder, so it refuses the way the
#: assistant speaks everywhere else.
REFUSAL_INPUT = ("Em xin phép không trao đổi nội dung này. Anh chị cần hỗ trợ "
                 "về quy định hay quy trình nội bộ thì em giúp ngay nhé.")
REFUSAL_OUTPUT = ("Em giữ lại câu trả lời này vì chưa bảo đảm an toàn nội dung. "
                  "Anh chị hỏi lại theo hướng khác giúp em nhé.")

#: Guard outcomes AT THIS SURFACE (the engine has its own per-category metric;
#: this one answers "how often does Cowork refuse, and on which leg?").
COWORK_GUARD = Counter(
    "agentos_chat_surface_guard_total",
    "Cowork surface guard decisions",
    ["direction", "action"],
)

#: Form field names are not guarded; their VALUES are, and only the free-text
#: ones (a date or an integer cannot carry a topic).
_FREE_TEXT_TYPES = ("text", "string", "str", "textarea")


def _blocked(verdict: Any) -> bool:
    return str(getattr(verdict, "action", "allow") or "allow") != "allow"


def route_turn(
    conn: Any, *, principal: Any, text: str, tenant_id: str,
    turn_id: str | None = None, chosen_label: str | None = None,
    inputs: Mapping[str, Any] | None = None, allowed: Any = None,
    context: Any = None, principal_token: str | None = None,
) -> Any:
    """One Cowork turn into the Intent Gateway (S0–S5 + S7).

    ``context`` is a ``gateway.TurnContext`` (an attached file) — the gateway may
    route to the label it offers; see ``intent/sheet_page_read.py``.

    A thin, named door rather than letting the route call ``gateway_turn``
    directly: it pins ``surface="cowork"`` (so the guard policy, the audit row
    and the metric label can never disagree) and gives the guard contract test
    one module to inspect.
    """
    from services.runtime.intent.gateway import gateway_turn

    return gateway_turn(
        conn, principal=principal, surface=SURFACE_COWORK, text=text,
        tenant_id=tenant_id, turn_id=turn_id, chosen_label=chosen_label,
        inputs=inputs, allowed=allowed, context=context, principal_token=principal_token)


def guard_form_values(
    conn: Any, *, values: Mapping[str, Any], fields: Sequence[Mapping[str, Any]],
    tenant_id: str, turn_id: str, surface: str = SURFACE_COWORK,
) -> str | None:
    """Judge the free-text values of a submitted form. ``None`` ⇒ allow.

    ``surface`` = the chat surface the form was posted on (Portal Tím passes
    ``kb_chat``): its own guard policy applies (spec access-request-chat-self-service R-1).

    Returns the refusal copy when any value is blocked, so the caller emits a
    ``held`` card and dispatches nothing. Values are judged TOGETHER (one guard
    call for the whole submission) because a form is one utterance by the user
    and one call keeps the surface inside its latency budget.
    """
    types = {str(f.get("name")): str(f.get("type") or "text")
             for f in fields or () if f.get("name")}
    parts = [str(value).strip() for name, value in (values or {}).items()
             if isinstance(value, str) and str(value).strip()
             and types.get(str(name), "text").lower() in _FREE_TEXT_TYPES]
    if not parts:
        return None
    text = "\n".join(parts)
    try:
        verdict = check_input(text, conn=conn, surface=surface,
                              tenant_id=tenant_id, turn_id=turn_id)
    except Exception as exc:  # noqa: BLE001 — end-user surface ⇒ fail CLOSED
        logger.warning("cowork turn %s: input guard unavailable, blocking: %s",
                       turn_id, exc)
        COWORK_GUARD.labels(direction="input", action="block").inc()
        return REFUSAL_INPUT
    action = str(getattr(verdict, "action", "allow") or "allow")
    COWORK_GUARD.labels(direction="input", action=action).inc()
    if _blocked(verdict):
        logger.info("cowork turn %s: form values blocked (%s)", turn_id,
                    getattr(verdict, "category", ""))
        return REFUSAL_INPUT
    return None


def guard_answer(
    conn: Any, *, question: str, answer: str, tenant_id: str, turn_id: str,
) -> str | None:
    """Judge the ANSWER before a single ``text-delta`` is written.

    ``None`` ⇒ the text may go out. A string ⇒ that copy goes out instead, in a
    ``held`` card, and the answer never reaches the person (rules.md §4.6). An
    empty answer is nothing to judge.
    """
    if not str(answer or "").strip():
        return None
    try:
        verdict = check_output(str(question or ""), str(answer),
                               conn=conn, surface=SURFACE_COWORK,
                               tenant_id=tenant_id, turn_id=turn_id)
    except Exception as exc:  # noqa: BLE001 — end-user surface ⇒ fail CLOSED
        logger.warning("cowork turn %s: output guard unavailable, holding: %s",
                       turn_id, exc)
        COWORK_GUARD.labels(direction="output", action="block").inc()
        return REFUSAL_OUTPUT
    action = str(getattr(verdict, "action", "allow") or "allow")
    COWORK_GUARD.labels(direction="output", action=action).inc()
    if _blocked(verdict):
        logger.warning("cowork turn %s: answer blocked on output (%s)", turn_id,
                       getattr(verdict, "category", ""))
        return REFUSAL_OUTPUT
    return None


# ── one turn: text / chip / form → text + cards ──────────────────────────────

@dataclass(frozen=True)
class TurnResult:
    """What a turn produced. ``text`` is already cleared for the wire."""

    turn_id: str
    text: str = ""
    #: Cards emitted AFTER the text (citations, chips, form, confirm, held).
    cards: tuple[dict[str, Any], ...] = field(default_factory=tuple)
    #: Set when the turn parked a confirmation (plan §2.5), for the audit log.
    confirm_task_id: str | None = None


def definition_of(conn: Any, label: str, tenant_id: str) -> dict[str, Any]:
    """``workflows.definition_json`` + name + owning worker for a label.

    Reads the same row ``intent/plan.py::_workflow_schema`` reads, so the form,
    the plan and the run all describe one definition. Empty dict for a label
    that is not a workflow (nothing to render a form from).
    """
    from services.runtime.intent.labels import kind_of, ref_of

    if kind_of(label) != "run_workflow":
        return {}
    return workflow_context(conn, ref_of(label), tenant_id)


def workflow_context(conn: Any, workflow_id: str, tenant_id: str) -> dict[str, Any]:
    """:func:`definition_of` by workflow id (also an ephemeral tool-plan workflow)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, name, domain, worker_id, definition_json FROM workflows "
            "WHERE id = %s AND tenant_id = %s", (workflow_id, tenant_id))
        row = cur.fetchone()
    if row is None:
        return {}
    definition = row["definition_json"] or {}
    return {"workflow_id": row["id"], "name": row["name"], "domain": row.get("domain") or "",
            "worker_id": row["worker_id"],
            "definition": definition if isinstance(definition, dict) else {}}


def _kb_answer(
    conn: Any, *, principal: Any, tenant_id: str, question: str, turn_id: str,
    cowork_conversation_id: str | None = None,
) -> tuple[str, str, list[dict[str, Any]]]:
    """Run the KB cascade for a ``kb:*`` plan → ``(reply, verdict, citations)``.

    The cascade is the canonical answerer (ADR-0048) and it is NOT re-implemented
    here: this only drives its generator and keeps the AUTHORITATIVE ``done``
    frame. Streamed deltas are deliberately DISCARDED — on this surface the text
    is held until the verifier has spoken (rules.md §4.6), and ``done.data.reply``
    is the text that survived the verifier.

    ONE ``kb_conversation`` per Cowork thread (spec cowork-chat-sessions H1 §3): the
    thread's ``cowork_conversations.kb_conversation_id`` is reused while it is still
    the caller's active KB conversation, so the KB follow-up rewrite (R-29) sees the
    thread's earlier questions and Portal's history gets one entry per thread instead
    of one per question. No (valid, own) ``cowork_conversation_id`` ⇒ a fresh KB
    conversation, as before.
    """
    from services.runtime import cowork_conversation_store as cowork
    from services.runtime.ai import kb_answer_store as store
    from services.runtime.ai.kb_answer import run_kb_turn

    owner = str(getattr(principal, "username", ""))
    thread = dict(tenant_id=tenant_id, owner_id=owner,
                  conversation_id=str(cowork_conversation_id or ""))
    conversation_id = cowork.kb_conversation_for(conn, **thread)
    if conversation_id is None:
        conversation_id = store.create_conversation(conn, tenant_id, owner, title=question)
        cowork.bind_kb_conversation(conn, **thread, kb_conversation_id=conversation_id,
                                    title_seed=question)
    reply, verdict, citations = "", "", []
    events = run_kb_turn(
        conn, tenant_id=tenant_id,
        user_sub=str(getattr(principal, "username", "")),
        conversation_id=conversation_id, question=question,
        groups=list(getattr(principal, "groups", []) or []),
        roles=list(getattr(principal, "roles", []) or []),
        department_codes=list(getattr(principal, "departments", []) or []),
        turn_id=turn_id, surface="cowork")
    for event in events:
        name = str(event.get("event") or "")
        data = event.get("data") or {}
        if name == "done":
            reply = str(data.get("reply") or "")
            verdict = str(data.get("verdict") or "")
            citations = list(data.get("citations") or [])
            if verdict == TURN_PAUSED and data.get("contact"):  # R-40 notice + contact
                reply = f"{reply}\n{data['contact']}"
        elif name == "error":
            raise RuntimeError(str(data.get("message_vi")
                                   or data.get("error") or "kb turn failed"))
    return reply, verdict, citations


def run_turn(
    conn: Any, *, principal: Any, tenant_id: str, kind: str, text: str = "",
    label: str | None = None, values: Mapping[str, Any] | None = None,
    today: date, turn_id: str | None = None,
    open_teach: Callable[[str], str] | None = None,
    turn_context: Any = None, on_context: Callable[[Any], TurnResult] | None = None,
    conversation_id: str | None = None, principal_token: str | None = None,
    of_turn: str | None = None,
) -> TurnResult:
    """One Cowork turn → the text and cards the stream should emit.

    ``of_turn`` = the turn a chip / form answers; its sentence is re-read
    (:func:`chat_answered_turn.answered_turn_text`).

    ``label`` is the intent label a chip or a form posted back (``None`` for a
    free-text turn); it is validated by the gateway against the caller's own
    allowed set, so a tampered chip cannot widen access.

    The five outcomes, in the order they are decided:

    ``blocked``   guard or policy refused ⇒ a ``held`` card, no text.
    ``clarify``   the gateway asked. ``missing_params`` with a workflow target
                  renders the typed FORM (plan §2.4) — that is the resolvable
                  shape of "I need more"; any other reason renders the choices.
    ``kb_answer`` the KB cascade answers, the verifier decides whether the text
                  may be shown, and the chips come from the turn's own ranked
                  candidates.
    ``teach`` / ``status`` read-only kinds (spec tax-reconciliation-onboarding
                  R-1) ⇒ ``intent/chat_kinds``: a link to the teach session
                  ``open_teach`` opened, or the caller's latest runs. Templated
                  from platform rows, never model text.
    ``gate=ask``  an effectful plan ⇒ park a confirmation bound to
                  ``plan_hash`` and show the confirm card. Nothing runs here.
    other         an effectful kind this slice cannot start from chat (a tool
                  call belongs to T-16) ⇒ a ``held`` card, never a confirm card
                  the server could not honour.

    ``turn_context`` + ``on_context`` (an attachment turn, spec cowork-sheet-row-enrich):
    the gateway may route to the label the context offered, or end with
    ``clarify/context_empty``; both outcomes are rendered by ``on_context`` (the
    context owns its cards), every other outcome exactly as below.

    ``conversation_id`` is the Cowork thread id: KB answers of one thread share one
    ``kb_conversation`` (:func:`_kb_answer`).
    """
    from services.runtime.ai import chat_confirm
    from services.runtime.intent.chat_kinds import READ_KINDS, reply_for_plan
    from services.runtime.intent.context import allowed_labels
    from services.runtime.intent.gateway import (
        OUTCOME_BLOCKED, OUTCOME_CLARIFY, OUTCOME_PLAN, new_turn_id,
    )
    from services.runtime.intent.plan import GATE_ALLOW

    turn = turn_id or new_turn_id()
    allowed = allowed_labels(conn, principal, tenant_id=tenant_id)
    context = definition_of(conn, label, tenant_id) if label else {}
    definition = context.get("definition") or {}

    submitted, problems = dict(values or {}), {}
    if kind == "form" and values:
        refusal = guard_form_values(
            conn, values=values, fields=definition.get("inputs") or (),
            tenant_id=tenant_id, turn_id=turn)
        if refusal:
            return TurnResult(turn, cards=(
                cards.held("guard_blocked", refusal),))
        problems = cards.value_problems(definition, submitted)
    # A chip or a form answers ``of_turn``: slot filling reads ITS sentence (#1595).
    text = text or answered_turn_text(
        conn, kind=kind, label=label, tenant_id=tenant_id, turn_id=of_turn,
        principal_sub=str(getattr(principal, "username", "")))

    outcome = route_turn(
        conn, principal=principal, text=text or allowed.title_of(label or ""),
        tenant_id=tenant_id, turn_id=turn, chosen_label=label,
        inputs={k: v for k, v in submitted.items() if k not in problems} or None,
        allowed=allowed, context=turn_context,
        principal_token=principal_token)  # R-4: read-tool choices load as the requester
    plan = outcome.plan

    # The definition must come from the plan the ROUTER produced, not only from a
    # label the client happened to send: on a plain `text` turn there IS no
    # chosen label (discovering the target is the router's whole job), so looking
    # it up from the request alone left `definition` empty — and the
    # `missing_params` branch below then degraded to a formless clarify with zero
    # options instead of the typed form that collects exactly what is missing.
    # One lookup keyed on `plan.target` covers text / chip / form identically;
    # a non-workflow plan (`kb:*`) yields {} and keeps whatever we already had.
    if plan is not None and plan.target and plan.target != label:
        resolved = definition_of(conn, plan.target, tenant_id)
        if resolved:
            context = resolved
            definition = resolved.get("definition") or definition

    if outcome.outcome == OUTCOME_BLOCKED:
        copy = (REFUSAL_INPUT if not plan
                else "Em chưa được phép làm việc này giúp anh chị.")
        reason = "guard_blocked" if not plan else "policy_denied"
        return TurnResult(outcome.turn_id or turn,
                          cards=(cards.held(reason, copy),))

    if on_context is not None and (
            outcome.reason == "context_empty" or (
                outcome.outcome == OUTCOME_PLAN and plan is not None
                and plan.label_source == "context")):
        return on_context(outcome)

    asks = plan is not None and bool(definition) and (problems or (
        outcome.outcome == OUTCOME_CLARIFY and outcome.reason == "missing_params"))
    form = cards.missing_form(  # R-2: only what is still missing (one rule, both surfaces)
        with_samples(definition, conn, tenant_id=tenant_id,  # sample R-5: "Tải file mẫu"
                     workflow_id=context.get("workflow_id")),
        plan, title=str(context.get("name") or plan.target), text=text,
        today=today, submitted=submitted if kind == "form" else None,
        problems=problems, turn_id=outcome.turn_id) if asks else None
    if form is not None:
        notes = " ".join(problems.values())
        return TurnResult(outcome.turn_id, cards=(form,),
                          text=f"{outcome.question} {notes}".strip()
                          if outcome.outcome == OUTCOME_CLARIFY else notes)
    if outcome.outcome == OUTCOME_CLARIFY:
        return TurnResult(outcome.turn_id, text=outcome.question, cards=(
            cards.clarify(turn_id=outcome.turn_id, reason=outcome.reason,
                          question=outcome.question,
                          options=outcome.options),))

    if plan is None:  # defensive: a plan outcome always carries a plan
        return TurnResult(outcome.turn_id or turn, cards=(
            cards.held("policy_denied", REFUSAL_OUTPUT),))

    if plan.kind == "kb_answer":
        question = text or allowed.title_of(plan.target)
        reply, verdict, citations = _kb_answer(
            conn, principal=principal, tenant_id=tenant_id, question=question,
            turn_id=outcome.turn_id, cowork_conversation_id=conversation_id)
        if verdict == TURN_PAUSED:  # R-40: the admin's own notice, not model text
            return TurnResult(outcome.turn_id, text=reply)
        if verdict != "answered":
            return TurnResult(outcome.turn_id, cards=(
                cards.held("verify_failed", reply or REFUSAL_OUTPUT),))
        refusal = guard_answer(conn, question=question, answer=reply,
                               tenant_id=tenant_id, turn_id=outcome.turn_id)
        if refusal:
            return TurnResult(outcome.turn_id, cards=(
                cards.held("guard_blocked", refusal),))
        after: list[dict[str, Any]] = list(cards.citations_from_kb(citations))
        chips = cards.next_steps_from_candidates(
            outcome.t0_top, titles=allowed.titles, allowed=allowed.labels,
            exclude=(plan.target,), turn_id=outcome.turn_id)
        if chips:
            after.append(chips)
        return TurnResult(outcome.turn_id, text=reply, cards=tuple(after))

    if plan.kind in READ_KINDS:
        reply = reply_for_plan(conn, plan=plan, principal=principal,
                               tenant_id=tenant_id, allowed=allowed, text=text,
                               open_teach=open_teach)
        return TurnResult(outcome.turn_id, text=reply.text, cards=reply.cards)

    if not chat_confirm.is_startable(plan.kind, plan.target):
        return TurnResult(outcome.turn_id, cards=(cards.held(
            "policy_denied",
            "Việc này cần công cụ chưa mở trên kênh chat — em chưa làm được."),))

    # Effectful and startable. ``gate == allow`` cannot happen for a run kind
    # (``intent/gate.py`` makes every workflow a write), but if it ever did,
    # asking a human is the fail-safe direction, not starting silently. A READ tool
    # plan is allowed by the gate and is still confirmed (R-7: one door for tools).
    if plan.gate == GATE_ALLOW and plan.kind in chat_confirm.RUN_KINDS:
        logger.warning("cowork turn %s: run plan arrived pre-allowed — asking "
                       "for confirmation anyway", outcome.turn_id)
    task_id, card = park_confirmation(conn, plan=plan, principal=principal,
                                      tenant_id=tenant_id, context=context)
    return TurnResult(outcome.turn_id, cards=(card,), confirm_task_id=task_id)


def park_confirmation(
    conn: Any, *, plan: Any, principal: Any, tenant_id: str,
    context: Mapping[str, Any] | None = None,
) -> tuple[str | None, dict[str, Any]]:
    """Park a run plan behind ``plan_hash`` and build its confirm card.

    Returns ``(None, held card)`` for a tool plan this tenant may not run.

    ONE implementation for every chat surface (Cowork ``/chat`` and Portal Tím
    ``/kb/chat`` — spec tax-reconciliation-onboarding R-1): the confirmation row
    and the card that presents it must not differ by door, because the consume
    side (``chat_confirm.consume_confirmation``) is shared.
    """
    from services.runtime.ai import chat_confirm
    from services.runtime.ai.mcp_chat_plan import ToolPlanError, compile_tool_plan, is_tool_plan
    from services.runtime.ai.mcp_tool_choice import ToolChoiceError

    if is_tool_plan(plan.kind, plan.target):
        # mcp-enablement R-7: the tool runs as an ephemeral workflow compiled NOW, so the
        # card previews exactly the definition the confirmation will start.
        try:
            context = compile_tool_plan(conn, plan=plan, principal=principal,
                                        tenant_id=tenant_id)
        except (ToolPlanError, ToolChoiceError) as exc:
            logger.warning("tool plan %s refused: %s", plan.target, exc)
            return None, cards.held(
                "policy_denied", "Công cụ này chưa được mở cho đơn vị — em chưa làm được.")
    context = context if context else definition_of(conn, plan.target, tenant_id)
    name = str(context.get("name") or plan.target)
    task_id = chat_confirm.create_confirmation(
        conn, tenant_id=tenant_id, plan=plan,
        principal_sub=str(getattr(principal, "username", "")),
        title=f"Xác nhận: {name}", worker_id=context.get("worker_id"),
        workflow_id=context.get("workflow_id"))
    definition = context.get("definition") or {}
    card = cards.confirm_from_plan(plan, definition=definition, title=f"Xác nhận {name.lower()}",
                                   edit_form=_edit_form_of(plan, definition, name, tenant_id))
    return task_id, card


def _edit_form_of(plan: Any, definition: Mapping[str, Any], name: str,
                  tenant_id: str) -> dict[str, Any] | None:
    """The "Sửa" form of a plain workflow run; a tool / sheet plan has none (not its inputs)."""
    from services.runtime.ai.chat_card_form import edit_form
    from services.runtime.ai.mcp_chat_plan import is_tool_plan
    from services.runtime.intent.slots import tenant_today

    if getattr(plan, "kind", "") != "run_workflow" or is_tool_plan(plan.kind, plan.target):
        return None
    return edit_form(definition, plan, title=name, today=tenant_today(tenant_id))


__all__ = [
    "COWORK_GUARD", "REFUSAL_INPUT", "REFUSAL_OUTPUT", "SURFACE_COWORK",
    "TurnResult", "definition_of", "guard_answer", "guard_form_values",
    "park_confirmation", "route_turn", "run_turn", "workflow_context",
]
