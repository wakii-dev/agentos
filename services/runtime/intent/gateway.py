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
from typing import Any, Callable, Mapping, Sequence

from . import config as intent_config
from . import decision as t1
from . import router
from .context import AllowedLabels, allowed_labels
from .gate import GateDecision, effect_and_level, policy_gate
from .labels import FALLBACK_LABEL, is_effectful_prefix, kind_of, split
from .metrics import INTENT_BLOCKED, INTENT_CLARIFY, INTENT_ROUTE, observe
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


class SurfaceError(ValueError):
    """An unknown surface tried to use the gateway (fail-loud)."""


@dataclass(frozen=True)
class ContextCandidate:
    """ONE label the turn's own context offers, decided by CODE (no model).

    E.g. an attached sheet whose link column matches a page-reader profile offers
    ``sheet_read:<proposal>`` (``intent/sheet_page_read.py``). ``inputs`` are the
    plan params (validated against the label's ``target_schema`` like any input).
    """

    label: str
    title: str
    inputs: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TurnContext:
    """What a turn carries besides text (an attachment), handed to S2.

    ``propose`` is called AFTER S0 passed — a refused turn never reaches the
    context's own work — and only when ``request`` (the person's own words, without
    the context's subject such as a filename) does not ask something else: a
    question about the file ("file này có bao nhiêu dòng?") keeps normal routing.
    An empty ``request`` with nothing proposed has nothing to route ⇒ the gateway
    answers ``clarify`` / ``context_empty`` instead of matching a filename.
    """

    propose: Callable[[], ContextCandidate | None]
    request: str = ""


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
    policy = RedactionPolicy(domain="platform", feature="intent.gateway",
                             mask_identity=True)
    redacted, _ = Redactor().redact(text, policy, tenant_id=tenant_id)
    blocked = getattr(verdict, "action", "allow") != "allow"
    return str(redacted), verdict, blocked


def _clarify_options(
    top: Sequence[router.Candidate], allowed: AllowedLabels,
    probs: Mapping[str, float] | None = None,
) -> tuple[dict[str, Any], ...]:
    """Clarify choices, titled for humans (never raw labels in the question)."""
    out: list[dict[str, Any]] = []
    for candidate in top[:4]:
        probability = (probs or {}).get(candidate.label, candidate.sim)
        out.append({"label": candidate.label,
                    "title": allowed.title_of(candidate.label),
                    "p": round(float(probability), 4)})
    return tuple(out)


