"""Portal Tím (``POST /kb/chat``) through the ONE Intent Gateway (spec R-1).

Spec ``docs/specs/tax-reconciliation-onboarding.html`` T-1 / R-1 / R-2. Before
this module the Portal had its own closed five-label router
(``ai/kb_answer_router``) and could only ever ANSWER: "chạy quy trình X" became a
policy lookup (gap G-1). Now every Portal turn meets the same gateway Cowork
uses, and only then:

* ``kb:*`` (or a turn the guard refused) ⇒ ``None`` — the caller runs the
  UNCHANGED ``run_kb_turn`` cascade, which owns the answer, the persona refusal
  copy and the ``guard_event``. Nothing about a KB answer changes.
* ``workflow:<id>`` ⇒ a ``confirm`` card bound to ``plan_hash`` (the SAME
  ``chat_confirm`` row Cowork parks — ``surface_cowork.park_confirmation``);
  ``POST /kb/chat/confirm`` consumes it and starts the run.
* ``teach`` ⇒ opens a teach session and links to it.
* ``status`` / ``status:<id>`` ⇒ the caller's latest runs as ``run_status`` cards.
* a clarify outcome ⇒ a ``clarify`` card whose options post back ``intent_label``.
* a run that still needs inputs ⇒ the typed ``form`` card IN the chat, asking only
  what is missing (the SAME builder Cowork uses, ``chat_cards.missing_form``), plus a
  secondary link to the full run form; ``ChatBody.form`` posts it back into this same
  gateway path (spec access-request-chat-self-service R-1/R-2).

The non-KB reply goes out as ONE ``done`` frame carrying ``cards`` (validated
``chat_card`` union, the same builders Cowork uses). The reply is NOT written to the
KB transcript: ``kb_message`` is the Q&A record (verdict/tier/citations), and the
audit row of the turn is ``intent_event`` (written by the gateway). The person's own
row IS written, by the caller (``routes_kb_chat._prepare_turn``, #2968), so reopening
the conversation shows what they asked. The frame carries ``message_id = null`` (no
feedback on a card) and echoes the conversation, which the caller has already opened.

Guard: the gateway's S0 runs ``guard.check_input`` on surface ``kb_chat``. When
the turn is then handed to the KB cascade, its own input guard sees the SAME
(surface, tenant, text) key and is served from the verdict cache on a first
turn; a follow-up carries guard context, so it pays one more guard call — the
cost is recorded in the stage handoff (open issue), not hidden.
"""
from __future__ import annotations

import logging
from typing import Any, Callable

from prometheus_client import Counter

from .auth import Principal

logger = logging.getLogger("agentos.api.intent_chat")

#: Portal turns by where the gateway sent them (``kb`` = the unchanged cascade).
PORTAL_ROUTE = Counter(
    "agentos_kb_chat_intent_route_total",
    "Portal Tím turns by gateway outcome (kb | card | error_fallback)",
    ["route"],
)

#: Permission that lets a Portal turn be routed to anything but the KB. A
#: ``kb.read``-only user keeps the exact pre-gateway behaviour.
ROUTE_PERMISSION = "intent.route"
#: ``done.tier`` of a turn the gateway answered with cards (KB tiers are T0…T2).
TIER_INTENT = "intent"
#: Portal path of a workflow (run form, history).
WORKFLOW_PATH = "/workflows/{workflow_id}"
#: Label of the secondary link to the workflow's full run form (R-1).
FULL_FORM_LABEL = "Mở biểu mẫu đầy đủ"
#: Name of a teach session opened from chat (shown in "Bản nháp đang dở").
_TEACH_NAME_CHARS = 80


