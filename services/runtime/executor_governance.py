"""Executor governance — approval gates + AI narrative attachment.

Handles human-in-the-loop decision flows: governance policy evaluation,
approval waiting, and AI narrative generation for approval context.
"""
from __future__ import annotations

import hashlib
import json
import logging

from .approval_decision import APPROVAL_DISPATCH, APPROVAL_PROCEED, approval_branch
from .bus import bus
from .reject_steps import DECISION_KEYS, reject_step_ids
from .workers.runtime import _compute_invocation_id
from .worker_observability import enrich_governance_span

logger = logging.getLogger(__name__)


class _ApprovalRejected(Exception):
    def __init__(self, step_id: str, reason: str) -> None:
        super().__init__(f"approval rejected: {reason}")
        self.step_id = step_id
        self.reason = reason


class GovernanceDenied(Exception):
    """A governance_gate evaluated to ``deny`` (fail-closed BLOCK).

    MR-H (Hazard-3): a ``deny`` verdict must BLOCK the run — the protected
    downstream step MUST NOT run. The dev engine used to RECORD the deny on the
    governance_gate step and PROCEED anyway (safety relied on a following
    approval step). Raising this makes the gate self-enforcing: the run records
    ``failed`` with a specific reason and never reaches the protected step,
    exactly mirroring the Temporal engine's deny branch (parity)."""

    def __init__(self, step_id: str, reason: str) -> None:
        super().__init__(f"governance denied: {reason}")
        self.step_id = step_id
        self.reason = reason


def resolve_amount(executor, amount_expr, vars_: dict) -> float | None:
    """Resolve a step's ``amount_expr`` to a number (or None).

    Reuses the executor's value resolver (the same path guard/payload exprs take).
    Anything that is missing or not numeric → None (the two amount-thresholds then
    do not apply — fail-safe: never auto-approve without a determinable amount).
    Never raises."""
    if amount_expr is None or amount_expr == "":
        return None
    try:
        val = executor._resolve_value(amount_expr, vars_)
    except Exception as exc:  # noqa: BLE001 — a bad expr must never crash the run.
        logger.warning("amount_expr resolve failed (%s): %s", amount_expr, exc)
        return None
    if isinstance(val, bool):  # bool is an int subclass — not a monetary amount.
        return None
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(val.replace(",", "").strip())
        except (TypeError, ValueError):
            return None
    return None


def evaluate_and_maybe_auto_approve(executor, step, ctx, *, approver_role: str,
                                    payload: dict) -> tuple[bool, str, object]:
    """Shared governance enforcement run BEFORE waiting on a human approval.

    Resolves ``step.amount_expr`` against ctx, evaluates the platform policy
    (the SAME :func:`governance_policy_store.evaluate` both engines use), and:

      * if the effect is auto-approve (and NOT escalate): create the approval with
        ``required_approvers=1`` then immediately ``decide_approval(..., "approved",
        decided_by="system:policy")`` — which is terminal — and audit it. The
        caller proceeds WITHOUT waiting for a human.
      * otherwise: create the approval with the policy's
        ``required_approvers``/``escalated``/``amount`` and the caller WAITS for a
        terminal decision.

    Returns ``(auto_approved, approval_id, effect)``."""
    from .governance_policy_store import evaluate

    amount = resolve_amount(executor, getattr(step, "amount_expr", None), ctx.vars)
    eff = evaluate(executor.store, amount)

    if eff.auto_approve and not eff.escalate:
        approval_id = executor.store.create_approval(
            run_id=ctx.run_id, step_id=step.id, approver_role=approver_role,
            payload={**payload, "_auto_approved_below_threshold": True,
                     "amount": amount, "escalated": False},
            required_approvers=1, escalated=False, amount=amount,
        )
        executor.store.decide_approval(
            approval_id, "approved", decided_by="system:policy",
            comment="auto_approved_below_threshold",
        )
        executor.store.audit(
            run_id=ctx.run_id, event_type="approval.auto_approved_below_threshold",
            payload={"approval_id": approval_id, "step_id": step.id,
                     "amount": amount, "reason": eff.reason},
        )
        return True, approval_id, eff

    approval_id = executor.store.create_approval(
        run_id=ctx.run_id, step_id=step.id, approver_role=approver_role,
        payload={**payload, "escalated": eff.escalate, "amount": amount},
        required_approvers=eff.required_approvers, escalated=eff.escalate,
        amount=amount,
    )
    return False, approval_id, eff


