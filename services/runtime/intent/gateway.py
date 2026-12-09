"""The Intent Gateway: one entry point, S0 → S7 (R-14, SDD ch.3.5).

Every conversational surface (Portal, RAI Cowork, FPT Chat, A2A) hands a turn to
:func:`gateway_turn` and gets back either a typed :class:`~services.runtime.
intent.plan.JobPlan` or a question. It never gets "the model decided to call a
tool": the only thing a model contributes is a label (and a mood), and both are
bounded by what the router offered and what RBAC allowed.

Stage order, and what each stage may NOT do:
  * **S0** guard then redact. Guard sees the raw text (a verdict must judge what
    was actually said); everything downstream — model prompts, the audit row —
    sees only the redacted text.
  * **S1** the allowed label set. Nothing outside it can be scored.
  * **S2** kNN with RBAC inside the SQL. Returns a decision, not a guess.
  * **S3** decision tier, only when S2 said it is needed. Chooses WITHIN the
    candidates; it cannot invent a label. Tier down ⇒ clarify, never assume.
  * **S4** compile the plan in code. Missing required inputs ⇒ elicit.
  * **S5** gate deny → ask → allow. No model can overturn a deny.
  * **S6** dispatch through the single executor (optional: the eval runs S0–S5).
  * **S7** audit + metrics, always.

``settings`` are read once per turn and carried immutably, so a concurrent
Settings change cannot make the turn route on one threshold and audit on another.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from . import config as intent_config
from . import decision as t1
from . import router, slot_derive, slot_options, slots, stage_a, stage_a_decide, stage_b
from .context import AllowedLabels, admits, allowed_labels
from .gate import GateDecision, effect_and_level, policy_gate
from .labels import FALLBACK_LABEL, is_effectful_prefix, kind_of, split
from .metrics import (
    INTENT_BLOCKED, INTENT_CLARIFY, INTENT_FAMILY, INTENT_KB_FALLBACK, INTENT_ROUTE, count,
    observe,
)
from .plan import GATE_DENY, JobPlan, compile_plan, target_schema, with_gate

#: Surfaces allowed to use the gateway. A new surface must be added HERE (and to
#: the guard registry) — the contract test in ``test_intent_gateway.py`` fails on
#: an unknown surface, so a surface cannot quietly bypass guard + audit.
INTENT_SURFACES: tuple[str, ...] = (
    "kb_chat", "teams_chat", "cowork", "fptchat", "a2a",
)

OUTCOME_PLAN = "plan"
OUTCOME_CLARIFY = "clarify"
OUTCOME_BLOCKED = "blocked"

#: ``wants_action`` probability at or above which the turn is a REQUEST to act.
#: 0.5 is the neutral point of the Noul readout, not a tuned threshold — tuning
#: it needs the bake-off's confusion matrix first (SDD 3.11 item 7).
WANTS_ACTION_AT = 0.5


# What a turn carries besides text (an attachment) — its own module (size budget).
from .turn_context import (  # noqa: E402 - re-exported names of this module
    ContextCandidate, TurnContext, _asks_something_else,
)


class SurfaceError(ValueError):
    """An unknown surface tried to use the gateway (fail-loud)."""


@dataclass(frozen=True)
class GatewayOutcome:
    """What the gateway decided, in a shape every surface can render."""

    outcome: str
    #: set when ``outcome == "plan"``
    plan: JobPlan | None = None
    gate: GateDecision | None = None
    #: set when ``outcome == "clarify"``
    reason: str = ""
    question: str = ""
    options: tuple[dict[str, Any], ...] = ()
    #: always set — the audit view of the turn
    turn_id: str = ""
    label: str = ""
    label_source: str = "t0"
    t0_top: tuple[dict[str, Any], ...] = ()
    t1: dict[str, Any] | None = None
    decision: str = ""
    event_id: int | None = None
    dispatch: Any = None
    allowed: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": self.outcome, "turn_id": self.turn_id,
            "label": self.label, "label_source": self.label_source,
            "decision": self.decision, "reason": self.reason,
            "question": self.question, "options": list(self.options),
            "plan": self.plan.to_dict() if self.plan else None,
            "gate": self.gate.gate if self.gate else None,
            "t0_top": list(self.t0_top), "t1": self.t1,
        }


def new_turn_id() -> str:
    return "turn_" + secrets.token_hex(6)


def _guard_and_redact(
    conn: Any, text: str, *, surface: str, tenant_id: str, turn_id: str,
) -> tuple[str, Any, bool]:
    """S0. Returns ``(redacted_text, verdict, blocked)``.

    Redaction runs on **every** path, including a block. Review Pass 5 found the
    blocked branch auditing ``text[:2000]`` — the RAW turn — into a column named
    ``text_redacted``: exactly the turns a guard refuses are the ones most likely
    to carry the sensitive string, so that path leaked PII at rest and contradicted
    both this module's docstring and rules §4.5/§4.6. The redactor is
    deterministic (regex + NER, no model call), so redacting a refused turn costs
    nothing.

    ``blocked`` is returned explicitly instead of signalling with an empty string:
    an empty/whitespace turn also redacts to ``""`` and would otherwise be audited
    as a guard block that never happened.
    """
    from services.runtime.ai import guard
    from services.runtime.ai.redactor import RedactionPolicy, Redactor

    verdict = guard.check_input(text, conn=conn, surface=surface,
                               tenant_id=tenant_id, turn_id=turn_id)
    # Identity masking only: a routing turn is matched against the example
    # corpus, so masking sample VALUES too would strip the very words that
    # identify the work ("đối soát MBBank"). Same policy shape the finetuning
    # dataset builder uses (``RedactionPolicy(domain=…, feature=…)``).
    policy = RedactionPolicy(domain="platform", feature="intent.gateway", mask_identity=True,
                             link_hosts=intent_config.all_derive_hosts(tenant_id))
    redacted, _ = Redactor().redact(text, policy, tenant_id=tenant_id)
    blocked = getattr(verdict, "action", "allow") != "allow"
    return str(redacted), verdict, blocked


def _clarify_options(
    top: Sequence[router.Candidate], allowed: AllowedLabels,
    probs: Mapping[str, float] | None = None, chips: Sequence[str] = (),
) -> tuple[dict[str, Any], ...]:
    """Clarify choices, titled for humans (never raw labels in the question).

    ``chips`` (Stage A / Stage B) fix WHICH labels are offered, best first, KB chip
    last; without them the first four candidates are offered (near-duplicate card).
    """
    sims = {c.label: c.sim for c in top}
    labels = list(chips) if chips else [c.label for c in top[:4]]
    out: list[dict[str, Any]] = []
    for label in labels:  # a label with no human title is omitted, never shown as an id (R-6)
        if (title := allowed.display_title(label)) is not None:
            p = (probs or {}).get(label, sims.get(label, 0.0))
            out.append({"label": label, "title": title, "p": round(float(p), 4)})
    return tuple(out)


def _t0_top(top: Sequence[router.Candidate]) -> tuple[dict[str, Any], ...]:
    return tuple({"label": c.label, "score": round(c.sim, 6),
                  "source_ref": c.source_ref} for c in top)


_DECISION_OF = {
    stage_a_decide.DECISION_ROUTE: router.DECISION_ROUTE,
    stage_a_decide.DECISION_FALLBACK: router.DECISION_FALLBACK,
    stage_a_decide.DECISION_T1: router.DECISION_T1,
    stage_a_decide.DECISION_CLARIFY: router.DECISION_T1,
}


def _as_verdict(res: stage_a_decide.Resolution) -> router.RouterDecision:
    """The Stage-A resolution in the router's audit shape (shortlist as candidates)."""
    top = tuple(router.Candidate(label=c.label, sim=c.score, source_ref=c.source_ref,
                                 origin=c.origin) for c in res.shortlist)
    return router.RouterDecision(_DECISION_OF[res.decision], res.label, res.score,
                                 res.margin, top, res.reason)