def teach_opener(principal: Principal, tenant_id: str) -> Callable[[str], str]:
    """``text -> session_id``: open a bare teach session for ``principal``.

    Same store + same hourly budget as the wizard's ``POST /teach/from-requirement``
    (``teams_session_create_limit_per_hour``), so chat is not a second, unmetered
    door onto session creation. No analysis is started here: the person lands on
    the teach chat with their sentence already recorded as the description.
    """
    def _open(text: str) -> str:
        from services.runtime.intent.chat_kinds import TeachUnavailable

        from ._teams_rate_limit import check_tenant_limit
        from services.runtime.ai.process_ir.version import stamp_new_session

        from .config import settings
        from .teams_session_store import get_teams_session_store

        limit = settings.teams_session_create_limit_per_hour
        if not check_tenant_limit(tenant_id, "sessions", limit, 3600):
            raise TeachUnavailable(
                "Đơn vị đã mở nhiều phiên Dạy việc trong một giờ qua. Anh chị mở "
                "lại bản nháp đang dở hoặc thử lại sau ít phút nhé.")
        description = " ".join(str(text or "").split())
        store = get_teams_session_store()
        session_id = store.create_session(
            tenant_id, owner=principal.username,
            name=description[:_TEACH_NAME_CHARS] or "Dạy việc từ trò chuyện")
        store.update(session_id, typed_description=description)
        stamp_new_session(store, session_id, tenant_id)  # teach-compose-v2 R-14: once
        return session_id

    return _open


def parse_intent_label(raw: str | None) -> str | None:
    """``ChatBody.intent_label`` → a grammar-valid label or 422 (never guessed)."""
    from fastapi import HTTPException
    from services.runtime.intent.labels import is_valid_label

    if raw and not is_valid_label(raw):
        raise HTTPException(422, {"error": "VALIDATION_ERROR",
                                  "fields": {"intent_label": "không hợp lệ"}})
    return raw or None


def _may_route(principal: Principal) -> bool:
    from .authz_evaluator import authorize

    return bool(authorize(principal, ROUTE_PERMISSION).allow)


def _done(*, reply: str, cards: tuple | list, turn_id: str, intent: str,
          conversation_id: str | None, verdict: str = "answered") -> dict[str, Any]:
    return {"event": "done", "data": {
        "reply": reply, "verdict": verdict, "tier": TIER_INTENT,
        "intent": intent, "turn_id": turn_id, "conversation_id": conversation_id,
        "message_id": None, "cards": list(cards)}}


def _clarify(outcome: Any, *, allowed: Any) -> tuple[str, list[dict]] | None:
    """A clarify card, or ``None`` when every option is a KB answer anyway."""
    from services.runtime.ai import chat_cards as cards
    from services.runtime.intent.labels import FALLBACK_LABEL

    options = [dict(o) for o in outcome.options]
    if not any(not str(o.get("label", "")).startswith("kb:") for o in options):
        return None  # nothing to choose between but answers ⇒ just answer
    if not any(str(o.get("label", "")).startswith("kb:") for o in options):
        options = options[:3] + [{"label": FALLBACK_LABEL, "p": 0.0,
                                  "title": allowed.title_of(FALLBACK_LABEL)}]
    card = cards.clarify(turn_id=outcome.turn_id, reason=outcome.reason,
                         question=outcome.question, options=options,
                         allow_free_text=True)
    return outcome.question, [card]