async def handle_governance_gate(executor, step, ctx, RunStatus) -> dict:
    """Handle governance_gate step — invokes GovernanceWorker for real PolicyDecision."""
    from .workers.governance_worker import GovernanceWorker
    from .workers.registry import worker_registry
    from .workers.runtime import WorkerContext as ACtx

    spec = worker_registry.lookup("governance_finance_v1")
    if spec is None:
        from .workers.bootstrap_finance import register_finance_workers
        register_finance_workers(worker_registry)
        spec = worker_registry.lookup("governance_finance_v1")

    # Single source of truth for the policy dir (config-driven, env-overridable) —
    # the SAME dir the Temporal engine's ``policy_evaluate`` / ``governance_decide``
    # activities resolve via ``get_policies_dir()``, so both engines evaluate the
    # IDENTICAL policy set (parity — MR-H). The previous hardcoded
    # ``parent.parent`` pointed at the non-existent ``services/policies`` →
    # PolicyEngine fell through to the in-memory registry (which lacks
    # ``resubmit_invoices``) → PolicyNotFoundError on the shipped finance_resubmit_v1
    # gate, AND it diverged from the Temporal engine's repo-root resolution.
    from services.api.config import get_policies_dir
    policies_dir = get_policies_dir()
    worker = GovernanceWorker(store=executor.store, policies_dir=policies_dir)

    invocation_id = _compute_invocation_id(ctx.run_id, step.id, 1)
    # Policy context = the gate's RESOLVED declared inputs (parity with the Temporal
    # ``governance_decide`` activity, which passes ``_resolve(step.inputs)``), NOT
    # the whole ``ctx.vars``. ctx.vars carries runtime-private, NON-JSON-serializable
    # handles (the live OTEL span ``_otel_step_span``, in-memory DataFrames) that
    # PolicyEngine.evaluate would try to json.dumps for its input_hash → "Object of
    # type NonRecordingSpan is not JSON serializable". Resolving the gate's own
    # inputs gives both engines the SAME context for the SAME decision_hash.
    try:
        policy_context = executor._resolve_value(step.inputs or {}, ctx.vars)
        if not isinstance(policy_context, dict):
            policy_context = {}
    except Exception as exc:  # noqa: BLE001 - a bad input ref must not crash the gate
        logger.warning("governance_gate input resolve failed (%s): %s", step.id, exc)
        policy_context = {}
    # Drop any ``_``-prefixed private keys that slipped through (defense-in-depth).
    policy_context = {k: v for k, v in policy_context.items()
                      if not str(k).startswith("_")}
    worker_ctx = ACtx(
        run_id=ctx.run_id, task_id=step.id, attempt=1,
        workflow_id=ctx.vars.get("workflow_id", ""),
        invocation_id=invocation_id,
        policy_context=policy_context,
    )
    inputs = {"policy": step.policy or "", "action": step.action or ""}
    result = await worker.execute(spec, worker_ctx, inputs)

    enrich_governance_span(ctx.vars.get("_otel_step_span"), decision=result.outputs)

    # Insert accountable contribution for governance worker
    try:
        with executor.store._conn() as c:
            executor.store._exec(
                c,
                "INSERT INTO contributions "
                "(run_id, step_id, invocation_id, worker_id, role, action, "
                "evidence_uri, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (ctx.run_id, step.id, invocation_id, "governance_finance_v1",
                 "accountable", step.id,
                 result.evidence_refs[0] if result.evidence_refs else None,
                 executor.store._now()),
            )
    except Exception as exc:
        logger.warning("Governance contribution insert failed: %s", exc)

    if result.status == "succeeded":
        return {"status": "succeeded", "effect": "allow", **result.outputs}
    elif result.status == "blocked":
        reason = result.outputs.get("reason", "") or "policy denied"
        executor.store.audit(run_id=ctx.run_id, event_type="governance.denied",
                        payload={"step_id": step.id, "policy": step.policy,
                                 "reason": reason})
        # MR-H (Hazard-3): fail-CLOSED. A ``deny`` verdict BLOCKS the run — raise
        # so the governance_gate step records failed and the protected downstream
        # step NEVER runs (self-enforcing gate), at parity with the Temporal
        # engine's deny branch. Previously this returned a blocked dict that
        # _run_step recorded as "succeeded" and the run proceeded un-blocked.
        raise GovernanceDenied(step_id=step.id, reason=reason)
    else:
        # Escalate
        gov_payload = {
            "_governance_gate": True,
            "summary": f"Policy {step.policy} → escalate. Người duyệt ({result.outputs.get('accountable_role', 'finance.tax_lead')}) cần duyệt",
            "policy_name": result.outputs.get("policy_name", ""),
            "policy_version": result.outputs.get("policy_version", ""),
            "effect": "escalate",
            "reason": result.outputs.get("reason", ""),
        }

        # D1.3: AI narrative for governance gate approval
        try:
            from .ai.narratives import build_approval_fact_pack, generate_narrative
            fact_pack = build_approval_fact_pack(
                run_id=ctx.run_id, step_id=step.id,
                approval_payload=gov_payload,
                policy_decision=result.outputs,
                detect_facts=ctx.vars.get('_ai_detect_facts'),
                recon_facts=ctx.vars.get('_ai_recon_facts'),
            )
            narr = generate_narrative(
                fact_pack=fact_pack, feature='r6_approval',
                run_id=ctx.run_id, step_id=step.id,
                tenant_id=ctx.vars.get('tenant_id', 'synthetic'),
            )
            gov_payload['ai_summary'] = {'text': narr.text, 'fallback': narr.fallback, 'model': narr.model}
        except Exception as exc:
            logger.warning('Governance gate narrative failed: %s', exc)

        approver_role = result.outputs.get("accountable_role", "finance.tax_lead")
        # Governance-policy enforcement (shared evaluate): resolve amount_expr →
        # auto-approve below threshold, or create with required_approvers/escalated
        # and wait for a TERMINAL decision. (The worker already chose to escalate;
        # the platform policy can still auto-approve a small amount or demand a
        # quorum of approvers.)
        auto_approved, approval_id, _eff = evaluate_and_maybe_auto_approve(
            executor, step, ctx, approver_role=approver_role, payload=gov_payload,
        )

        if auto_approved:
            decision = {"status": "approved", "decided_by": "system:policy",
                        "comment": "auto_approved_below_threshold"}
        else:
            executor.store.set_run_status(ctx.run_id, RunStatus.AWAITING_APPROVAL.value)
            # bus.wait resumes only on the terminal decision (API gates the signal
            # on terminal) — partial quorum approves never wake the run.
            decision = await bus.wait(f"approval:{approval_id}")
            executor.store.set_run_status(ctx.run_id, RunStatus.RUNNING.value)

        # Insert reviewer contribution for human approval
        try:
            with executor.store._conn() as c:
                executor.store._exec(
                    c,
                    "INSERT INTO contributions "
                    "(run_id, step_id, invocation_id, worker_id, role, action, "
                    "evidence_uri, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (ctx.run_id, step.id, invocation_id, "human_approver",
                     "reviewer", step.id,
                     decision.get("comment"),
                     executor.store._now()),
                )
        except Exception as exc:
            logger.warning("Approval contribution insert failed: %s", exc)

        if decision.get("status") == "approved":
            with executor.store._conn() as c:
                executor.store._exec(c, "UPDATE policy_decisions SET effect='allow' WHERE invocation_id=?", (invocation_id,))
            return {"status": "succeeded", "effect": "escalate_approved", "approval_id": approval_id, **result.outputs}
        else:
            reason = decision.get("comment") or "rejected"
            executor.store.audit(run_id=ctx.run_id, event_type="governance.rejected",
                            payload={"step_id": step.id, "approval_id": approval_id,
                                     "reason": reason})
            # MR-H (Hazard-3): a TERMINAL reject on an escalated gate BLOCKS the
            # protected action — raise _ApprovalRejected so the run terminates
            # (rejected, NOT proceeding to the protected downstream step), exactly
            # like the approval branch's reject. Previously this returned a
            # "skipped" dict that _run_step recorded as succeeded → run proceeded.
            raise _ApprovalRejected(step_id=step.id, reason=reason)