def _clarify(conn: Any, reason: str, chips: Sequence[str],
             top: Sequence[router.Candidate], allowed: AllowedLabels, *, label: str,
             label_source: str, t1_payload: dict[str, Any] | None, turn: str,
             tenant_id: str, sub: str, surface: str, redacted: str, audit: bool,
             ) -> GatewayOutcome:
    """A clarify card with chips (Stage A ambiguous / Stage B middle band)."""
    INTENT_CLARIFY.labels(reason=reason).inc()
    return _finish(conn, GatewayOutcome(
        OUTCOME_CLARIFY, reason=reason, turn_id=turn,
        question="Anh chị muốn làm việc nào ạ?",
        options=_clarify_options(top, allowed, (t1_payload or {}).get("probs"), chips),
        label=label, label_source=label_source, t0_top=_t0_top(top), t1=t1_payload,
        decision="clarify", allowed=allowed.labels),
        tenant_id=tenant_id, principal_sub=sub, surface=surface, text=redacted,
        audit=audit)


def gateway_turn(
    conn: Any, *, principal: Any, surface: str, text: str, tenant_id: str,
    turn_id: str | None = None, chosen_label: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    allowed: AllowedLabels | None = None,
    policy_decision: Mapping[str, Any] | None = None,
    include_tools: bool = True, transport: Any = None,
    audit: bool = True, context: TurnContext | None = None,
    principal_token: str | None = None,
) -> GatewayOutcome:
    """Run S0–S5 (+S7) for one turn. Dispatch (S6) is the caller's step.

    Separating dispatch keeps this function synchronous and side-effect free
    apart from the audit row, which is what lets the eval runner measure the
    REAL engine (same code path, no executor) instead of a copy of it.
    """
    if surface not in INTENT_SURFACES:
        raise SurfaceError(
            f"unknown surface {surface!r}; register it in INTENT_SURFACES and "
            "in the guard surface registry before routing turns through it")
    turn = turn_id or new_turn_id()
    settings = intent_config.load(tenant_id)
    sub = str(getattr(principal, "username", "") or "")
    started = time.perf_counter()

    redacted, verdict, blocked = _guard_and_redact(
        conn, text, surface=surface, tenant_id=tenant_id, turn_id=turn)
    if blocked:
        INTENT_BLOCKED.labels(source="guard").inc()
        return _finish(conn, GatewayOutcome(
            OUTCOME_BLOCKED, reason=str(getattr(verdict, "category", "") or
                                        "guard_block"),
            turn_id=turn, decision="blocked"), tenant_id=tenant_id,
            principal_sub=sub, surface=surface, text=redacted[:2000], audit=audit)

    if allowed is None:
        allowed = allowed_labels(conn, principal, tenant_id=tenant_id,
                                 include_tools=include_tools)

    # S2 — the turn's context, Stage A, or a pinned label (a clarify answer).
    resolution: stage_a_decide.Resolution | None = None
    offered = None
    if context is not None and not chosen_label:
        offered = None if _asks_something_else(context.request) else context.propose()
        if offered is None and not context.request.strip():
            INTENT_CLARIFY.labels(reason="context_empty").inc()
            return _finish(conn, GatewayOutcome(
                OUTCOME_CLARIFY, reason="context_empty", turn_id=turn,
                decision="clarify"), tenant_id=tenant_id, principal_sub=sub,
                surface=surface, text=redacted, audit=audit)
    # RBAC: a pinned label, or a WORKFLOW the turn's context offers (#2201), must be allowed.
    gated = chosen_label or (offered.label if offered is not None
                             and offered.label.startswith("workflow:") else "")
    if gated and not admits(conn, principal, allowed, gated, tenant_id=tenant_id):
        INTENT_BLOCKED.labels(source="rbac").inc()
        return _finish(conn, GatewayOutcome(
            OUTCOME_BLOCKED, reason="target_not_allowed", turn_id=turn,
            label=gated, decision="blocked"), tenant_id=tenant_id,
            principal_sub=sub, surface=surface, text=redacted, audit=audit)
    if offered is not None:
        allowed = allowed.with_label(offered.label, offered.title)
        top = (router.Candidate(offered.label, 1.0),)
        verdict_t0 = router.RouterDecision(router.DECISION_ROUTE, offered.label,
                                           1.0, 1.0, top)
        label_source = "context"
        inputs = dict(offered.inputs)
    elif chosen_label:
        top = (router.Candidate(chosen_label, 1.0),)
        verdict_t0 = router.RouterDecision(router.DECISION_ROUTE, chosen_label,
                                          1.0, 1.0, top)
        label_source = "pinned"
    else:
        # S2 — Stage A: label-balanced scores + the deterministic decision (R-6, R-7).
        scored = stage_a.candidates(
            conn, tenant_id=tenant_id, query_vector=router.embed(redacted),
            labels=allowed.labels, owner_sub=sub)
        resolution = stage_a_decide.resolve(
            scored, settings, question=redacted, names=allowed.names,
            tier_enabled=stage_b.decision_enabled(settings))
        verdict_t0 = _as_verdict(resolution)
        top = verdict_t0.top
        label_source = "t0"
        if resolution.decision == stage_a_decide.DECISION_CLARIFY:
            return _clarify(conn, resolution.reason, resolution.chips, top, allowed,
                            label=resolution.label, label_source="t0",
                            t1_payload=None, turn=turn, tenant_id=tenant_id, sub=sub,
                            surface=surface, redacted=redacted, audit=audit)

    t0_top = _t0_top(top)
    label = verdict_t0.label
    t1_payload: dict[str, Any] | None = None

    # S3 — Stage B (decision model), only where Stage A asked for it.
    if verdict_t0.decision == router.DECISION_T1 and resolution is not None:
        outcome = _run_t1(conn, resolution, allowed, redacted, settings,
                          tenant_id=tenant_id, transport=transport)
        label, label_source, t1_payload, clarify, chips = outcome
        if clarify is not None:
            return _clarify(conn, clarify, chips, top, allowed, label=verdict_t0.label,
                            label_source="t1", t1_payload=t1_payload, turn=turn,
                            tenant_id=tenant_id, sub=sub, surface=surface,
                            redacted=redacted, audit=audit)
    elif verdict_t0.decision == router.DECISION_FALLBACK:
        label = FALLBACK_LABEL
    if label_source == "t0" and label.startswith("kb:"):
        count(INTENT_KB_FALLBACK, reason=verdict_t0.reason or "route")

    # Status granularity: whichever stage chose a status label, the WORKFLOW comes
    # from what the turn names (grounding), else the caller's latest runs (bare).
    if label_source != "pinned" and (label == "status" or label.startswith("status:")):
        label = _status_of(label, redacted, allowed)

    # TD-0614 — near-duplicate workflow names: never pick one. Applies to every
    # path that chose a workflow on its own (T0 route, name grounding, T1); a label
    # the user pinned by answering a clarify question is their choice.
    confusable = () if label_source == "pinned" else _confusable(label, top,
                                                                 allowed, redacted)
    if confusable:
        INTENT_CLARIFY.labels(reason="near_duplicate").inc()
        return _finish(conn, GatewayOutcome(
            OUTCOME_CLARIFY, reason="near_duplicate", turn_id=turn,
            question="Anh chị muốn chạy quy trình nào ạ?",
            options=_clarify_options(confusable, allowed),
            label=label, label_source=label_source, t0_top=t0_top,
            t1=t1_payload, decision="clarify", allowed=allowed.labels),
            tenant_id=tenant_id, principal_sub=sub, surface=surface,
            text=redacted, audit=audit)

    # S4 — fill typed inputs from the turn (code first, never a guess), compile in code.
    schema, answered = target_schema(conn, label, tenant_id=tenant_id), bool(inputs)
    # R-4: choices declared `x-agentos-options-from` are loaded as the requester (once).
    fields, inputs, option_refs = slot_options.prepare(
        conn, schema.fields, label=label, tenant_id=tenant_id, given=inputs,
        principal_token=principal_token, principal_sub=sub)
    # R-4/R-5/R-21 (access-request-chat-self-service): `x-agentos-derive` from a link, then
    derived = slot_derive.prepare(  # (after the fill) from another input's value
        conn, fields, label=label, tenant_id=tenant_id, text=redacted, given=inputs,
        principal_token=principal_token, principal_sub=sub)
    filled = derived.settle(slots.fill(fields, redacted, tenant_id=tenant_id,
                                       given=derived.given, model_fill=settings.slot_model_fill,
                                       conn=conn, surface=surface, turn_id=turn))
    from_slots = slot_derive.prepare_from_slots(fields, filled, reads=derived.reads)
    filled = from_slots.settle(filled)
    effects, level = effect_and_level(label, kind=kind_of(label))
    plan = compile_plan(
        label=label, turn_id=turn, label_source=label_source,
        confidence=verdict_t0.score if label_source != "t1"
        else max((t1_payload or {}).get("probs", {}).values(), default=0.0),
        schema=schema, inputs=filled.params, effects=effects, delegation_level=level,
        ask=() if answered else filled.ask,  # #2076: a stated ambiguous value, asked once
        context_refs=from_slots.context_refs(derived.context_refs(filled, option_refs))
        if fields else None)

    # S5 — gate.
    gate = policy_gate(plan, allowed=allowed, policy_decision=policy_decision)
    plan = with_gate(plan, gate.gate)
    observe("turn", time.perf_counter() - started)

    if gate.gate == GATE_DENY:
        INTENT_BLOCKED.labels(source="policy").inc()
        return _finish(conn, GatewayOutcome(
            OUTCOME_BLOCKED, plan=plan, gate=gate, reason=gate.reason,
            turn_id=turn, label=label, label_source=label_source,
            t0_top=t0_top, t1=t1_payload, decision="blocked",
            allowed=allowed.labels), tenant_id=tenant_id, principal_sub=sub,
            surface=surface, text=redacted, audit=audit)

    if plan.missing:
        INTENT_CLARIFY.labels(reason="missing_params").inc()
        return _finish(conn, GatewayOutcome(
            OUTCOME_CLARIFY, plan=plan, gate=gate, reason="missing_params",
            turn_id=turn, question=slot_options.question(plan),
            options=(), label=label, label_source=label_source, t0_top=t0_top,
            t1=t1_payload, decision="missing", allowed=allowed.labels),
            tenant_id=tenant_id, principal_sub=sub, surface=surface,
            text=redacted, audit=audit)

    INTENT_ROUTE.labels(kind=plan.kind, path=label_source).inc()
    return _finish(conn, GatewayOutcome(
        OUTCOME_PLAN, plan=plan, gate=gate, turn_id=turn, label=label,
        label_source=label_source, t0_top=t0_top, t1=t1_payload,
        decision="route" if verdict_t0.decision != router.DECISION_FALLBACK
        else "fallback", allowed=allowed.labels),
        tenant_id=tenant_id, principal_sub=sub, surface=surface,
        text=redacted, audit=audit)