def _missing_inputs(
    plan: Any, *, conn: Any, tenant_id: str, text: str = "",
    submitted: dict | None = None, problems: dict | None = None,
    turn_id: str | None = None,
) -> tuple[str, list[dict]]:
    """A run that cannot start yet ⇒ the in-chat form (R-1) + the full-form link.

    The form asks only what is missing (R-2: ``chat_cards.missing_form``, the one rule
    Cowork applies too) plus, after a submission, the person's own values and the
    refused ones with their reason. No renderable field ⇒ only the link, as before.
    """
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai.chat_card_samples import with_samples
    from services.runtime.ai.surface_cowork import definition_of
    from services.runtime.intent.labels import ref_of
    from services.runtime.intent.slots import tenant_today

    context = definition_of(conn, plan.target, tenant_id)
    name = str(context.get("name") or plan.target)
    path = WORKFLOW_PATH.format(workflow_id=ref_of(plan.target))
    definition = context.get("definition") or {}
    shown = with_samples(definition, conn, tenant_id=tenant_id,  # R-5: "Tải file mẫu"
                         workflow_id=context.get("workflow_id"))
    form = cards.missing_form(shown, plan, title=name, text=text,
                              today=tenant_today(tenant_id), submitted=submitted,
                              problems=problems, turn_id=turn_id) if definition else None
    link = cards.next_steps([{"id": path, "kind": "link", "label": (
        FULL_FORM_LABEL if form else f"Mở «{name}» để nhập thông tin")}])
    links = [link] if link else []
    if form is None:
        # the run form's own wording: each missing key as its declared ``label``
        labels = {str(i.get("name")): str(i.get("label") or i.get("name"))
                  for i in definition.get("inputs") or []
                  if isinstance(i, dict) and i.get("name")}
        asked = ", ".join(labels.get(str(k), str(k)) for k in plan.missing)
        return (f"Để chạy «{name}», em cần thêm: {asked}. "
                "Anh chị mở quy trình để nhập rồi chạy giúp em nhé."), links
    asked = ", ".join(str(f["label"]) for f in form["fields"])
    notes = " ".join(str(f["note"]) for f in form["fields"]
                     if f.get("note") and f.get("source") != "derived")
    reply = (f"Để chạy «{name}», em cần thêm: {asked}. Anh chị điền ngay bên dưới "
             f"rồi bấm «{form['submit_label']}» giúp em nhé. {notes}").strip()
    return reply, [form, *links]


def portal_turn(
    conn: Any, principal: Principal, tenant_id: str, *, text: str,
    turn_id: str, conversation_id: str | None, chosen_label: str | None = None,
    principal_token: str | None = None, form: dict | None = None,
) -> list[dict[str, Any]] | None:
    """Route one Portal turn. ``None`` ⇒ run the KB cascade exactly as before.

    ``form`` = a submitted form card ``{of_turn, form_id, values}`` (``ChatBody.form``);
    its ``form_id`` is the label, re-checked by the gateway like any pinned label.

    A gateway FAULT (not a decision) degrades to the KB cascade — the direction
    that can never cause an effect, and the gateway's own fallback target — and is
    counted + logged at ERROR, never silent (rules §0 inv. 4). A clarify / block
    is a decision and is rendered, not swallowed.
    """
    if not _may_route(principal):
        PORTAL_ROUTE.labels(route="kb").inc()
        return None
    try:
        routed = _route(conn, principal, tenant_id, text=text, turn_id=turn_id,
                        conversation_id=conversation_id, chosen_label=chosen_label,
                        principal_token=principal_token, form=form)
    except Exception as exc:  # noqa: BLE001 — degrade to the KB cascade, metered
        logger.error("kb chat %s: intent gateway failed, answering from KB: %s",
                     turn_id, exc)
        PORTAL_ROUTE.labels(route="error_fallback").inc()
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001 — cleanup only
            logger.debug("kb chat %s: rollback after gateway fault failed", turn_id)
        return None
    PORTAL_ROUTE.labels(route="kb" if routed is None else "card").inc()
    return routed