def gateway_turn(
    conn: Any, *, principal: Any, surface: str, text: str, tenant_id: str,
    turn_id: str | None = None, chosen_label: str | None = None,
    inputs: Mapping[str, Any] | None = None,
    allowed: AllowedLabels | None = None,
    policy_decision: Mapping[str, Any] | None = None,
    include_tools: bool = True, transport: Any = None,
    audit: bool = True, context: TurnContext | None = None,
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

    # S2 — the turn's context, kNN, or a pinned label (a clarify answer).
    offered = None
    if context is not None and not chosen_label:
        offered = None if _asks_something_else(context.request) else context.propose()
        if offered is None and not context.request.strip():
            INTENT_CLARIFY.labels(reason="context_empty").inc()
            return _finish(conn, GatewayOutcome(
                OUTCOME_CLARIFY, reason="context_empty", turn_id=turn,
                decision="clarify"), tenant_id=tenant_id, principal_sub=sub,
                surface=surface, text=redacted, audit=audit)
    if offered is not None:
        allowed = allowed.with_label(offered.label, offered.title)
        top = (router.Candidate(offered.label, 1.0),)
        verdict_t0 = router.RouterDecision(router.DECISION_ROUTE, offered.label,
                                           1.0, 1.0, top)
        label_source = "context"
        inputs = dict(offered.inputs)
    elif chosen_label:
        if chosen_label not in allowed:
            INTENT_BLOCKED.labels(source="rbac").inc()
            return _finish(conn, GatewayOutcome(
                OUTCOME_BLOCKED, reason="target_not_allowed", turn_id=turn,
                label=chosen_label, decision="blocked"), tenant_id=tenant_id,
                principal_sub=sub, surface=surface, text=redacted, audit=audit)
        top = (router.Candidate(chosen_label, 1.0),)
        verdict_t0 = router.RouterDecision(router.DECISION_ROUTE, chosen_label,
                                          1.0, 1.0, top)
        label_source = "pinned"
    else:
        candidates = router.knn(
            conn, tenant_id=tenant_id, query_vector=router.embed(redacted),
            labels=allowed.labels, owner_sub=sub, top_k=settings.top_k)
        verdict_t0 = router.decide(candidates, settings, question=redacted,
                                   names=allowed.names)
        top = verdict_t0.top
        label_source = "t0"

    t0_top = tuple({"label": c.label, "score": round(c.sim, 6),
                    "source_ref": c.source_ref} for c in top)
    label = verdict_t0.label
    t1_payload: dict[str, Any] | None = None

    # S3 — decision tier, only where T0 asked for it.
    if verdict_t0.decision == router.DECISION_T1:
        outcome = _run_t1(verdict_t0, allowed, redacted, settings,
                          transport=transport)
        label, label_source, t1_payload, clarify = outcome
        if clarify is not None:
            INTENT_CLARIFY.labels(reason=clarify).inc()
            return _finish(conn, GatewayOutcome(
                OUTCOME_CLARIFY, reason=clarify, turn_id=turn,
                question="Anh chị muốn làm việc nào ạ?",
                options=_clarify_options(top, allowed,
                                         (t1_payload or {}).get("probs")),
                label=verdict_t0.label, label_source="t1", t0_top=t0_top,
                t1=t1_payload, decision="clarify", allowed=allowed.labels),
                tenant_id=tenant_id, principal_sub=sub, surface=surface,
                text=redacted, audit=audit)
    elif verdict_t0.decision == router.DECISION_FALLBACK:
        label = FALLBACK_LABEL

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

    # S4 — compile the plan in code.
    schema = target_schema(conn, label, tenant_id=tenant_id)
    effects, level = effect_and_level(label, kind=kind_of(label))
    plan = compile_plan(
        label=label, turn_id=turn, label_source=label_source,
        confidence=verdict_t0.score if label_source != "t1"
        else max((t1_payload or {}).get("probs", {}).values(), default=0.0),
        schema=schema, inputs=inputs, effects=effects, delegation_level=level)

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
            turn_id=turn, question="Em cần thêm thông tin để chạy việc này.",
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


def _asks_something_else(request: str) -> bool:
    """The person's own words ask HOW / a question rather than for the work the
    context offers (deterministic markers; a polite command that leads with a work
    verb — "cập nhật giúp em được không?" — still counts as the request)."""
    from .grounding import is_question, leads_with_work_verb

    text = (request or "").strip()
    if not text:
        return False
    return router.asks_how(text) or (is_question(text) and not leads_with_work_verb(text))


def _status_of(label: str, text: str, allowed: AllowedLabels) -> str:
    """``status:<the workflow the turn names>`` or bare ``status`` (read-only either way)."""
    from .grounding import named_workflow

    ident = label.split(":", 1)[1] if ":" in label else None
    named = named_workflow(text, allowed.names, prefer=ident)
    return f"status:{named}" if named else "status"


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
    verdict_t0: router.RouterDecision, allowed: AllowedLabels, redacted: str,
    settings: intent_config.IntentSettings, *, transport: Any = None,
) -> tuple[str, str, dict[str, Any] | None, str | None]:
    """S3. Returns ``(label, label_source, t1_payload, clarify_reason|None)``.

    The KB fallback is ALWAYS one of the options (spec tax-reconciliation-
    onboarding R-2): it is the safe target of the whole gateway, so the decision
    tier must be able to choose "answer it" even when the kNN top-k is filled by
    run/status twins of the same workflow — otherwise a policy question that sits
    near a workflow could only ever be offered effectful choices.
    """
    candidates = [c.label for c in verdict_t0.top]
    if router.leads_with_imperative(redacted) and not router.asks_status(redacted):
        # A command ("chạy …") is never a progress question (those were resolved at
        # T0 by ``router._mood_label``): drop the read-only ``status:*`` twins, which
        # share the workflow's name and drew T1 off the run (intent golden 2026-10-20).
        candidates = [c for c in candidates if not c.startswith("status")]
    if FALLBACK_LABEL not in candidates:
        candidates = candidates[: len(t1.SYMBOLS) - 1] + [FALLBACK_LABEL]
    options = t1.letter_options(candidates)
    choice = t1.choose_label(
        text_redacted=redacted, options=options,
        temperature=settings.t1_temperature_choice, titles=allowed.titles,
        transport=transport)
    if choice is None:
        # Tier disabled or unreachable: ASK. Never fall back to the T0 guess —
        # T0 already said it could not separate these labels.
        return verdict_t0.label, "t1", None, "tier_unavailable"
    payload = {"model": choice.model, "probs": choice.probs,
               "raw_mass": choice.raw_mass, "calibrated": choice.calibrated,
               "latency_ms": round(choice.latency_ms, 1),
               "symbol_map": choice.symbol_map}
    if not choice.calibrated or choice.top_prob < settings.t1_min_prob:
        return verdict_t0.label, "t1", payload, "low_confidence"
    label = choice.label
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
            return label, "t1", payload, "tier_unavailable"
        if probability < WANTS_ACTION_AT:
            label = FALLBACK_LABEL
    return label, "t1", payload, None


def _finish(
    conn: Any, outcome: GatewayOutcome, *, tenant_id: str, principal_sub: str,
    surface: str, text: str, audit: bool,
) -> GatewayOutcome:
    """S7 — write the audit row (unless the caller is measuring) and return."""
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