def _status_of(label: str, text: str, allowed: AllowedLabels) -> str:
    """``status:<the workflow the turn names>`` or bare ``status`` (read-only either way);
    a COMMAND that landed on a status label is the run instead (#2147)."""
    from .grounding import status_or_run

    return status_or_run(label, text, allowed)


def _confusable(
    label: str, top: Sequence[router.Candidate], allowed: AllowedLabels, text: str,
) -> tuple[router.Candidate, ...]:
    """The chosen workflow plus the candidates it cannot be told apart from, or ``()``.

    Candidates = the ``workflow:*`` labels the kNN offered for this turn. Two of
    them with near-duplicate NAMES, and a turn that names none of the words that
    separate them, make the choice ambiguous by construction (:mod:`.grounding`).
    """
    if not label.startswith("workflow:"):
        return ()
    from .grounding import confusable_with

    chosen = label.split(":", 1)[1]
    others = [c.label.split(":", 1)[1] for c in top if c.label.startswith("workflow:")]
    twins = confusable_with(text, chosen, others, allowed.names)
    if not twins:
        return ()
    sims = {c.label: c.sim for c in top}
    picked = [label] + [f"workflow:{wid}" for wid in twins]
    return tuple(router.Candidate(lbl, sims.get(lbl, 0.0)) for lbl in picked)