async def handle_approval(executor, wf, step, ctx, RunStatus) -> dict:
    """Handle approval step — create approval, wait for signal, dispatch on_approve/on_reject."""
    from .activities import get as get_activity

    from .specs.text_render import resolve_display  # an approval card's text

    payload = resolve_display(step.payload, ctx.vars, executor._resolve_value)
    approver_role = step.approver_role or (wf.approver_role or "")

    # TD-0159 fail-CLOSED: an approval gate auto-skips ONLY when its guard cleanly
    # evaluates to false. A guard that cannot be evaluated (verdict None) or is true
    # must NOT auto-skip — it requires a human (deny-by-default).
    if executor._guard_verdict(step.guard, ctx.vars) is False:
        # not a decision: no approvals row, the step is skipped + audited (approval_skip)
        from .approval_skip import record_skipped_approval

        record_skipped_approval(executor.store, sid=None, run_id=ctx.run_id,
                                step_id=step.id, role=approver_role, guard=step.guard)
        return {"approval_id": None, "skipped": True, "guard": step.guard, "status": "auto_skipped"}

    # D1.3: AI narrative for approval context
    try:
        from .ai.narratives import build_approval_fact_pack, generate_narrative
        fact_pack = build_approval_fact_pack(
            run_id=ctx.run_id, step_id=step.id,
            approval_payload=payload,
            detect_facts=ctx.vars.get('_ai_detect_facts'),
            recon_facts=ctx.vars.get('_ai_recon_facts'),
        )
        narr_result = generate_narrative(
            fact_pack=fact_pack, feature='r6_approval',
            run_id=ctx.run_id, step_id=step.id,
            tenant_id=ctx.vars.get('tenant_id', 'synthetic'),
        )
        payload['ai_summary'] = {'text': narr_result.text, 'fallback': narr_result.fallback, 'model': narr_result.model}
    except Exception as exc:
        logger.warning('Approval narrative failed: %s', exc)

    from .approval_card_enrich import enrich_card_for

    payload = await enrich_card_for(executor, wf, step, ctx, payload)  # title + ticket_view

    # Governance-policy enforcement (shared with Temporal via the same evaluate):
    # resolve amount_expr → evaluate policy → auto-approve below threshold, or
    # create with required_approvers/escalated and wait for a TERMINAL decision.
    auto_approved, approval_id, _eff = evaluate_and_maybe_auto_approve(
        executor, step, ctx, approver_role=approver_role, payload=payload,
    )

    if auto_approved:
        # Terminal already (system:policy). Proceed without a human wait; dispatch
        # on_approve as if approved.
        decision = {"status": "approved", "decided_by": "system:policy",
                    "comment": "auto_approved_below_threshold"}
    else:
        executor.store.set_run_status(ctx.run_id, RunStatus.AWAITING_APPROVAL.value)
        logger.info("Run %s awaiting approval %s", ctx.run_id, approval_id)
        # The API now signals the bus ONLY when decide_approval reports terminal,
        # so a single bus.wait correctly resumes only on the terminal (quorum or
        # reject) decision — partial approves never wake the run.
        decision = await bus.wait(f"approval:{approval_id}")
        executor.store.set_run_status(ctx.run_id, RunStatus.RUNNING.value)
        if getattr(step, "editable_inputs", None):  # R-10: amended values re-checked first
            from .approval_amendments import settle_in_process
            approval_id, decision = await settle_in_process(
                executor, wf, step, ctx, approval_id, decision, RunStatus)

    # MA-2: insert reviewer contribution for human approval
    executor._insert_approval_contribution(ctx, step, decision)

    # S1c-fix F-1: ONE decision with the Temporal governed path (approval_decision).
    branch = approval_branch(decision, has_on_approve=step.on_approve is not None)
    if branch == APPROVAL_PROCEED:
        return {"approval_id": approval_id, "status": "approved",
                "decided_by": decision.get("decided_by")}
    if branch == APPROVAL_DISPATCH:
        fn = get_activity(step.on_approve.activity)
        inputs = executor._resolve_value(step.on_approve.inputs, ctx.vars)
        # W6 / OQ-3 — EMIT the ``worker.pre_action`` audit BEFORE the gated
        # on_approve dispatch. This branch is the An Long live path
        # (resubmit_invoices / resubmit.einvoice): the risk gate below runs the
        # FULL _enforce_risky_preconditions chain, which dead-BLOCKS on a missing
        # pre_action audit row — and W6's generic/ai_generated emitters never fire
        # for an on_approve dispatch (it is not a standalone step). Emit here (the
        # SAME shared production writer) so the just-granted human approval clears
        # the chain; a non-risky capability no-ops inside the evaluator. Parity
        # with the Temporal body's on_approve emit.
        if step.on_approve.capability:
            from .workers.pre_action import evaluate_pre_action
            from .workers.registry import worker_registry

            verdict = evaluate_pre_action(
                executor.store, worker_registry,
                run_id=ctx.run_id, step_id=step.id,
                capability=step.on_approve.capability,
                worker_id="", action=step.on_approve.activity)
            if verdict.blocked:
                # Defensive fail-closed: an approved decision without a terminal
                # approved row in the store (should not happen — the API decides
                # the row before signalling) must NOT release the side effect.
                # PermissionError keeps the SAME blocked contract as the MR-E risk
                # gate below (step records failed; the side effect never runs).
                raise PermissionError(
                    "pre_action blocked: risky_action requires approval clearance")
        # MR-E (P0) RISK GATE ON THE on_approve DISPATCH. The on_approve branch
        # dispatches a SEPARATE protected activity (the roster's only risky_action
        # worker — resubmit_invoices / capability resubmit.einvoice — posts to the
        # live CQT portal). The generic-branch gate in executor.py NEVER runs for
        # this branch, so without gating here the dev engine runs the side effect
        # un-governed. Gate it under its OWN capability (parity with the Temporal
        # worker, which now resolves api_einvoice_resubmit via the threaded
        # _capability and runs WorkerRuntime.invoke's policy gate +
        # _enforce_risky_preconditions). Fail-closed: a blocked verdict raises so
        # the step records failed and the side effect NEVER runs. The just-granted
        # human approval resolves the require_human precondition; a deny policy
        # still blocks. Key the gate on the activity name so the invocation_id
        # matches the worker's (task_id defaults to the activity name there).
        block = executor._apply_risk_gate(
            step, ctx, inputs,
            capability=step.on_approve.capability,
            activity_name=step.on_approve.activity,
            task_id=step.on_approve.activity,
        )
        if block is not None:
            raise PermissionError(block.error or "Policy gate blocked on_approve action")
        activity_ctx = ctx.as_activity_ctx()
        activity_ctx["approval_id"] = approval_id
        activity_ctx["approval_decision"] = decision
        res = await fn(activity_ctx, **inputs)
        return {"approval_id": approval_id, "status": "approved",
                "decided_by": decision.get("decided_by"), "result": res}

    if step.on_reject:
        try:
            fn = get_activity(step.on_reject.activity)
            inputs = executor._resolve_value(step.on_reject.inputs, ctx.vars)
            # Safety: gate the on_reject dispatch too under its own capability — a
            # reject branch could equally name a protected/side-effecting activity.
            block = executor._apply_risk_gate(
                step, ctx, inputs,
                capability=step.on_reject.capability,
                activity_name=step.on_reject.activity,
                task_id=step.on_reject.activity,
            )
            if block is not None:
                raise PermissionError(block.error or "Policy gate blocked on_reject action")
            await fn(ctx.as_activity_ctx(), **inputs)
        except PermissionError:
            # A fail-closed gate block on the reject branch must NOT be swallowed
            # as a generic handler failure — re-raise so the un-governed side
            # effect is provably not run (and surfaces to the run as failed).
            raise
        except Exception:
            logger.exception("on_reject handler failed")
    if reject_step_ids(step):  # #2149: the run goes on with the reject steps (DAGScheduler)
        return {"approval_id": approval_id, "status": "rejected",
                **{k: decision.get(k) for k in DECISION_KEYS}}
    raise _ApprovalRejected(step_id=step.id, reason=decision.get("comment") or "rejected")