def _route(
    conn: Any, principal: Principal, tenant_id: str, *, text: str,
    turn_id: str, conversation_id: str | None, chosen_label: str | None,
    principal_token: str | None = None, form: dict | None = None,
) -> list[dict[str, Any]] | None:
    from services.runtime.ai import chat_cards as cards
    from services.runtime.ai import chat_confirm
    from services.runtime.ai.surface_cowork import (
        REFUSAL_INPUT, definition_of, guard_form_values, park_confirmation, prior_turn_text,
    )
    from services.runtime.intent.chat_kinds import READ_KINDS, reply_for_plan
    from services.runtime.intent.context import allowed_labels
    from services.runtime.intent import ticket_ref
    from services.runtime.intent.gateway import (
        OUTCOME_BLOCKED, OUTCOME_CLARIFY, TurnContext, gateway_turn,
    )

    submitted: dict = dict((form or {}).get("values") or {})
    problems: dict = {}
    if form is not None:
        chosen_label = str(form["form_id"])
        definition = definition_of(conn, chosen_label, tenant_id).get("definition") or {}
        refusal = guard_form_values(  # R-1: a form value never reaches a plan unjudged
            conn, values=submitted, fields=definition.get("inputs") or (),
            tenant_id=tenant_id, turn_id=turn_id, surface="kb_chat")
        if refusal:
            return [_done(reply=refusal, cards=[cards.held("guard_blocked", refusal)],
                          turn_id=turn_id, intent=chosen_label,
                          conversation_id=conversation_id, verdict="abstained")]
        problems = cards.value_problems(definition, submitted)
        text = prior_turn_text(conn, tenant_id=tenant_id, turn_id=form.get("of_turn"),
                               principal_sub=principal.username) or text
    if form is None:
        # #3077: a ticket of ANOTHER chain is refused with the right chain named: no run,
        # no Jira read, no other use case (one decision in ticket_ref.other_chain)
        foreign = ticket_ref.other_chain(conn, tenant_id=tenant_id, text=text)
        if foreign is not None:
            copy = ticket_ref.other_chain_refusal(foreign)
            return [_done(reply=copy, cards=[cards.held("policy_denied", copy)],
                          turn_id=turn_id, intent=chosen_label or "",
                          conversation_id=conversation_id, verdict="abstained")]
    allowed = allowed_labels(conn, principal, tenant_id=tenant_id)
    # #2201: a turn that is ONLY a ticket key / link offers the tenant's intake workflow
    # (code, no model); the gateway still checks RBAC and verifies the key as the person.
    ticket = None if form is not None or chosen_label else ticket_ref.propose(
        conn, tenant_id=tenant_id, text=text)
    picked_reroute, picked = False, chosen_label
    if ticket is None and form is None and chosen_label:
        # #2492: a use case picked on a clarify card for a ticket goes through intake
        ticket = ticket_ref.reroute(conn, tenant_id=tenant_id, text=text, target=chosen_label)
        picked_reroute = ticket is not None
        chosen_label = None if picked_reroute else chosen_label

    def ask(context: Any, pinned: str | None, request: str) -> Any:
        return gateway_turn(
            conn, principal=principal, surface="kb_chat", text=text,
            tenant_id=tenant_id, turn_id=turn_id, chosen_label=pinned,
            inputs={k: v for k, v in submitted.items() if k not in problems} or None,
            allowed=allowed, principal_token=principal_token,
            context=None if context is None else TurnContext(lambda: context, request=request))

    # a rerouted ticket (#2492) is the work the person already chose: request "" so a
    # question-shaped turn does not drop it; a ticket-only turn (#2201) keeps its words
    outcome = ask(ticket, chosen_label, "" if picked_reroute else text)
    if picked_reroute and outcome.outcome == OUTCOME_BLOCKED and outcome.plan is None:
        outcome, ticket = ask(None, picked, text), None  # intake refused ⇒ the pick itself
    plan = outcome.plan
    if ticket is None and form is None and plan is not None and plan.kind == "run_workflow":
        # #2492: Stage A chose a use case the intake workflow routes; the turn names a ticket
        again = ticket_ref.reroute(conn, tenant_id=tenant_id, text=text, target=plan.target)
        if again is not None:
            second = ask(again, None, "")
            if not (second.outcome == OUTCOME_BLOCKED and second.plan is None):
                outcome, plan, ticket = second, second.plan, again  # refused ⇒ keep the first
    if (ticket is None and form is None and not picked and outcome.outcome == OUTCOME_CLARIFY
            and outcome.reason != "missing_params"):
        # #2507: Stage A could not settle the work, but the turn names ONE ticket ⇒ the intake
        # workflow reads it and routes it (a pasted ticket + its summary, TADS-67681)
        again = ticket_ref.intake(conn, tenant_id=tenant_id, text=text)
        if again is not None:
            second = ask(again, None, text)  # a question about the ticket stays a question
            if not (second.outcome == OUTCOME_BLOCKED and second.plan is None):
                outcome, plan, ticket = second, second.plan, again  # refused ⇒ the question
    if outcome.outcome == OUTCOME_BLOCKED and plan is None and form is not None:
        # a submitted form is no question for the KB: refuse on the card's own turn
        copy = (REFUSAL_INPUT if outcome.reason != "target_not_allowed"
                else "Em chưa được phép làm việc này giúp anh chị.")
        return [_done(reply=copy, cards=[cards.held(
            "policy_denied" if outcome.reason == "target_not_allowed" else "guard_blocked",
            copy)], turn_id=turn_id, intent=chosen_label or "",
            conversation_id=conversation_id, verdict="abstained")]
    if outcome.outcome == OUTCOME_BLOCKED and plan is None:
        return None  # guard refusal: the KB cascade owns the copy + guard_event
    if plan is not None and plan.kind == "kb_answer" and outcome.outcome != OUTCOME_BLOCKED:
        return None
    label = outcome.label or (plan.target if plan else "")

    def frame(reply: str, built: list, verdict: str = "answered") -> list[dict]:
        return [_done(reply=reply, cards=built, turn_id=turn_id, intent=label,
                      conversation_id=conversation_id, verdict=verdict)]

    if outcome.outcome == OUTCOME_BLOCKED:
        copy = "Em chưa được phép làm việc này giúp anh chị."
        return frame(copy, [cards.held("policy_denied", copy)], "abstained")
    asks = bool(problems) or (  # a refused value is asked again, never dropped
        outcome.outcome == OUTCOME_CLARIFY and outcome.reason == "missing_params")
    if asks and plan is not None and plan.kind == "run_workflow":
        return frame(*_missing_inputs(plan, conn=conn, tenant_id=tenant_id, text=text,
                                      submitted=submitted if form else None,
                                      problems=problems, turn_id=outcome.turn_id))
    if outcome.outcome == OUTCOME_CLARIFY:
        clarified = _clarify(outcome, allowed=allowed)
        return frame(*clarified) if clarified else None
    if plan.kind in READ_KINDS:
        reply = reply_for_plan(conn, plan=plan, principal=principal,
                               tenant_id=tenant_id, allowed=allowed, text=text,
                               open_teach=teach_opener(principal, tenant_id))
        return frame(reply.text, list(reply.cards))
    if not chat_confirm.is_startable(plan.kind, plan.target):
        copy = "Việc này cần công cụ chưa mở trên kênh chat — em chưa làm được."
        return frame(copy, [cards.held("policy_denied", copy)], "abstained")
    task, card = park_confirmation(conn, plan=plan, principal=principal,
                                   tenant_id=tenant_id)
    if task is None:  # a tool this tenant may not run (R-7) — refused, nothing parked
        return frame(card["text"], [card], "abstained")
    logger.info("kb chat %s: run plan %s parked for confirmation", turn_id,
                plan.target)
    if ticket is not None and _base_id(plan.target) == _base_id(ticket.label):
        # #2521 (playbook «dán ticket ⇒ W1-01 ⇒ MỘT phiếu»): the intake workflow only READS before
        # its own Monitor / PL card, so this confirm is sent by the client at once (the same
        # /kb/chat/confirm gates: runs.trigger, is_startable, idempotency) instead of a 2nd card
        return frame("Em tiếp nhận ticket và chạy tiếp ngay — phiếu chọn Monitor / xác nhận "
                     "(nếu cần) sẽ hiện ngay bên dưới.", [{**card, "auto_confirm": True}])
    return frame(f"{card['title']}? Anh chị xem lại rồi bấm Đồng ý để em chạy.",
                 [card])


def _base_id(label: Any) -> str:
    """``workflow:wf_ams_w1_01.long_chau`` → ``wf_ams_w1_01``."""
    return str(label or "").split(":", 1)[-1].split(".", 1)[0]


__all__ = [
    "FULL_FORM_LABEL", "ROUTE_PERMISSION", "TIER_INTENT", "parse_intent_label", "portal_turn",
    "teach_opener",
]