def _run_t1(
    conn: Any, resolution: stage_a_decide.Resolution, allowed: AllowedLabels,
    redacted: str, settings: intent_config.IntentSettings, *, tenant_id: str,
    transport: Any = None,
) -> tuple[str, str, dict[str, Any] | None, str | None, tuple[str, ...]]:
    """S3. Returns ``(label, label_source, t1_payload, clarify_reason|None, chips)``.

    Stage B (:mod:`.stage_b`) chooses among the Stage-A SHORTLIST — the KB fallback is
    always one of the options (spec tax-reconciliation-onboarding R-2) and the last
    one is "none of these". Tier unreachable ⇒ ASK (never the Stage-A guess, which
    already said it could not separate these labels).
    """
    drop_status = (router.leads_with_imperative(redacted)
                   and not router.asks_status(redacted))
    result = stage_b.run(
        conn, tenant_id=tenant_id, text_redacted=redacted, short=resolution.shortlist,
        titles=allowed.titles, settings=settings,
        is_question=(resolution.family == stage_a.FAMILY_QUESTION
                     or stage_a_decide.asks_about(redacted)),
        drop_status=drop_status, transport=transport)
    payload = result.payload
    if result.band != stage_b.BAND_ROUTE:
        return resolution.label, "t1", payload, result.reason or "low_confidence", result.chips
    if result.label == FALLBACK_LABEL and result.reason:
        count(INTENT_KB_FALLBACK, reason=result.reason)
    label = result.label
    payload = dict(payload or {})
    # Mood check: an effectful label on an informational turn is a question
    # about the procedure, not a request to run it. Deterministic markers first
    # (free, measured); the Noul readout only arbitrates what they flag.
    from .grounding import is_question

    # A QUESTION ("… đang ở bước nào rồi?", "… được không em?") may still be a polite
    # request, so it is not refused outright — the mood readout arbitrates, exactly as
    # for a turn the marker set reads as asking how.
    if is_effectful_prefix(label) and (router.asks_how(redacted) or is_question(redacted)):
        probability = t1.wants_action(
            text_redacted=redacted, candidate_title=allowed.title_of(label),
            transport=transport)
        payload["wants_action"] = probability
        if probability is None:
            return label, "t1", payload, "tier_unavailable", ()
        if probability < WANTS_ACTION_AT:
            label = FALLBACK_LABEL
    return label, "t1", payload, None, ()