def maybe_attach_narrative(executor, activity_name: str, ctx, outputs: dict) -> None:
    """Generate and persist AI narrative for detect/reconcile/report steps."""
    from .ai.narratives import build_anomaly_fact_pack, build_report_fact_pack, generate_narrative

    if activity_name == "detect_anomalies":
        feature = "r4_anomaly"
        fact_pack = build_anomaly_fact_pack(
            run_id=ctx.run_id,
            gap_result=outputs.get("gap_result", {}),
            logic_result=outputs.get("logic_result", {}),
            unissued_result=outputs.get("unissued_result", {}),
        )
    elif activity_name in ("reconcile_bi_cqt", "write_reports"):
        feature = "r5_summary"
        detect_facts = ctx.vars.get("_narrative_r4_fact_pack")
        fact_pack = build_report_fact_pack(
            run_id=ctx.run_id,
            recon_result=outputs.get("recon_result", {}),
            detect_facts=detect_facts,
        )
    else:
        return

    if feature == "r4_anomaly":
        ctx.vars["_narrative_r4_fact_pack"] = fact_pack

    step_id = activity_name
    result = generate_narrative(
        fact_pack=fact_pack, feature=feature,
        run_id=ctx.run_id, step_id=step_id,
        store=executor.store, tenant_id="synthetic",
    )

    executor.store.audit(
        run_id=ctx.run_id,
        event_type=f"ai.narrative.{feature}",
        payload={
            "text": result.text,
            "fact_pack_hash": hashlib.sha256(json.dumps(fact_pack, sort_keys=True).encode()).hexdigest()[:16],
            "model": result.model,
            "fallback": result.fallback,
            "claims_validated": result.claims_validated,
            "ungrounded_claims": result.ungrounded_claims,
        },
    )