def _finish(
    conn: Any, outcome: GatewayOutcome, *, tenant_id: str, principal_sub: str,
    surface: str, text: str, audit: bool,
) -> GatewayOutcome:
    """S7 — write the audit row (unless the caller is measuring) and return."""
    if outcome.outcome in (OUTCOME_PLAN, OUTCOME_CLARIFY) and outcome.label:
        try:
            count(INTENT_FAMILY, family=stage_a.family_of(outcome.label))
        except ValueError:
            pass  # not a family label (e.g. a malformed pinned label) — nothing to count
    if not audit or conn is None:
        return outcome
    from .events import write_intent_event

    plan = outcome.plan
    event_id = write_intent_event(
        conn, tenant_id=tenant_id, principal_sub=principal_sub,
        surface=surface, turn_id=outcome.turn_id, text_redacted=text,
        decision=outcome.decision or "fallback", t0_top=outcome.t0_top,
        t1=outcome.t1, kind=plan.kind if plan else None,
        target=plan.target if plan else outcome.label or None,
        plan_hash=plan.plan_hash if plan else None)
    return GatewayOutcome(**{**outcome.__dict__, "event_id": event_id})


def kinds_of(labels: Sequence[str]) -> tuple[str, ...]:
    """Helper for surfaces/tests: the kind each label compiles to."""
    return tuple(split(label)[0] for label in labels)


__all__ = [
    "INTENT_SURFACES", "OUTCOME_BLOCKED", "OUTCOME_CLARIFY", "OUTCOME_PLAN",
    "WANTS_ACTION_AT", "ContextCandidate", "GatewayOutcome", "SurfaceError",
    "TurnContext", "gateway_turn",
    "kinds_of", "new_turn_id",
]
